"""
One-time tickets for opening the live-updates stream.

A browser's EventSource cannot send an Authorization header, so the stream used to take the sign-in token in its
URL, where every proxy and access log (Render's included) recorded it: anyone who could read a log line could act
as that user for the token's lifetime. Now the app asks for a ticket with its normal Authorization header and opens
the stream with that instead. A ticket opens one stream, once, within TTL_SECONDS, and is useless afterwards, so
the URL that lands in the log no longer grants anything.

Kept in this process's memory: the hosted server runs a single worker (WEB_CONCURRENCY=1, required by the
in-process event bus anyway), and a ticket only has to live long enough for the browser to open the stream.
"""
import secrets
import threading
import time
from typing import Dict, Optional, Tuple

TTL_SECONDS = 60
MAX_OUTSTANDING = 10_000

_tickets: Dict[str, Tuple[str, float]] = {}
_lock = threading.Lock()


def _prune(now: float) -> None:
    for key in [k for k, (_, expires) in _tickets.items() if expires <= now]:
        del _tickets[key]


def issue(user_id: str) -> str:
    """A fresh single-use ticket for this user."""
    ticket = secrets.token_urlsafe(32)
    now = time.monotonic()
    with _lock:
        _prune(now)
        if len(_tickets) >= MAX_OUTSTANDING:  # never grows without bound, whatever a client does
            _tickets.pop(next(iter(_tickets)))
        _tickets[ticket] = (user_id, now + TTL_SECONDS)
    return ticket


def redeem(ticket: Optional[str]) -> Optional[str]:
    """The user the ticket was issued to, or None if it is unknown, used or expired. A ticket works only once."""
    if not ticket:
        return None
    with _lock:
        entry = _tickets.pop(ticket, None)
    if not entry:
        return None
    user_id, expires = entry
    return user_id if expires > time.monotonic() else None
