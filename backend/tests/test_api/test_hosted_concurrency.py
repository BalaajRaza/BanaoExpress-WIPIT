"""Production lessons: the live-updates stream must not hold a pooled database connection.

On the hosted server (Postgres, pool of 10) every open tab kept one connection for as long as its event stream
was open, through the authorization dependency's session. A few tabs drained the pool and every other request
waited 30 s for a connection: login, PRD upload and the workspace all hung.
"""
import asyncio
import inspect

from starlette.requests import Request

from app.api import authz, events
from app.core import stream_tickets
from app.models import User


class _TrackedSession:
    """Wraps a real session and records whether it was handed back."""

    def __init__(self, inner):
        self.inner, self.closed = inner, False

    def get(self, *a, **k):
        return self.inner.get(*a, **k)

    def close(self):
        self.closed = True


class _Route:
    path = authz.STREAM_ROUTE


def _stream_request(ticket: str) -> Request:
    return Request({
        "type": "http", "method": "GET", "path": authz.STREAM_ROUTE, "headers": [],
        "query_string": f"ticket={ticket}".encode(), "route": _Route(), "path_params": {},
    })


def test_authorize_returns_the_connection_before_a_live_stream(db_session, monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_SECURITY", "1")
    user = User(email="stream@example.com", name="Stream", role="PM", hashed_password="x", is_active=True)
    db_session.add(user)
    db_session.commit()
    tracked = _TrackedSession(db_session)

    asyncio.run(authz.authorize(_stream_request(stream_tickets.issue(user.id)), db=tracked))

    assert tracked.closed is True


def test_event_stream_route_takes_no_database_dependency():
    params = inspect.signature(events.sse_event_generator).parameters
    assert "db" not in params
    route_params = inspect.signature(events.stream_events if hasattr(events, "stream_events") else
                                     next(r.endpoint for r in events.router.routes if r.path.endswith("/stream"))).parameters
    assert "db" not in route_params
