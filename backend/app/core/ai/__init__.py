"""
WIPIT AI provider layer (improve02 §4.2): providers, routing, consent, rate limits, structured output.

Local Ollama is the default for every task. Cloud providers (OpenAI-compatible endpoints such as
xAI Grok or Google Gemini) are used only when routed in wipit.toml AND consented per project.
"""
from app.core.ai.router import AIRouter, get_router, reset_router  # noqa: F401
from app.core.ai.types import AIUnavailable, LLMResult, StructuredOutputError  # noqa: F401
