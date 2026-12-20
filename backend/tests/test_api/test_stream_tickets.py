"""
Seen in wipit.dev's server log: the live-updates stream was opened as
`/api/v1/events/stream?...&access_token=<sign-in token>`, so every sign-in token was written to the access log, and
anyone who could read the log could act as that user for a week.

The stream is now opened with a one-time ticket, asked for with the normal Authorization header. No route accepts
a sign-in token from the URL any more.
"""
import asyncio

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.api import authz
from app.core import stream_tickets
from app.core.security import create_access_token
from app.models import User


class _Route:
    def __init__(self, path):
        self.path = path


def _request(path: str, query: str = "", headers=None) -> Request:
    return Request({
        "type": "http", "method": "GET", "path": path, "query_string": query.encode(), "route": _Route(path),
        "path_params": {}, "headers": [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
    })


class _Session:
    def __init__(self, inner):
        self.inner = inner

    def get(self, *a, **k):
        return self.inner.get(*a, **k)

    def close(self):
        pass


@pytest.fixture
def user(db_session, monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_SECURITY", "1")
    u = User(email="ticket@example.com", name="Ticket", role="PM", hashed_password="x", is_active=True)
    db_session.add(u)
    db_session.commit()
    return u


def _authorize(db_session, request):
    asyncio.run(authz.authorize(request, db=_Session(db_session)))
    return request.state.user_id


def test_a_sign_in_token_in_the_url_is_refused(db_session, user):
    token = create_access_token({"sub": user.id})
    with pytest.raises(HTTPException) as stream:
        _authorize(db_session, _request(authz.STREAM_ROUTE, f"access_token={token}"))
    assert stream.value.status_code == 401
    with pytest.raises(HTTPException) as other:
        _authorize(db_session, _request(f"{authz.PREFIX}/notifications", f"access_token={token}"))
    assert other.value.status_code == 401


def test_a_ticket_opens_the_stream_once(db_session, user):
    ticket = stream_tickets.issue(user.id)
    assert _authorize(db_session, _request(authz.STREAM_ROUTE, f"ticket={ticket}")) == user.id
    with pytest.raises(HTTPException) as again:  # replaying the logged URL gets nothing
        _authorize(db_session, _request(authz.STREAM_ROUTE, f"ticket={ticket}"))
    assert again.value.status_code == 401


def test_an_expired_ticket_is_refused(db_session, user, monkeypatch):
    ticket = stream_tickets.issue(user.id)
    real = stream_tickets.time.monotonic
    monkeypatch.setattr(stream_tickets.time, "monotonic", lambda: real() + stream_tickets.TTL_SECONDS + 1)
    with pytest.raises(HTTPException):
        _authorize(db_session, _request(authz.STREAM_ROUTE, f"ticket={ticket}"))


def test_a_made_up_ticket_is_refused(db_session, user):
    with pytest.raises(HTTPException):
        _authorize(db_session, _request(authz.STREAM_ROUTE, "ticket=not-a-real-ticket"))


def test_tickets_are_issued_only_to_a_signed_in_user(client, db_session, user):
    install = {"X-WIPIT-Token": client.get("/api/v1/session").json()["token"]}  # sent by the app on every call
    headers = {**install, "Authorization": f"Bearer {create_access_token({'sub': user.id})}"}
    res = client.post("/api/v1/events/ticket", headers=headers)
    assert res.status_code == 200
    assert stream_tickets.redeem(res.json()["ticket"]) == user.id
    assert client.post("/api/v1/events/ticket", headers=install).status_code == 401


# ---- The installation token never travels in a URL either ------------------------------------------------------
# The stream used to be opened as `/events/stream?token=<installation token>&ticket=...`. The ticket already vouches
# for both tokens (it is only issued to a request that sent them in headers), so the URL carries the ticket alone,
# and the middleware no longer reads `?token=` anywhere.

def _through_middleware(path: str, query: str = "", headers=None) -> int:
    """Status of a request after the installation-token middleware (200 = handed on to authorization)."""
    from starlette.responses import Response
    from app.main import security_middleware
    req = Request({
        "type": "http", "method": "GET", "path": path, "query_string": query.encode(), "path_params": {},
        "headers": [(b"host", b"localhost")] + [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()],
    })

    async def call_next(_):
        return Response(status_code=200)

    return asyncio.run(security_middleware(req, call_next)).status_code


def test_the_installation_token_in_the_url_is_refused(client, user):
    install = client.get("/api/v1/session").json()["token"]
    assert _through_middleware(f"{authz.PREFIX}/projects", f"token={install}") == 401
    assert _through_middleware(authz.STREAM_ROUTE, f"token={install}") == 401          # no ticket: refused
    assert _through_middleware(f"{authz.PREFIX}/projects", headers={"X-WIPIT-Token": install}) == 200


def test_the_stream_needs_only_its_ticket_in_the_url(db_session, user):
    ticket = stream_tickets.issue(user.id)
    assert _through_middleware(authz.STREAM_ROUTE, f"ticket={ticket}") == 200          # handed on...
    assert _authorize(db_session, _request(authz.STREAM_ROUTE, f"ticket={ticket}")) == user.id   # ...and checked
    # A ticket opens nothing but the stream.
    assert _through_middleware(f"{authz.PREFIX}/projects", f"ticket={stream_tickets.issue(user.id)}") == 401
