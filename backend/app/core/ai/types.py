from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class AIError(Exception):
    """Base class for provider-layer errors."""


class ProviderUnavailable(AIError):
    """Provider cannot be used right now (offline, not configured, auth failure, 5xx)."""


class ProviderRateLimited(AIError):
    def __init__(self, message: str, retry_after_seconds: Optional[float] = None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class StructuredOutputError(AIError):
    """The model's output could not be validated against the schema, even after one repair attempt."""


class AIUnavailable(AIError):
    """No provider in the task's route could produce a valid result."""

    def __init__(self, task: str, attempts: List[Dict[str, Any]]):
        reasons = "; ".join(f"{a['provider']}: {a['outcome']}" for a in attempts) or "no providers routed"
        super().__init__(f"No AI provider could complete '{task}' ({reasons})")
        self.task = task
        self.attempts = attempts


@dataclass(frozen=True)
class ProviderCaps:
    name: str
    type: str
    is_local: bool
    model: Optional[str]
    context_tokens: int
    json_mode: bool
    rpm_limit: Optional[int] = None
    rpd_limit: Optional[int] = None


@dataclass
class LLMResult:
    """Validated structured output plus everything an AIDecision must record about how it was produced."""

    data: BaseModel
    raw_text: str
    provider: str
    provider_type: str
    model: Optional[str]
    latency_ms: int
    repaired: bool
    data_egress: bool
    attempts: List[Dict[str, Any]] = field(default_factory=list)

    def decision_meta(self) -> Dict[str, Any]:
        """Fields for decision_service.create(...)."""
        return {
            "engine": "LLM",
            "provider": self.provider if self.provider_type == "ollama" else f"{self.provider_type}:{self.provider}",
            "model": self.model,
            "data_egress": self.data_egress,
        }
