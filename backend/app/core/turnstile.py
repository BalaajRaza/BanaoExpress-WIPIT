"""
Cloudflare Turnstile (the "are you human" check on sign-up).

TURNSTILE_SITE_KEY is public and handed to the browser by /auth/providers; TURNSTILE_SECRET_KEY stays on the server
and is used to check each token with Cloudflare. With no secret set the check is off (laptop installs, tests).
"""
import logging
import os
from typing import Optional

import httpx

from app.core.ai.secrets import get_secret

logger = logging.getLogger("wipit.turnstile")

VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"


def site_key() -> Optional[str]:
    # Environment first, then the laptop's .env (tests read only the environment, never the developer's .env).
    if os.environ.get("WIPIT_TESTING") == "1":
        return (os.environ.get("TURNSTILE_SITE_KEY") or "").strip() or None
    return get_secret("TURNSTILE_SITE_KEY")


def _secret() -> Optional[str]:
    if os.environ.get("WIPIT_TESTING") == "1" and os.environ.get("WIPIT_TEST_TURNSTILE") != "1":
        return None
    return get_secret("TURNSTILE_SECRET_KEY")


def enabled() -> bool:
    return bool(_secret())


def verify(token: Optional[str], remote_ip: Optional[str] = None) -> Optional[str]:
    """None when the visitor passed (or the check is off); otherwise a message to show them."""
    secret = _secret()
    if not secret:
        return None
    if not token:
        return "Complete the human check before creating your account."
    data = {"secret": secret, "response": token}
    if remote_ip:
        data["remoteip"] = remote_ip
    try:
        res = httpx.post(VERIFY_URL, data=data, timeout=10)
        body = res.json()
    except (httpx.HTTPError, ValueError) as e:
        # Cloudflare unreachable: fail closed, a bot shouldn't get in because their network blipped.
        logger.warning("Turnstile verification unavailable: %s", type(e).__name__)
        return "We couldn't run the human check. Try again in a moment."
    if body.get("success"):
        return None
    logger.info("Turnstile rejected a sign-up: %s", body.get("error-codes"))
    return "The human check expired or failed. Complete it again and resubmit."
