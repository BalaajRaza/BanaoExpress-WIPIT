"""
GitHub sign-in (OAuth web flow), used to learn who someone is on GitHub.

What we ask for: `read:user user:email`. What we keep: the account id, login, display name, avatar and the list of
verified emails (which become trusted commit identities). The access token is used for two requests and thrown
away, so there is nothing to leak or revoke later.

Keys come from the environment / `.env` like every other secret: WIPIT_GITHUB_CLIENT_ID and
WIPIT_GITHUB_CLIENT_SECRET. Create the OAuth App at https://github.com/settings/developers with the callback
URL `http://localhost:5199/auth/github/callback` (or wherever WIPit is served).
"""
import logging
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import urlencode

import httpx

from app.core.ai.secrets import get_secret
from app.core.security import create_access_token, decode_access_token, is_origin_allowed

CLIENT_ID_ENV = "WIPIT_GITHUB_CLIENT_ID"
CLIENT_SECRET_ENV = "WIPIT_GITHUB_CLIENT_SECRET"
AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
API = "https://api.github.com"
SCOPES = "read:user user:email"
STATE_PURPOSE = "github_oauth"


class GithubError(Exception):
    """Something went wrong talking to GitHub; the message is safe to show the user."""


@dataclass
class GithubProfile:
    github_id: str
    login: str
    name: Optional[str]
    avatar_url: Optional[str]
    primary_email: Optional[str]
    verified_emails: List[str] = field(default_factory=list)


# Tests replace this to avoid the network.
http_client_factory: Callable[[], httpx.Client] = lambda: httpx.Client(timeout=15)


def is_configured() -> bool:
    return bool(get_secret(CLIENT_ID_ENV) and get_secret(CLIENT_SECRET_ENV))


def redirect_uri_ok(redirect_uri: str) -> bool:
    """Only send people back to a WIPit address we already trust (our own front end)."""
    try:
        parsed = httpx.URL(redirect_uri)
    except Exception:
        return False
    origin = f"{parsed.scheme}://{parsed.host}" + (f":{parsed.port}" if parsed.port else "")
    # WIPit runs on this machine, so any loopback port is fine (dev server, bundled app, a different port).
    loopback = parsed.scheme in ("http", "https") and parsed.host in ("localhost", "127.0.0.1", "::1")
    return parsed.path == "/auth/github/callback" and (loopback or is_origin_allowed(origin))


def make_state(user_id: Optional[str]) -> str:
    """A signed, short-lived state value. `uid` is set when a signed-in user is linking their account."""
    return create_access_token({"purpose": STATE_PURPOSE, "nonce": secrets.token_urlsafe(12), "uid": user_id},
                               expires_delta=timedelta(minutes=10))


def read_state(state: str) -> Dict[str, Any]:
    payload = decode_access_token(state or "")
    if not payload or payload.get("purpose") != STATE_PURPOSE:
        raise GithubError("This sign-in link expired. Start again.")
    return payload


LINK_PURPOSE = "github_link"


def make_link_token(user_id: str, profile: GithubProfile) -> str:
    """Remember a verified GitHub profile for ten minutes while the person proves they own the existing account."""
    return create_access_token({
        "purpose": LINK_PURPOSE, "uid": user_id, "gid": profile.github_id, "login": profile.login,
        "name": profile.name, "avatar": profile.avatar_url, "primary": profile.primary_email,
        "emails": profile.verified_emails,
    }, expires_delta=timedelta(minutes=10))


def read_link_token(token: str) -> "tuple[str, GithubProfile]":
    payload = decode_access_token(token or "")
    if not payload or payload.get("purpose") != LINK_PURPOSE:
        raise GithubError("This link expired. Start the GitHub sign-in again.")
    return str(payload["uid"]), GithubProfile(
        github_id=str(payload["gid"]), login=payload["login"], name=payload.get("name"),
        avatar_url=payload.get("avatar"), primary_email=payload.get("primary"),
        verified_emails=list(payload.get("emails") or []))


def authorize_url(state: str, redirect_uri: str) -> str:
    if not is_configured():
        raise GithubError("GitHub sign-in isn't set up on this server yet. The admin needs to set WIPIT_GITHUB_CLIENT_ID "
                          "and WIPIT_GITHUB_CLIENT_SECRET (the server's environment variables, or .env on a laptop install).")
    return AUTHORIZE_URL + "?" + urlencode({
        "client_id": get_secret(CLIENT_ID_ENV), "redirect_uri": redirect_uri, "scope": SCOPES,
        "state": state, "allow_signup": "true",
    })


def fetch_profile(code: str, redirect_uri: str) -> GithubProfile:
    """Trade the one-time code for a token, read the profile and verified emails, and drop the token."""
    if not is_configured():
        raise GithubError("GitHub sign-in isn't set up yet.")
    with http_client_factory() as http:
        try:
            res = http.post(TOKEN_URL, headers={"Accept": "application/json"}, data={
                "client_id": get_secret(CLIENT_ID_ENV), "client_secret": get_secret(CLIENT_SECRET_ENV),
                "code": code, "redirect_uri": redirect_uri,
            })
            body = res.json()
        except (httpx.HTTPError, ValueError) as e:
            raise GithubError("Couldn't reach GitHub. Check your connection and try again.") from e
        token = body.get("access_token")
        if not token:
            raise GithubError("GitHub didn't accept that sign-in. Start again.")
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
        try:
            user = http.get(f"{API}/user", headers=headers)
            emails = http.get(f"{API}/user/emails", headers=headers)
            if user.status_code != 200:
                raise GithubError("GitHub didn't share your profile. Start again.")
            profile = user.json()
            email_rows = emails.json() if emails.status_code == 200 else []
        except (httpx.HTTPError, ValueError) as e:
            raise GithubError("Couldn't read your GitHub profile. Try again.") from e

    verified = [str(r.get("email", "")).strip().lower() for r in email_rows
                if isinstance(r, dict) and r.get("verified") and r.get("email")]
    primary = next((str(r["email"]).strip().lower() for r in email_rows
                    if isinstance(r, dict) and r.get("primary") and r.get("verified") and r.get("email")), None)
    if not primary and verified:
        primary = verified[0]
    return GithubProfile(
        github_id=str(profile.get("id")), login=str(profile.get("login") or "").lower(),
        name=profile.get("name"), avatar_url=profile.get("avatar_url"),
        primary_email=primary, verified_emails=sorted(set(verified)),
    )


# ---------------------------------------------------------------------------------------------------------------
# Finding someone's GitHub account from their email (a suggestion only: connecting still needs the OAuth sign-in)
# ---------------------------------------------------------------------------------------------------------------
LOOKUP_TOKEN_ENV = "WIPIT_GITHUB_TOKEN"   # optional; raises GitHub's search limit from 10 to 30 requests a minute
_LOOKUP_TTL = 600
_lookup_cache: Dict[str, "tuple[float, Optional[Dict[str, Any]]]"] = {}


def _lookup_headers() -> Dict[str, str]:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = get_secret(LOOKUP_TOKEN_ENV)
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _account(row: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(row, dict) or not row.get("login") or row.get("type", "User") != "User":
        return None
    return {"login": str(row["login"]), "avatar_url": row.get("avatar_url"), "html_url": row.get("html_url"),
            "name": row.get("name")}


def find_account_by_email(email: str) -> Optional[Dict[str, Any]]:
    """
    The public GitHub account that uses `email`, or None. Tries, in order:
      1. commits authored with that address (GitHub links a commit to an account only for that account's verified
         emails, so this also finds people whose profile email is private);
      2. a profile whose public email is exactly that address.
    Raises GithubError when GitHub can't be asked (offline, rate limited). Results are cached for ten minutes.
    """
    import time
    email = (email or "").strip().lower()
    if not email or "@" not in email:
        return None
    hit = _lookup_cache.get(email)
    if hit and time.time() - hit[0] < _LOOKUP_TTL:
        return hit[1]
    headers = _lookup_headers()
    found: Optional[Dict[str, Any]] = None
    try:
        with http_client_factory() as http:
            def get(url, params=None):
                res = http.get(url, headers=headers, params=params)
                if res.status_code == 401 and headers.pop("Authorization", None):
                    # An expired or revoked WIPIT_GITHUB_TOKEN: carry on without it rather than report "not found".
                    logging.getLogger("wipit.github").warning("GitHub rejected WIPIT_GITHUB_TOKEN; searching without it.")
                    res = http.get(url, headers=headers, params=params)
                return res

            res = get(f"{API}/search/commits", params={"q": f"author-email:{email}", "per_page": 5})
            if res.status_code in (403, 429):
                raise GithubError("GitHub is busy right now. Try again in a minute.")
            if res.status_code == 200:
                for item in res.json().get("items") or []:
                    commit_email = str(((item.get("commit") or {}).get("author") or {}).get("email") or "").lower()
                    found = _account(item.get("author")) if commit_email == email else None
                    if found:
                        break
            if not found:
                res = get(f"{API}/search/users", params={"q": f"{email} in:email", "per_page": 5})
                if res.status_code in (403, 429):
                    raise GithubError("GitHub is busy right now. Try again in a minute.")
                if res.status_code == 200:
                    for item in (res.json().get("items") or [])[:3]:
                        # Search matches loosely; only accept a profile whose public email is exactly this address.
                        prof = get(f"{API}/users/{item.get('login')}")
                        if prof.status_code == 200 and str(prof.json().get("email") or "").lower() == email:
                            found = _account(prof.json())
                            break
    except (httpx.HTTPError, ValueError) as e:
        raise GithubError("Couldn't reach GitHub. Check your connection and try again.") from e
    _lookup_cache[email] = (time.time(), found)
    return found
