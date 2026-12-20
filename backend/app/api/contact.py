"""The public contact form on wipit.dev: emails the message to the team, with replies going to the sender."""
import logging
import os
import re
import time
from collections import deque
from typing import Deque, Dict, Optional

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.core import mailer, turnstile

router = APIRouter(tags=["Contact"])
logger = logging.getLogger("wipit.contact")

DEFAULT_TO = "contact@wipit.dev"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
# A few messages per address per hour stops a script flooding the inbox (Turnstile stops most of them first).
LIMIT, WINDOW = 5, 3600
_recent: Dict[str, Deque[float]] = {}


class ContactRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., max_length=255)
    company: Optional[str] = Field(None, max_length=160)
    message: str = Field(..., min_length=10, max_length=5000)
    turnstile_token: Optional[str] = Field(None, max_length=4096)


def recipient() -> str:
    return (os.environ.get("WIPIT_CONTACT_TO") or "").strip() or DEFAULT_TO


def _one_line(value: Optional[str]) -> str:
    """Header-safe: no line breaks, so a name can't add headers to the email."""
    return re.sub(r"[\r\n]+", " ", (value or "").strip())


def _allow(ip: str) -> bool:
    now = time.time()
    hits = _recent.setdefault(ip, deque())
    while hits and now - hits[0] > WINDOW:
        hits.popleft()
    if len(hits) >= LIMIT:
        return False
    hits.append(now)
    return True


@router.post("/contact", status_code=status.HTTP_202_ACCEPTED)
def send_contact(req: ContactRequest, request: Request):
    name, email, company = _one_line(req.name), _one_line(req.email).lower(), _one_line(req.company)
    errors = {}
    if not name:
        errors["name"] = "Enter your name."
    if not EMAIL_RE.match(email):
        errors["email"] = "Enter a valid email address, like you@company.com."
    if len(req.message.strip()) < 10:
        errors["message"] = "Tell us a little more (at least 10 characters)."
    if errors:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail={"message": "Check the highlighted fields.", "fields": errors})

    ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "unknown")
    problem = turnstile.verify(req.turnstile_token, ip)
    if problem:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail=problem.replace("before creating your account", "before sending"))
    if not _allow(ip):
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                            detail="You've sent several messages already. Try again in an hour, or email us directly.")
    if not mailer.is_configured():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail=f"The contact form isn't available right now. Email {recipient()} instead.")

    text = (f"From: {name} <{email}>\n" + (f"Company: {company}\n" if company else "")
            + f"\n{req.message.strip()}\n\n-- Sent from the contact form on wipit.dev")
    try:
        mailer.send(recipient(), f"Contact form: {name}"[:200], text, reply_to=email)
    except mailer.EmailError as e:
        logger.warning("Contact form email failed: %s", e)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY,
                            detail=f"We couldn't send your message. Email {recipient()} instead.")
    return {"status": "sent"}
