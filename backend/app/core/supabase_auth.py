"""
Sign in with GitHub or Google through Supabase Auth.

Supabase only runs the OAuth round trip; WIPit keeps its own accounts and sessions. The flow is PKCE:
  1. The browser makes a random `code_verifier`, keeps it in sessionStorage and sends its SHA-256 `code_challenge`
     to /auth/supabase/start, which returns Supabase's authorize URL.
  2. Supabase sends the browser back to WIPit's /auth/supabase/callback?code=...
  3. The browser posts the code and its verifier to WIPit; the server exchanges them with Supabase (server to
     server) for the Supabase user, then signs the person in to WIPit. Only the browser that started the flow
     holds the verifier, so a code captured or planted by someone else is useless.

Configuration (environment or the laptop's .env, never wipit.toml or the database):
  SUPABASE_URL       https://<project-ref>.supabase.co
  SUPABASE_ANON_KEY  the project's anon / publishable key (public by design; the service_role key is never needed)
Which providers are on is read from the Supabase project itself (/auth/v1/settings), so turning GitHub or Google
on or off in the Supabase dashboard is all it takes.
"""
import base64
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import httpx

from app.core.ai.secrets import get_secret
from app.core.security import is_origin_allowed

logger = logging.getLogger("wipit.supabase_auth")

PROVIDERS = ("github", "google")
CALLBACK_PATH = "/auth/supabase/callback"
_CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{43,128}$")
_SETTINGS_TTL = 300
_settings_cache: Dict[str, Any] = {"at": 0.0, "url": None, "value": None}


class SupabaseAuthError(Exception):
    """Sign-in through Supabase failed; the message is safe to show (never contains keys or tokens)."""


def _setting(name: str) -> Optional[str]:
    # Tests read only the environment, never the developer's .env.
    if os.environ.get("WIPIT_TESTING") == "1":
        return (os.environ.get(name) or "").strip() or None
    return get_secret(name)


def project_url() -> Optional[str]:
    url = (_setting("SUPABASE_URL") or "").strip().rstrip("/")
    return url if url.startswith("https://") or url.startswith("http://localhost") else None


def anon_key() -> Optional[str]:
    return _setting("SUPABASE_ANON_KEY") or _setting("SUPABASE_PUBLISHABLE_KEY")


def is_configured() -> bool:
    return bool(project_url() and anon_key())


def _headers() -> Dict[str, str]:
    return {"apikey": anon_key() or "", "Content-Type": "application/json"}


def enabled_providers() -> Dict[str, bool]:
    """{"github": bool, "google": bool} as switched on in the Supabase project; all False when not set up."""
    off = {p: False for p in PROVIDERS}
    url = project_url()
    if not url or not anon_key():
        return off
    now = time.time()
    if _settings_cache["url"] == url and _settings_cache["value"] is not None and now - _settings_cache["at"] < _SETTINGS_TTL:
        return dict(_settings_cache["value"])
    try:
        res = httpx.get(f"{url}/auth/v1/settings", headers=_headers(), timeout=8)
        external = res.json().get("external", {}) if res.status_code == 200 else {}
    except (httpx.HTTPError, ValueError) as e:
        logger.warning("Couldn't read Supabase auth settings: %s", type(e).__name__)
        return off  # not cached: try again next time
    value = {p: bool(external.get(p)) for p in PROVIDERS}
    _settings_cache.update(at=now, url=url, value=value)
    return dict(value)


def redirect_ok(redirect_uri: str) -> bool:
    """Only send people back to WIPit's own callback page (any loopback port, or a trusted origin)."""
    try:
        parsed = httpx.URL(redirect_uri)
    except Exception:
        return False
    if parsed.query or parsed.fragment:
        return False
    origin = f"{parsed.scheme}://{parsed.host}" + (f":{parsed.port}" if parsed.port else "")
    loopback = parsed.scheme in ("http", "https") and parsed.host in ("localhost", "127.0.0.1", "::1")
    return parsed.path == CALLBACK_PATH and (loopback or is_origin_allowed(origin))


def authorize_url(provider: str, redirect_uri: str, code_challenge: str) -> str:
    if provider not in PROVIDERS:
        raise SupabaseAuthError("That sign-in option isn't available.")
    if not _CHALLENGE.match(code_challenge or ""):
        raise SupabaseAuthError("The sign-in request was malformed. Reload the page and try again.")
    url = project_url()
    if not url or not anon_key():
        raise SupabaseAuthError("Sign-in with GitHub or Google isn't set up on this server. Set SUPABASE_URL and "
                                "SUPABASE_ANON_KEY in the server's environment.")
    if not enabled_providers().get(provider):
        raise SupabaseAuthError(f"{provider.title()} sign-in is turned off in the Supabase project.")
    query = {"provider": provider, "redirect_to": redirect_uri, "code_challenge": code_challenge,
             "code_challenge_method": "s256"}
    if provider == "github":
        query["scopes"] = "read:user user:email"
    return f"{url}/auth/v1/authorize?{urlencode(query)}"


def exchange_code(code: str, code_verifier: str) -> Dict[str, Any]:
    """Trade the one-time code (plus this browser's verifier) for the Supabase user. Raises SupabaseAuthError."""
    url = project_url()
    if not url or not anon_key():
        raise SupabaseAuthError("Sign-in with GitHub or Google isn't set up on this server.")
    try:
        res = httpx.post(f"{url}/auth/v1/token", params={"grant_type": "pkce"}, headers=_headers(),
                         json={"auth_code": code, "code_verifier": code_verifier}, timeout=15)
    except httpx.HTTPError as e:
        raise SupabaseAuthError("Couldn't reach the sign-in service. Try again.") from e
    try:
        body = res.json()
    except ValueError:
        body = {}
    if res.status_code != 200 or not isinstance(body, dict) or not body.get("user"):
        logger.warning("Supabase refused a sign-in code (HTTP %s): %s", res.status_code,
                       str(body.get("error_description") or body.get("msg") or body.get("error") or "")[:200])
        raise SupabaseAuthError("This sign-in link expired or was already used. Start again.")
    # WIPit doesn't keep the Supabase session: end it so its refresh token can't be used later.
    access = body.get("access_token")
    if access:
        try:
            httpx.post(f"{url}/auth/v1/logout", params={"scope": "local"},
                       headers={**_headers(), "Authorization": f"Bearer {access}"}, timeout=5)
        except httpx.HTTPError:
            pass
    return body["user"]


@dataclass
class SocialIdentity:
    provider: str          # "github" or "google"
    subject: str           # the provider's own account id (GitHub numeric id, Google `sub`)
    email: Optional[str]   # lower-case; only trusted when email_verified
    email_verified: bool
    name: Optional[str]
    avatar_url: Optional[str]
    username: Optional[str]  # GitHub login


def identity_from_user(user: Dict[str, Any], provider: str) -> SocialIdentity:
    """The identity the person just used, from the Supabase user record. Raises SupabaseAuthError."""
    match = None
    for ident in user.get("identities") or []:
        if isinstance(ident, dict) and ident.get("provider") == provider:
            match = ident
            break
    if not match:
        raise SupabaseAuthError(f"{provider.title()} didn't return an account. Start again.")
    data = match.get("identity_data") or {}
    subject = str(data.get("provider_id") or data.get("sub") or match.get("provider_id") or match.get("id") or "").strip()
    if not subject or subject == "None":
        raise SupabaseAuthError(f"{provider.title()} didn't return an account. Start again.")
    email = (data.get("email") or "").strip().lower() or None
    verified = bool(data.get("email_verified")) and bool(email)
    username = (data.get("user_name") or data.get("preferred_username") or "").strip().lower() or None
    return SocialIdentity(
        provider=provider, subject=subject, email=email, email_verified=verified,
        name=(data.get("full_name") or data.get("name") or None),
        avatar_url=(data.get("avatar_url") or data.get("picture") or None),
        username=username if provider == "github" else None,
    )


def to_github_profile(ident: SocialIdentity):
    """A GitHub identity in the shape the existing GitHub linking code expects."""
    from app.core.github import GithubProfile
    if not ident.username:
        raise SupabaseAuthError("GitHub didn't share your username. Start again.")
    verified = [ident.email] if ident.email and ident.email_verified else []
    return GithubProfile(github_id=ident.subject, login=ident.username, name=ident.name, avatar_url=ident.avatar_url,
                         primary_email=verified[0] if verified else None, verified_emails=verified)


def b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()
