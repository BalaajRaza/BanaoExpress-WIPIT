"""
LLM providers (improve02 §4.2.2).

- OllamaProvider: local, the default, always preferred for anything touching code.
- OpenAICompatibleProvider: any OpenAI-compatible /chat/completions endpoint. xAI (Grok) and
  Google Gemini both document such endpoints; base URL and model id come from wipit.toml.
"""
import time
from typing import List, Optional, Protocol

import httpx

from app.config import AIProviderSettings
from app.core.ai.secrets import get_secret
from app.core.ai.types import ProviderCaps, ProviderRateLimited, ProviderUnavailable
from app.core.llm_client import OllamaClient, OllamaClientError


class LLMProvider(Protocol):
    name: str

    def caps(self) -> ProviderCaps: ...
    def is_available(self) -> bool: ...
    def complete(self, *, system: str, user: str, json_mode: bool, temperature: float,
                 max_tokens: Optional[int], timeout_s: Optional[float]) -> str: ...
    def embed(self, texts: List[str]) -> List[List[float]]: ...


class OllamaProvider:
    def __init__(self, name: str, cfg: AIProviderSettings, client: Optional[OllamaClient] = None):
        self.name = name
        self.cfg = cfg
        self.client = client or OllamaClient()
        if cfg.base_url:
            self.client.base_url = cfg.base_url.rstrip("/")

    def caps(self) -> ProviderCaps:
        return ProviderCaps(name=self.name, type="ollama", is_local=True, model=self.cfg.model,
                            context_tokens=self.cfg.context_tokens, json_mode=True)

    def is_available(self) -> bool:
        try:
            return self.client.is_alive(auto_start=False)
        except Exception:
            return False

    # The router passes the output schema to providers that set this; Ollama turns it into a grammar so the
    # model can only write valid shapes (a list stays a list, an enum stays one of its values).
    supports_schema = True

    def complete(self, *, system, user, json_mode, temperature, max_tokens=None, timeout_s=None, json_schema=None) -> str:
        if not self.is_available():
            raise ProviderUnavailable("Ollama is not running")
        try:
            # max_retries=0: the router decides about fallbacks; a cap keeps slow local models bounded.
            # `timeout_s` is a cloud-style per-call limit and is deliberately not applied here: local calls are
            # streamed, bounded by the silence limit and max_total_seconds from [ollama] instead.
            return self.client.generate(prompt=user, system=system, model=self.cfg.model,
                                        format_json=json_mode, temperature=temperature, max_retries=0,
                                        max_tokens=max_tokens, raise_on_truncation=bool(max_tokens),
                                        json_schema=json_schema)
        except OllamaClientError as e:
            raise ProviderUnavailable(str(e)) from e

    def embed(self, texts: List[str]) -> List[List[float]]:
        try:
            return self.client.get_embeddings_batch(texts, model=self.cfg.embed_model)
        except OllamaClientError as e:
            raise ProviderUnavailable(str(e)) from e


class OpenAICompatibleProvider:
    def __init__(self, name: str, cfg: AIProviderSettings, secrets_path: str = "./data/secrets.toml",
                 http: Optional[httpx.Client] = None):
        self.name = name
        self.cfg = cfg
        self.secrets_path = secrets_path
        self._http = http

    def caps(self) -> ProviderCaps:
        return ProviderCaps(name=self.name, type="openai_compatible", is_local=False, model=self.cfg.model,
                            context_tokens=self.cfg.context_tokens, json_mode=self.cfg.json_mode,
                            rpm_limit=self.cfg.rpm_limit, rpd_limit=self.cfg.rpd_limit)

    def _key(self) -> Optional[str]:
        return get_secret(self.cfg.api_key_env, self.secrets_path)

    def is_available(self) -> bool:
        return bool(self.cfg.base_url and self.cfg.model and self._key())

    def complete(self, *, system, user, json_mode, temperature, max_tokens=None, timeout_s=None) -> str:
        key = self._key()
        if not (self.cfg.base_url and self.cfg.model):
            raise ProviderUnavailable(f"Provider '{self.name}' is missing base_url or model in wipit.toml")
        if not key:
            raise ProviderUnavailable(f"No API key found in env var / secrets entry '{self.cfg.api_key_env}'")

        # The configured model first, then fallbacks when it is overloaded, timing out or out of quota.
        models = [self.cfg.model] + [m for m in (self.cfg.fallback_models or []) if m and m != self.cfg.model]
        # A model that just failed (overloaded, timed out, out of quota) is skipped for a few minutes so every
        # call doesn't wait for it again. If every model is cooling down, try them all anyway.
        now = time.monotonic()
        cooling = getattr(self, "_cooldown", {})
        self._cooldown = cooling
        ready = [m for m in models if cooling.get(m, 0) <= now] or models
        errors = []
        rate_limited: Optional[ProviderRateLimited] = None
        for model in ready:
            try:
                text = self._complete_one(model, key, system, user, json_mode, temperature, max_tokens, timeout_s)
                self.last_model = model
                cooling.pop(model, None)
                return text
            except ProviderRateLimited as e:
                rate_limited = e
                errors.append(f"{model}: rate limited")
                cooling[model] = time.monotonic() + max(60.0, float(e.retry_after_seconds or 60.0))
            except ProviderUnavailable as e:
                if "authentication" in str(e):
                    raise
                errors.append(f"{model}: {e}")
                if model != ready[-1]:
                    cooling[model] = time.monotonic() + 300.0
        if rate_limited and len(errors) == sum(1 for x in errors if x.endswith("rate limited")):
            raise rate_limited
        raise ProviderUnavailable("; ".join(errors))

    def _complete_one(self, model, key, system, user, json_mode, temperature, max_tokens, timeout_s) -> str:
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temperature,
        }
        if max_tokens:
            body["max_tokens"] = max_tokens
        if json_mode and self.cfg.json_mode:
            body["response_format"] = {"type": "json_object"}

        url = f"{self.cfg.base_url.rstrip('/')}/chat/completions"
        headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
        timeout = timeout_s or self.cfg.timeout_seconds
        try:
            if self._http is not None:
                res = self._http.post(url, json=body, headers=headers, timeout=timeout)
            else:
                with httpx.Client(timeout=timeout) as client:
                    res = client.post(url, json=body, headers=headers)
        except httpx.TimeoutException as e:
            raise ProviderUnavailable(f"timed out after {timeout:.0f}s") from e
        except httpx.HTTPError as e:
            raise ProviderUnavailable(f"network error: {type(e).__name__}") from e

        if res.status_code == 429:
            retry_after = res.headers.get("retry-after")
            try:
                seconds = float(retry_after) if retry_after else None
            except ValueError:
                seconds = None
            raise ProviderRateLimited("provider returned 429 (rate limited)", seconds)
        if res.status_code in (401, 403):
            raise ProviderUnavailable(f"authentication rejected (HTTP {res.status_code}); check the API key")
        if res.status_code >= 400:
            # Never include request content or headers in the error (it may contain document text / keys).
            raise ProviderUnavailable(f"HTTP {res.status_code} from provider")
        try:
            choice = res.json()["choices"][0]
            content = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError, ValueError) as e:
            raise ProviderUnavailable("unexpected response shape from provider") from e
        # "length" means the answer was cut off at max_tokens: the router retries with more room instead of
        # trying to repair half a JSON document (which silently drops whatever didn't fit).
        self.last_finish_reason = choice.get("finish_reason") if isinstance(choice, dict) else None
        return content

    def embed(self, texts: List[str]) -> List[List[float]]:
        raise ProviderUnavailable("Embeddings are local-only by design")


def build_provider(name: str, cfg: AIProviderSettings, secrets_path: str) -> LLMProvider:
    if cfg.type == "ollama":
        return OllamaProvider(name, cfg)
    if cfg.type == "openai_compatible":
        return OpenAICompatibleProvider(name, cfg, secrets_path=secrets_path)
    raise ValueError(f"Unknown provider type '{cfg.type}' for provider '{name}'")


def timed(fn, *args, **kwargs):
    start = time.monotonic()
    value = fn(*args, **kwargs)
    return value, int((time.monotonic() - start) * 1000)
