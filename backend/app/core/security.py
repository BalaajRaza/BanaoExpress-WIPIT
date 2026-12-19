import os
import re
import secrets
from pathlib import Path
from typing import Optional

from app.config import get_settings


def get_token_file_path() -> Path:
    settings = get_settings()
    configured_path = Path(settings.security.token_path)
    if not configured_path.is_absolute():
        # Resolve relative to project root (where data/ is)
        base_dir = Path(__file__).resolve().parent.parent.parent
        return (base_dir / configured_path).resolve()
    return configured_path.resolve()


_INSTALL_TOKEN_LABEL = b"wipit-install-token-v1"


def _hosted_install_token() -> Optional[str]:
    """On a hosted server, the installation token is derived from WIPIT_JWT_SECRET so it survives restarts.

    A hosted container's disk is wiped on every restart or redeploy, so a token kept in a file changed each time and
    every open tab was refused until reloaded. HMAC-SHA256 is one-way: the token (which /session hands to any browser
    anyway) reveals nothing about the secret. Rotating WIPIT_JWT_SECRET rotates this token too.
    """
    import base64
    import hashlib
    import hmac as _hmac

    from app.config import is_hosted

    secret = os.environ.get("WIPIT_JWT_SECRET", "").strip()
    if not secret or not is_hosted():
        return None
    digest = _hmac.new(secret.encode("utf-8"), _INSTALL_TOKEN_LABEL, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def get_or_create_token() -> str:
    """Return the installation token: derived from WIPIT_JWT_SECRET when hosted, else read from (or created in) a file."""
    derived = _hosted_install_token()
    if derived:
        return derived

    token_path = get_token_file_path()
    token_path.parent.mkdir(parents=True, exist_ok=True)

    if token_path.is_file():
        try:
            token = token_path.read_text(encoding="utf-8").strip()
            if token:
                return token
        except Exception:
            pass

    token = secrets.token_urlsafe(32)
    token_path.write_text(token, encoding="utf-8")
    try:
        os.chmod(token_path, 0o600)
    except Exception:
        pass
    return token


def verify_token(token: Optional[str]) -> bool:
    """Verify that the supplied token matches the active installation token."""
    if not token:
        return False
    current_token = get_or_create_token()
    return secrets.compare_digest(token.strip(), current_token)


def is_origin_allowed(origin: Optional[str]) -> bool:
    """Check if the requesting Origin is in the allowed origins list."""
    if not origin:
        return True
    settings = get_settings()
    normalized_origin = origin.rstrip("/").lower()
    allowed = {o.rstrip("/").lower() for o in settings.security.allowed_origins}
    if normalized_origin in allowed:
        return True
    pattern = settings.security.allowed_origin_regex
    return bool(pattern) and re.fullmatch(pattern, normalized_origin) is not None


def is_host_allowed(host_header: Optional[str]) -> bool:
    """
    Validate Host header to protect against DNS rebinding attacks.
    Allowed hosts: localhost, 127.0.0.1, testserver, the configured bind host, and `security.allowed_hosts`
    (WIPIT_ALLOWED_HOSTS, e.g. "api.wipit.dev" on the hosted backend).
    """
    if not host_header:
        return True
    settings = get_settings()
    # Strip port if present
    host = host_header.split(":")[0].strip().lower()
    allowed = {"localhost", "127.0.0.1", "testserver", settings.general.host.lower()}
    allowed.update(h.lower() for h in settings.security.allowed_hosts)
    return host in allowed


# =========================================================================
# Authentication: Password Hashing & JWT Token Management
# =========================================================================

try:
    import bcrypt
    _HAS_BCRYPT = True
except ImportError:
    _HAS_BCRYPT = False

import hashlib
import hmac
import jwt
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

# A new signing key for every server run: logins end when WIPIT stops, so the sign-in page is always the first
# thing you see after starting it (and no well-known default key exists that could be used to forge a login).
# Set WIPIT_JWT_SECRET only if sessions should deliberately survive restarts.
SECRET_KEY = os.environ.get("WIPIT_JWT_SECRET") or secrets.token_urlsafe(48)
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 7


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt (or standard PBKDF2 fallback)."""
    if not password:
        raise ValueError("Password cannot be empty.")
    if _HAS_BCRYPT:
        pwd_bytes = password.encode("utf-8")
        salt = bcrypt.gensalt(rounds=12)
        return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")
    else:
        salt = secrets.token_hex(16)
        h = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
        return f"pbkdf2:sha256:{salt}:{h.hex()}"


def verify_password(plain_password: str, hashed_password: Optional[str]) -> bool:
    """Verify a plaintext password against a stored bcrypt or PBKDF2 hash."""
    if not plain_password or not hashed_password:
        return False
    try:
        if hashed_password.startswith("pbkdf2:sha256:"):
            parts = hashed_password.split(":")
            if len(parts) == 4:
                salt = parts[2]
                expected_hex = parts[3]
                computed = hashlib.pbkdf2_hmac("sha256", plain_password.encode("utf-8"), salt.encode("utf-8"), 100_000)
                return hmac.compare_digest(computed.hex(), expected_hex)
        elif _HAS_BCRYPT:
            return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False
    return False


def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Encode payload claims into a signed PyJWT access token."""
    to_encode = data.copy()
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate a signed PyJWT access token."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except Exception:
        return None

