"""
Access tokens for private repositories connected by URL.

A hosted WIPit fetches a repository every couple of minutes, so it has to keep the token. Rules:

- The token is never part of a stored URL, a draft, a log line or an API response.
- It is stored encrypted (Fernet) in `repositories.access_token_enc`.
- git gets it through environment config (an `Authorization` header scoped to the repository's host), so it
  doesn't appear on a command line or in the clone's `.git/config`.

Encryption key, first found:
1. WIPIT_REPO_TOKEN_KEY (any string; a dedicated key that can be rotated on its own)
2. WIPIT_JWT_SECRET (already required, and stable, on a hosted server)
3. data/repo_token.key, created once (laptop installs, whose JWT key is random per run)
Changing the key makes stored tokens unreadable: the repository then asks for its token again.
"""
import base64
import hashlib
import os
import re
import secrets
from pathlib import Path
from typing import Dict, Optional, Tuple
from urllib.parse import urlsplit

from cryptography.fernet import Fernet, InvalidToken

KEY_FILE = Path("data") / "repo_token.key"
_CREDENTIALS = re.compile(r"^(https?://)([^/@\s]+)@")


def _key_material() -> str:
    for name in ("WIPIT_REPO_TOKEN_KEY", "WIPIT_JWT_SECRET"):
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    KEY_FILE.parent.mkdir(parents=True, exist_ok=True)
    if not KEY_FILE.exists():
        KEY_FILE.write_text(secrets.token_urlsafe(48), encoding="utf-8")
        try:
            os.chmod(KEY_FILE, 0o600)
        except OSError:
            pass
    return KEY_FILE.read_text(encoding="utf-8").strip()


def _fernet() -> Fernet:
    digest = hashlib.sha256(("wipit-repo-token:" + _key_material()).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(digest))


def encrypt(token: Optional[str]) -> Optional[str]:
    token = (token or "").strip()
    return _fernet().encrypt(token.encode()).decode() if token else None


def decrypt(value: Optional[str]) -> Optional[str]:
    """The token, or None when there is none or the key changed since it was stored."""
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError):
        return None


def split_credentials(url: str) -> Tuple[str, Optional[str]]:
    """`https://<token>@host/x.git` -> (`https://host/x.git`, token). `user:token@` keeps the token part."""
    url = (url or "").strip()
    m = _CREDENTIALS.match(url)
    if not m:
        return url, None
    cred = m.group(2)
    token = cred.split(":", 1)[1] if ":" in cred else cred
    return m.group(1) + url[m.end():], (token or None)


def _username_for(host: str) -> str:
    host = host.lower()
    if "gitlab" in host:
        return "oauth2"
    if "bitbucket" in host:
        return "x-token-auth"
    return "x-access-token"   # GitHub (classic and fine-grained tokens) and most others


def git_auth_env(url: str, token: Optional[str]) -> Dict[str, str]:
    """Environment that makes git send the token to this repository's host only (https URLs)."""
    if not token:
        return {}
    parts = urlsplit((url or "").strip())
    if parts.scheme not in ("https", "http") or not parts.hostname:
        return {}
    basic = base64.b64encode(f"{_username_for(parts.hostname)}:{token}".encode()).decode()
    origin = f"{parts.scheme}://{parts.netloc.rsplit('@', 1)[-1]}/"
    return {"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": f"http.{origin}.extraHeader",
            "GIT_CONFIG_VALUE_0": f"Authorization: Basic {basic}"}
