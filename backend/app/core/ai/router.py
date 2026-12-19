"""
Task -> provider routing with consent, rate limits and validated structured output (improve02 §4.2).

    router.generate_json("req_extract", system=..., user=..., schema=ExtractionOutput, consent=effective_settings)

returns an LLMResult whose `data` is a validated pydantic model, or raises AIUnavailable listing what was
tried and why each provider was skipped/failed. It never guesses: an output that fails validation twice
(original + one repair) is a failure for that provider.
"""
import json
import logging
import time
import re
from typing import Any, Dict, List, Optional, Type

from pydantic import BaseModel, ValidationError

from app.config import AI_TASK_CONSENT, Settings, get_settings
from app.core.ai.providers import LLMProvider, build_provider, timed
from app.core.ai.rate_limit import RateLimiter, rate_limiter as default_rate_limiter
from app.core.ai.types import (
    AIUnavailable,
    LLMResult,
    ProviderRateLimited,
    ProviderUnavailable,
    StructuredOutputError,
)

logger = logging.getLogger("wipit.ai.router")

# Output-token caps per task: bounded latency on slow local models; truncation counts as a failure.
DEFAULT_MAX_TOKENS = {
    "doc_classify": 200,
    "req_extract": 1500,
    "decompose": 1800,
    "commit_judge": 600,
    "commit_intent": 400,
    "summarize": 400,
    "plan_understand": 6000,
    "plan_features": 12000,
    "plan_tasks": 12000,
}

# Cloud models answer fast and bill per token used, so the local latency caps above only cut their answers off:
# a 12 kB PRD yields ~1,500+ tokens of requirements, and Gemini 3.x also spends output tokens on thinking. A cut-off
# answer is invalid JSON, so extraction used to fall back to the rule-based engine on every real document.
CLOUD_MIN_TOKENS = 8192
CLOUD_MAX_TOKENS = 32768

REPAIR_PROMPT = (
    "Your previous output failed validation:\n{errors}\n\n"
    "Return ONLY the corrected JSON object that satisfies the required schema. No prose, no code fences."
)


def extract_json_object(text: str) -> Any:
    """Parse the first JSON object in a model response (tolerates code fences and leading prose)."""
    if text is None:
        raise ValueError("empty response")
    cleaned = text.strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", cleaned, re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start == -1 or end <= start:
            raise
        return json.loads(cleaned[start:end + 1])


def _consented(task: str, consent: Any) -> bool:
    flag = AI_TASK_CONSENT.get(task, "cloud_documents_allowed")
    if flag == "never" or consent is None:
        return False
    if isinstance(consent, dict):
        return bool(consent.get(flag))
    return bool(getattr(consent, flag, False))


class AIRouter:
    def __init__(
        self,
        settings: Optional[Settings] = None,
        providers: Optional[Dict[str, LLMProvider]] = None,
        limiter: Optional[RateLimiter] = None,
    ):
        self.settings = settings or get_settings()
        self.limiter = limiter or default_rate_limiter
        if providers is not None:
            self.providers = providers
        else:
            cfgs = self.settings.ai.provider_map(self.settings.ollama)
            self.providers = {
                name: build_provider(name, cfg, self.settings.ai.secrets_path) for name, cfg in cfgs.items()
            }

    # ------------------------------------------------------------------ introspection
    def route(self, task: str) -> List[str]:
        return [name for name in self.settings.ai.route(task) if name in self.providers]

    def status(self) -> List[Dict[str, Any]]:
        """Provider status for the UI. Never includes keys."""
        out = []
        for name, provider in self.providers.items():
            caps = provider.caps()
            cfg = self.settings.ai.provider_map(self.settings.ollama).get(name)
            out.append({
                "name": name,
                "type": caps.type,
                "is_local": caps.is_local,
                "model": caps.model,
                "configured": bool(provider.is_available()) if caps.is_local else bool(
                    cfg and cfg.base_url and cfg.model and provider.is_available()
                ),
                "available": provider.is_available(),
                "rpm_limit": caps.rpm_limit,
                "rpd_limit": caps.rpd_limit,
                "used_for": [task for task in AI_TASK_CONSENT if name in self.route(task)],
            })
        return out

    def has_cloud_route(self, task: str) -> bool:
        return any(not self.providers[n].caps().is_local for n in self.route(task))

    # ------------------------------------------------------------------ generation
    def generate_json(
        self,
        task: str,
        *,
        system: str,
        user: str,
        schema: Type[BaseModel],
        consent: Any = None,
        temperature: float = 0.1,
        max_tokens: Optional[int] = None,
        timeout_s: Optional[float] = None,
        wait_for_rate_limit: bool = False,
    ) -> LLMResult:
        """
        wait_for_rate_limit: when a consented cloud provider is only out of its per-minute budget, wait for a
        slot (up to ~65 s) instead of falling through to a weaker local model. Used by long planning jobs.
        """
        attempts: List[Dict[str, Any]] = []
        max_tokens = max_tokens or DEFAULT_MAX_TOKENS.get(task)
        for name in self.route(task):
            provider = self.providers[name]
            caps = provider.caps()
            if not caps.is_local and not _consented(task, consent):
                attempts.append({"provider": name, "outcome": "skipped: project has not consented to cloud use"})
                continue
            if not provider.is_available():
                attempts.append({"provider": name, "outcome": "skipped: not available"})
                continue
            limited = None if caps.is_local else self.limiter.check(name, caps.rpm_limit, caps.rpd_limit)
            if limited and wait_for_rate_limit and "daily" not in limited:
                wait = self.limiter.seconds_until_free(name, caps.rpm_limit)
                if wait <= 70:
                    logger.info("AI task %s: waiting %.0fs for %s rate limit", task, wait, name)
                    time.sleep(wait + 0.5)
                    limited = self.limiter.check(name, caps.rpm_limit, caps.rpd_limit)
            if limited:
                attempts.append({"provider": name, "outcome": f"skipped: {limited}"})
                continue

            try:
                try:
                    result = self._run(provider, caps, system, user, schema, temperature, max_tokens, timeout_s)
                except ProviderRateLimited as e:
                    wait = e.retry_after_seconds or 30.0
                    if not (wait_for_rate_limit and wait <= 70):
                        raise
                    logger.info("AI task %s: %s returned 429, waiting %.0fs and retrying once", task, name, wait)
                    time.sleep(wait + 0.5)
                    result = self._run(provider, caps, system, user, schema, temperature, max_tokens, timeout_s)
                result.attempts = attempts + [{"provider": name, "outcome": "ok" + (" (after repair)" if result.repaired else "")}]
                return result
            except ProviderRateLimited as e:
                self.limiter.block(name, e.retry_after_seconds)
                attempts.append({"provider": name, "outcome": f"rate limited ({e})"})
            except ProviderUnavailable as e:
                attempts.append({"provider": name, "outcome": f"unavailable ({e})"})
            except StructuredOutputError as e:
                attempts.append({"provider": name, "outcome": f"invalid output ({e})"})
            logger.info("AI task %s: provider %s failed: %s", task, name, attempts[-1]["outcome"])

        raise AIUnavailable(task, attempts)

    def _run(self, provider, caps, system, user, schema, temperature, max_tokens, timeout_s) -> LLMResult:
        extra_kwargs = {"json_schema": schema.model_json_schema()} if getattr(provider, "supports_schema", False) else {}
        if not caps.is_local and max_tokens:
            max_tokens = max(max_tokens, CLOUD_MIN_TOKENS)
        raw, latency = timed(provider.complete, system=system, user=user, json_mode=caps.json_mode,
                             temperature=temperature, max_tokens=max_tokens, timeout_s=timeout_s, **extra_kwargs)
        # Cut off at the token cap: ask again with twice the room (once) rather than repairing a truncated answer.
        if (not caps.is_local and max_tokens and getattr(provider, "last_finish_reason", None) == "length"
                and max_tokens < CLOUD_MAX_TOKENS):
            max_tokens = min(max_tokens * 2, CLOUD_MAX_TOKENS)
            logger.info("AI output from %s was cut off; retrying with max_tokens=%d", caps.name, max_tokens)
            raw, extra = timed(provider.complete, system=system, user=user, json_mode=caps.json_mode,
                               temperature=temperature, max_tokens=max_tokens, timeout_s=timeout_s, **extra_kwargs)
            latency += extra
        repaired = False
        try:
            data = schema.model_validate(extract_json_object(raw))
        except (ValueError, ValidationError) as first_error:
            repaired = True
            repair_user = (
                f"{user}\n\n--- Your previous output ---\n{raw[:4000]}\n\n"
                + REPAIR_PROMPT.format(errors=str(first_error)[:1500])
            )
            raw, extra = timed(provider.complete, system=system, user=repair_user, json_mode=caps.json_mode,
                               temperature=0.0, max_tokens=max_tokens, timeout_s=timeout_s, **extra_kwargs)
            latency += extra
            try:
                data = schema.model_validate(extract_json_object(raw))
            except (ValueError, ValidationError) as second_error:
                raise StructuredOutputError(str(second_error)[:300]) from second_error

        return LLMResult(
            data=data,
            raw_text=raw,
            provider=caps.name,
            provider_type=caps.type,
            model=getattr(provider, "last_model", None) or caps.model,
            latency_ms=latency,
            repaired=repaired,
            data_egress=not caps.is_local,
        )


_router: Optional[AIRouter] = None


def get_router() -> AIRouter:
    global _router
    if _router is None:
        _router = AIRouter()
    return _router


def reset_router() -> None:
    """For tests / after configuration changes."""
    global _router
    _router = None
