"""
Verify the Gemini setup without printing the key.

    python backend/scripts/check_gemini.py

1. Confirms a key is present (environment variable or data/secrets.toml).
2. Lists the models this key can use and checks the model configured in wipit.toml.
3. Sends one tiny, content-free JSON request through WIPIT's provider layer.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.core.ai.router import AIRouter  # noqa: E402
from app.core.ai.secrets import get_secret  # noqa: E402

PROVIDER = "gemini"


class Ping(BaseModel):
    ok: bool


def main() -> int:
    settings = get_settings()
    cfg = settings.ai.providers.get(PROVIDER)
    if not cfg:
        print(f"[x] No [ai.providers.{PROVIDER}] section in wipit.toml.")
        return 1
    key = get_secret(cfg.api_key_env, settings.ai.secrets_path)
    if not key:
        print(f"[x] No key found. Paste it into data/secrets.toml as {cfg.api_key_env} = \"...\"")
        return 1
    print(f"[ok] Key found ({len(key)} characters, not shown).")

    try:
        res = httpx.get(f"{cfg.base_url.rstrip('/')}/models", headers={"Authorization": f"Bearer {key}"}, timeout=20)
    except httpx.HTTPError as e:
        print(f"[x] Could not reach Google: {type(e).__name__}")
        return 1
    if res.status_code != 200:
        print(f"[x] Google rejected the key (HTTP {res.status_code}). Check it was copied completely.")
        return 1
    models = sorted(m.get("id", "").replace("models/", "") for m in res.json().get("data", []))
    text_models = [m for m in models if "flash" in m or "pro" in m]
    print(f"[ok] Key works. Text models available to you: {', '.join(text_models[:20]) or '(none listed)'}")
    if cfg.model not in models:
        print(f"[!] Configured model '{cfg.model}' is not in your list. Set `model = ...` in wipit.toml "
              f"to one of the models above (a 'flash' model is a good default).")
        return 1
    print(f"[ok] Configured model '{cfg.model}' is available.")

    router = AIRouter(settings=settings)
    provider = router.providers[PROVIDER]
    try:
        result = router._run(provider, provider.caps(), system="You are a connectivity check. Reply with JSON only.",
                             user='Return exactly {"ok": true}', schema=Ping, temperature=0.0,
                             max_tokens=20, timeout_s=30)
    except Exception as e:  # noqa: BLE001 - report any provider failure plainly
        print(f"[x] Test request failed: {e}")
        return 1
    print(f"[ok] Test request answered in {result.latency_ms} ms. Gemini is ready.")
    print("    Next: enable it per project (Project settings -> 'Requirement documents', or onboarding step 5).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
