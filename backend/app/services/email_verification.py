"""
Email verification with one-time codes (sign-up).

- A 6-digit code is emailed; only its HMAC is stored, keyed with the server's JWT secret.
- A code expires after CODE_MINUTES, allows MAX_ATTEMPTS wrong guesses, and a new one can be requested every
  RESEND_SECONDS. Requesting a new code invalidates the old ones.
- Verification only applies when the server can send email (see `required`); otherwise accounts start verified.
"""
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.core import mailer
from app.models import EmailCode, User

CODE_MINUTES = 15
MAX_ATTEMPTS = 5
RESEND_SECONDS = 60


class VerificationError(Exception):
    def __init__(self, message: str, code: str = "INVALID_CODE", retry_after: Optional[int] = None):
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


def required() -> bool:
    """Ask new accounts for a code when the server can send one. WIPIT_EMAIL_VERIFICATION=off turns it off."""
    if (os.environ.get("WIPIT_EMAIL_VERIFICATION") or "").strip().lower() in ("0", "off", "false", "no"):
        return False
    return mailer.is_configured()


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash(user_id: str, code: str) -> str:
    from app.core.security import SECRET_KEY
    return hmac.new(SECRET_KEY.encode(), f"{user_id}:{code}".encode(), hashlib.sha256).hexdigest()


def send_code(db: Session, user: User) -> None:
    """Email a fresh code (respecting the resend cooldown). Raises VerificationError or mailer.EmailError."""
    latest = (db.query(EmailCode).filter(EmailCode.user_id == user.id, EmailCode.consumed_at.is_(None))
              .order_by(EmailCode.created_at.desc()).first())
    if latest and latest.created_at:
        created = latest.created_at.replace(tzinfo=None)
        wait = RESEND_SECONDS - int((_now() - created).total_seconds())
        if wait > 0:
            raise VerificationError(f"A code was just sent. You can ask for another in {wait} seconds.",
                                    code="RESEND_TOO_SOON", retry_after=wait)
    code = f"{secrets.randbelow(1_000_000):06d}"
    db.query(EmailCode).filter(EmailCode.user_id == user.id, EmailCode.consumed_at.is_(None)).update(
        {EmailCode.consumed_at: _now()}, synchronize_session=False)
    db.add(EmailCode(user_id=user.id, purpose="SIGNUP", code_hash=_hash(user.id, code),
                     expires_at=_now() + timedelta(minutes=CODE_MINUTES), created_at=_now()))
    db.commit()
    mailer.send_verification_code(user.email, code, CODE_MINUTES)


def verify(db: Session, user: User, code: str) -> None:
    """Mark the user verified if `code` matches their latest live code; raise VerificationError otherwise."""
    code = "".join(ch for ch in (code or "") if ch.isdigit())
    row = (db.query(EmailCode).filter(EmailCode.user_id == user.id, EmailCode.consumed_at.is_(None))
           .order_by(EmailCode.created_at.desc()).first())
    if row is None:
        raise VerificationError("That code has expired. Send a new one.", code="CODE_EXPIRED")
    if row.expires_at.replace(tzinfo=None) < _now():
        row.consumed_at = _now()
        db.commit()
        raise VerificationError("That code has expired. Send a new one.", code="CODE_EXPIRED")
    if row.attempts >= MAX_ATTEMPTS:
        raise VerificationError("Too many wrong codes. Send a new one.", code="TOO_MANY_ATTEMPTS")
    if len(code) != 6 or not hmac.compare_digest(row.code_hash, _hash(user.id, code)):
        row.attempts += 1
        left = MAX_ATTEMPTS - row.attempts
        db.commit()
        if left <= 0:
            raise VerificationError("Too many wrong codes. Send a new one.", code="TOO_MANY_ATTEMPTS")
        raise VerificationError(f"That code isn't right. {left} {'try' if left == 1 else 'tries'} left.")
    row.consumed_at = _now()
    user.email_verified = True
    db.commit()
