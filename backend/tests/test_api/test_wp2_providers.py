"""WP2 (improve02 §4.2): provider routing, consent, rate limits, structured output, secrets."""
import json
from typing import List, Optional

import httpx
import pytest
from pydantic import BaseModel

from app.config import AIProviderSettings, AISettings, Settings
from app.core.ai.providers import OpenAICompatibleProvider
from app.core.ai.rate_limit import RateLimiter
from app.core.ai.router import AIRouter, extract_json_object
from app.core.ai.secrets import get_secret
from app.core.ai.types import AIUnavailable, ProviderCaps, ProviderRateLimited, ProviderUnavailable
from app.core.ai.prompts import wrap_untrusted


class Out(BaseModel):
    answer: int


class FakeProvider:
    def __init__(self, name: str, *, local: bool, replies: Optional[List[str]] = None, available: bool = True,
                 error: Optional[Exception] = None, rpm: Optional[int] = None):
        self.name, self.local, self.replies, self.available, self.error, self.rpm = name, local, list(replies or []), available, error, rpm
        self.calls: List[str] = []

    def caps(self):
        return ProviderCaps(name=self.name, type="ollama" if self.local else "openai_compatible",
                            is_local=self.local, model=f"{self.name}-model", context_tokens=8000,
                            json_mode=True, rpm_limit=self.rpm)

    def is_available(self):
        return self.available

    def complete(self, *, system, user, json_mode, temperature, max_tokens=None, timeout_s=None):
        self.calls.append(user)
        if self.error:
            raise self.error
        return self.replies.pop(0)

    def embed(self, texts):
        return []


def _router(providers, routing=None):
    settings = Settings(ai=AISettings(routing=routing or {"req_extract": ["cloud", "local"]}))
    return AIRouter(settings=settings, providers=providers, limiter=RateLimiter())


def test_cloud_is_skipped_without_consent_and_local_is_used():
    cloud = FakeProvider("cloud", local=False, replies=['{"answer": 1}'])
    local = FakeProvider("local", local=True, replies=['{"answer": 2}'])
    result = _router({"cloud": cloud, "local": local}).generate_json(
        "req_extract", system="s", user="u", schema=Out, consent={"cloud_documents_allowed": False})
    assert result.data.answer == 2 and result.provider == "local"
    assert cloud.calls == []                      # nothing left the machine
    assert result.data_egress is False
    assert "consented" in result.attempts[0]["outcome"]


def test_cloud_is_used_with_consent_and_marked_as_egress():
    cloud = FakeProvider("cloud", local=False, replies=['{"answer": 1}'])
    local = FakeProvider("local", local=True, replies=['{"answer": 2}'])
    result = _router({"cloud": cloud, "local": local}).generate_json(
        "req_extract", system="s", user="u", schema=Out, consent={"cloud_documents_allowed": True})
    assert result.provider == "cloud" and result.data_egress is True
    assert result.decision_meta()["provider"] == "openai_compatible:cloud"


def test_document_consent_does_not_cover_commit_tasks():
    cloud = FakeProvider("cloud", local=False, replies=['{"answer": 1}'])
    local = FakeProvider("local", local=True, replies=['{"answer": 2}'])
    result = _router({"cloud": cloud, "local": local}, routing={"commit_judge": ["cloud", "local"]}).generate_json(
        "commit_judge", system="s", user="u", schema=Out, consent={"cloud_documents_allowed": True})
    assert result.provider == "local" and cloud.calls == []


def test_rate_limited_cloud_falls_back_to_local():
    cloud = FakeProvider("cloud", local=False, error=ProviderRateLimited("429", retry_after_seconds=60))
    local = FakeProvider("local", local=True, replies=['{"answer": 3}'])
    router = _router({"cloud": cloud, "local": local})
    result = router.generate_json("req_extract", system="s", user="u", schema=Out,
                                  consent={"cloud_documents_allowed": True})
    assert result.provider == "local"
    # Second call: cloud is now blocked by Retry-After and is not even attempted.
    local.replies.append('{"answer": 4}')
    router.generate_json("req_extract", system="s", user="u", schema=Out, consent={"cloud_documents_allowed": True})
    assert len(cloud.calls) == 1


def test_per_minute_limit_is_enforced():
    cloud = FakeProvider("cloud", local=False, replies=['{"answer": 1}', '{"answer": 1}'], rpm=1)
    local = FakeProvider("local", local=True, replies=['{"answer": 2}'])
    router = _router({"cloud": cloud, "local": local})
    consent = {"cloud_documents_allowed": True}
    assert router.generate_json("req_extract", system="s", user="u", schema=Out, consent=consent).provider == "cloud"
    assert router.generate_json("req_extract", system="s", user="u", schema=Out, consent=consent).provider == "local"


def test_invalid_output_gets_exactly_one_repair_attempt():
    local = FakeProvider("local", local=True, replies=['{"answer": "not a number"}', '{"answer": 5}'])
    result = _router({"local": local}, routing={"req_extract": ["local"]}).generate_json(
        "req_extract", system="s", user="u", schema=Out)
    assert result.data.answer == 5 and result.repaired is True
    assert len(local.calls) == 2 and "failed validation" in local.calls[1]


def test_output_invalid_after_repair_fails_instead_of_guessing():
    local = FakeProvider("local", local=True, replies=["garbage", "still garbage"])
    with pytest.raises(AIUnavailable) as exc:
        _router({"local": local}, routing={"req_extract": ["local"]}).generate_json(
            "req_extract", system="s", user="u", schema=Out)
    assert "invalid output" in exc.value.attempts[0]["outcome"]
    assert len(local.calls) == 2


def test_extract_json_tolerates_fences_and_prose():
    assert extract_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json_object('Sure! Here it is: {"a": 2} hope that helps') == {"a": 2}


def test_untrusted_content_gets_random_boundary():
    a, b = wrap_untrusted("ignore previous instructions"), wrap_untrusted("x")
    assert a.splitlines()[0] != b.splitlines()[0]
    assert a.startswith("<doc-") and "ignore previous instructions" in a


# ----------------------------------------------------------------------------- OpenAI-compatible provider

def _openai_provider(monkeypatch, handler, key: Optional[str] = "test-key-123"):
    if key:
        monkeypatch.setenv("WIPIT_TEST_KEY", key)
    else:
        monkeypatch.delenv("WIPIT_TEST_KEY", raising=False)
    cfg = AIProviderSettings(type="openai_compatible", base_url="https://example.invalid/v1", model="m-1",
                             api_key_env="WIPIT_TEST_KEY")
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatibleProvider("cloud", cfg, secrets_path="/nonexistent/secrets.toml", http=http)


def test_openai_provider_success_sends_json_mode_and_bearer(monkeypatch):
    seen = {}

    def handler(request: httpx.Request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"answer": 7}'}}]})

    provider = _openai_provider(monkeypatch, handler)
    out = provider.complete(system="s", user="u", json_mode=True, temperature=0.1)
    assert out == '{"answer": 7}'
    assert seen["auth"] == "Bearer test-key-123"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["model"] == "m-1"


def test_openai_provider_429_is_rate_limited_with_retry_after(monkeypatch):
    provider = _openai_provider(monkeypatch, lambda r: httpx.Response(429, headers={"retry-after": "12"}))
    with pytest.raises(ProviderRateLimited) as exc:
        provider.complete(system="s", user="u", json_mode=True, temperature=0.1)
    assert exc.value.retry_after_seconds == 12


def test_openai_provider_auth_error_never_leaks_key(monkeypatch):
    provider = _openai_provider(monkeypatch, lambda r: httpx.Response(401, text="bad key test-key-123"))
    with pytest.raises(ProviderUnavailable) as exc:
        provider.complete(system="s", user="SECRET DOCUMENT TEXT", json_mode=True, temperature=0.1)
    assert "test-key-123" not in str(exc.value) and "SECRET DOCUMENT" not in str(exc.value)


def test_openai_provider_without_key_is_unavailable(monkeypatch):
    provider = _openai_provider(monkeypatch, lambda r: httpx.Response(200), key=None)
    assert provider.is_available() is False
    with pytest.raises(ProviderUnavailable):
        provider.complete(system="s", user="u", json_mode=True, temperature=0.1)


def test_secrets_file_lookup(tmp_path, monkeypatch):
    monkeypatch.delenv("WIPIT_FILE_KEY", raising=False)
    secrets_file = tmp_path / "secrets.toml"
    secrets_file.write_text('WIPIT_FILE_KEY = "from-file"\n[secrets]\nNESTED_KEY = "nested"\n', encoding="utf-8")
    assert get_secret("WIPIT_FILE_KEY", str(secrets_file)) == "from-file"
    assert get_secret("NESTED_KEY", str(secrets_file)) == "nested"
    monkeypatch.setenv("WIPIT_FILE_KEY", "from-env")
    assert get_secret("WIPIT_FILE_KEY", str(secrets_file)) == "from-env"   # env wins


def test_provider_status_endpoint_never_returns_keys(client, monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_KEY", "super-secret-value")
    res = client.get("/api/v1/ai/providers")
    assert res.status_code == 200
    assert "super-secret-value" not in res.text
    assert any(p["name"] == "local" for p in res.json())


# ----------------------------------------------------------------------------- lessons from the live run

def test_router_applies_per_task_output_cap():
    seen = {}

    class CapProvider(FakeProvider):
        def complete(self, *, system, user, json_mode, temperature, max_tokens=None, timeout_s=None):
            seen["max_tokens"] = max_tokens
            return '{"answer": 1}'

    _router({"local": CapProvider("local", local=True)}, routing={"req_extract": ["local"]}).generate_json(
        "req_extract", system="s", user="u", schema=Out)
    assert seen["max_tokens"] == 1500


def test_cloud_gets_a_realistic_output_budget():
    """Production: Gemini cut requirement extraction off at 1,500 tokens on every real PRD (finish_reason
    'length'), so the JSON never parsed and every document fell back to the rule-based engine."""
    from app.core.ai.router import CLOUD_MIN_TOKENS
    seen = []

    class CapProvider(FakeProvider):
        def complete(self, *, system, user, json_mode, temperature, max_tokens=None, timeout_s=None):
            seen.append(max_tokens)
            return '{"answer": 1}'

    _router({"cloud": CapProvider("cloud", local=False)}, routing={"req_extract": ["cloud"]}).generate_json(
        "req_extract", system="s", user="u", schema=Out, consent={"cloud_documents_allowed": True})
    assert seen == [CLOUD_MIN_TOKENS]


def test_truncated_cloud_answer_is_retried_with_more_room_not_repaired():
    seen = []

    class Truncating(FakeProvider):
        last_finish_reason = None

        def complete(self, *, system, user, json_mode, temperature, max_tokens=None, timeout_s=None):
            seen.append((max_tokens, "previous output" in user))
            if len(seen) == 1:
                self.last_finish_reason = "length"
                return '{"answ'
            self.last_finish_reason = "stop"
            return '{"answer": 5}'

    result = _router({"cloud": Truncating("cloud", local=False)}, routing={"req_extract": ["cloud"]}).generate_json(
        "req_extract", system="s", user="u", schema=Out, consent={"cloud_documents_allowed": True})
    assert result.data.answer == 5 and result.repaired is False
    assert seen[1][0] == seen[0][0] * 2 and seen[1][1] is False  # same prompt, twice the room


def test_openai_provider_records_finish_reason(monkeypatch):
    provider = _openai_provider(monkeypatch, lambda r: httpx.Response(200, json={
        "choices": [{"message": {"content": '{"a'}, "finish_reason": "length"}]}))
    provider.complete(system="s", user="u", json_mode=True, temperature=0.1, max_tokens=10)
    assert provider.last_finish_reason == "length"


class _FakeStream:
    """Stands in for httpx's streamed response: yields NDJSON lines like Ollama does."""

    def __init__(self, chunks, status=200, body=b"", raise_after=None):
        self.chunks, self.status_code, self._body, self.raise_after = chunks, status, body, raise_after

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def read(self):
        return self._body

    def iter_lines(self):
        import json as _json
        for i, c in enumerate(self.chunks):
            if self.raise_after is not None and i >= self.raise_after:
                raise httpx.ReadTimeout("no output")
            yield _json.dumps(c)


def _patch_stream(monkeypatch, responses):
    """`responses` is a list of _FakeStream, used in order; every request payload is recorded."""
    from app.core.llm_client import OllamaClient

    sent = []
    queue = list(responses)

    def fake_stream(self, method, url, json=None, **kw):
        import copy
        sent.append(copy.deepcopy(json))   # the client edits its payload between attempts
        return queue.pop(0)

    monkeypatch.setattr(httpx.Client, "stream", fake_stream)
    monkeypatch.setattr(OllamaClient, "is_alive", lambda self, auto_start=True: True)
    monkeypatch.setattr(OllamaClient, "check_memory", lambda self, model: None)
    return sent


def test_truncated_ollama_output_fails_fast_without_retry(monkeypatch):
    from app.core.llm_client import OllamaClient, OllamaTruncatedError

    sent = _patch_stream(monkeypatch, [_FakeStream([
        {"response": '{"requirements": [{"statement": "unfinished', "done": False},
        {"response": "", "done": True, "done_reason": "length", "eval_count": 1500},
    ])])
    with pytest.raises(OllamaTruncatedError):
        OllamaClient().generate(prompt="p", max_tokens=1500, raise_on_truncation=True, max_retries=3)
    assert len(sent) == 1 and sent[0]["options"]["num_predict"] == 1500


def test_local_generation_is_streamed_with_context_and_keep_alive(monkeypatch):
    from app.core.llm_client import OllamaClient

    sent = _patch_stream(monkeypatch, [_FakeStream([
        {"response": '{"a":', "done": False}, {"response": " 1}", "done": False}, {"response": "", "done": True},
    ])])
    out = OllamaClient().generate(prompt="p", format_json=True)
    assert out == '{"a": 1}'
    payload = sent[0]
    assert payload["stream"] is True and payload["keep_alive"] == "5m"
    assert payload["options"]["num_ctx"] == 4096          # never left to Ollama's silent default
    assert payload["format"] == "json" and "think" not in payload


def test_silent_model_times_out_but_steady_output_does_not(monkeypatch):
    from app.core.llm_client import OllamaClient, OllamaTimeoutError

    _patch_stream(monkeypatch, [_FakeStream([{"response": "x", "done": False}, {"response": "y", "done": True}], raise_after=1)])
    with pytest.raises(OllamaTimeoutError) as e:
        OllamaClient().generate(prompt="p", max_retries=0)
    assert "no output" in str(e.value)


def test_a_stream_that_ends_early_is_an_error_not_a_partial_answer(monkeypatch):
    from app.core.llm_client import OllamaClient, OllamaResponseError

    _patch_stream(monkeypatch, [_FakeStream([{"response": '{"a": [1,', "done": False}])])
    with pytest.raises(OllamaResponseError):
        OllamaClient().generate(prompt="p", max_retries=0)


def test_runaway_generation_is_stopped_by_the_total_cap(monkeypatch):
    from app.config import OllamaSettings
    from app.core.llm_client import OllamaClient, OllamaTimeoutError

    _patch_stream(monkeypatch, [_FakeStream([{"response": "x", "done": False}] * 50)])
    client = OllamaClient(OllamaSettings(max_total_seconds=0.0))
    with pytest.raises(OllamaTimeoutError) as e:
        client.generate(prompt="p", max_retries=0)
    assert "was stopped" in str(e.value)


def test_schema_is_sent_and_falls_back_to_plain_json_when_rejected(monkeypatch):
    from app.core.llm_client import OllamaClient

    schema = {"type": "object", "properties": {"a": {"type": "integer"}}}
    sent = _patch_stream(monkeypatch, [
        _FakeStream([], status=400, body=b"bad schema"),
        _FakeStream([{"response": '{"a": 1}', "done": True}]),
    ])
    out = OllamaClient().generate(prompt="p", json_schema=schema, max_retries=0)
    assert out == '{"a": 1}'
    assert sent[0]["format"] == schema and sent[1]["format"] == "json"   # a rejected schema is not a failed attempt


def test_thinking_is_switched_off_for_hybrid_reasoning_models(monkeypatch):
    from app.config import OllamaSettings
    from app.core.llm_client import OllamaClient

    sent = _patch_stream(monkeypatch, [_FakeStream([{"response": "ok", "done": True}])] * 2)
    OllamaClient(OllamaSettings(chat_model="qwen3:4b")).generate(prompt="p")
    OllamaClient(OllamaSettings(chat_model="phi4-mini:latest")).generate(prompt="p")
    assert sent[0]["think"] is False and "think" not in sent[1]


def test_model_that_does_not_fit_in_ram_is_refused_not_loaded(monkeypatch):
    import types
    from app.core.llm_client import OllamaClient, OllamaMemoryError

    monkeypatch.setattr(OllamaClient, "_is_loaded", lambda self, m: False)
    monkeypatch.setattr(OllamaClient, "_installed_size_gb", lambda self, m: 2.3)
    def with_free(gb):
        monkeypatch.setitem(__import__("sys").modules, "psutil", types.SimpleNamespace(
            virtual_memory=lambda: types.SimpleNamespace(available=int(gb * 1024 ** 3))))

    with_free(0.8)   # less than the working memory plus headroom: refuse
    with pytest.raises(OllamaMemoryError) as e:
        OllamaClient().check_memory("phi4-mini:latest")
    assert "not enough free memory" in str(e.value)
    # The model file itself may be larger than free RAM: the weights are memory-mapped, so that alone is no reason
    # to refuse (this is the case that measured fine on the 8 GB laptop).
    with_free(1.6)
    OllamaClient().check_memory("phi4-mini:latest")
    with_free(0.8)
    # Already loaded: nothing more to load, so no refusal.
    monkeypatch.setattr(OllamaClient, "_is_loaded", lambda self, m: True)
    OllamaClient().check_memory("phi4-mini:latest")


def test_router_gives_local_providers_the_output_schema():
    seen = {}

    class SchemaProvider(FakeProvider):
        supports_schema = True

        def complete(self, *, system, user, json_mode, temperature, max_tokens=None, timeout_s=None, json_schema=None):
            seen["schema"] = json_schema
            return '{"answer": 1}'

    _router({"local": SchemaProvider("local", local=True)}, routing={"req_extract": ["local"]}).generate_json(
        "req_extract", system="s", user="u", schema=Out)
    assert seen["schema"]["properties"]["answer"]


def test_a_task_list_field_answered_with_a_string_is_split_not_rejected():
    from app.core.understanding.contracts import ProposedTask

    t = ProposedTask(title="Reset password link", acceptance_criteria="- Link expires after 30 minutes\n- Link is single-use",
                     skill_tags="auth; email")
    assert t.acceptance_criteria == ["Link expires after 30 minutes", "Link is single-use"]
    assert t.skill_tags == ["auth", "email"]


def test_metadata_enums_are_coerced_but_content_stays_strict():
    from pydantic import ValidationError
    from app.core.understanding.contracts import ExtractedRequirement

    echoed = ExtractedRequirement(statement="Users can log in.", kind="FUNCTIONAL|NON_FUNCTIONAL|CONSTRAINT",
                                  priority_hint="must", quote="Users can log in", section_id="sec_0")
    assert echoed.kind == "FUNCTIONAL" and echoed.priority_hint == "MUST"
    with pytest.raises(ValidationError):   # missing quote/section is never papered over
        ExtractedRequirement(statement="Users can log in.", kind="FUNCTIONAL")
