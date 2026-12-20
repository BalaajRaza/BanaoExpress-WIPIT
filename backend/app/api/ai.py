"""AI provider status & connection test (improve02 §4.2). Never returns API keys."""
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.core.ai import get_router
from app.core.ai.types import AIError

router = APIRouter(prefix="/ai", tags=["AI Providers"])


class _Ping(BaseModel):
    ok: bool


@router.get("/providers")
def list_providers() -> List[Dict[str, Any]]:
    """Configured providers with availability. Cloud providers report only configured / not configured."""
    return get_router().status()


@router.post("/providers/{name}/test")
def test_provider(name: str) -> Dict[str, Any]:
    """Send a tiny, content-free request to verify connectivity and credentials."""
    ai = get_router()
    provider = ai.providers.get(name)
    if not provider:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Unknown provider '{name}'")
    caps = provider.caps()
    try:
        result = ai._run(provider, caps, system="You are a connectivity check. Reply with JSON only.",
                         user='Return exactly {"ok": true}', schema=_Ping, temperature=0.0,
                         max_tokens=20, timeout_s=30)
    except AIError as e:
        return {"name": name, "ok": False, "error": str(e)}
    return {"name": name, "ok": bool(result.data.ok), "latency_ms": result.latency_ms, "model": caps.model}
