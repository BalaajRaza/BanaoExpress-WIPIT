"""
Seen on wipit.dev: every restart or redeploy of the Render container wiped the installation-token file, so the server
made a new token and every open tab was refused ("Missing or invalid X-WIPIT-Token"). The web app read that 401 as
an ended sign-in and sent the person back to the sign-in page.

Now a hosted server derives the token from WIPIT_JWT_SECRET, so it is the same after a restart, and the refusal
carries `code: INSTALL_TOKEN_INVALID` so the web app can fetch the current token and retry instead of signing out.
"""
import asyncio
import json

import pytest
from starlette.requests import Request
from starlette.responses import Response

from app.core import security

SECRET = "not-a-real-secret"  # a fake test value; kept short so the secret scan never mistakes it for a key


@pytest.fixture
def token_file(tmp_path, monkeypatch):
    path = tmp_path / ".wipit_token"
    monkeypatch.setattr(security, "get_token_file_path", lambda: path)
    return path


def _restart(token_file):
    """A container restart: the disk (and the token file on it) is gone."""
    if token_file.exists():
        token_file.unlink()


def test_a_hosted_server_keeps_its_token_across_restarts(token_file, monkeypatch):
    monkeypatch.setenv("WIPIT_HOSTED", "1")
    monkeypatch.setenv("WIPIT_JWT_SECRET", SECRET)

    before = security.get_or_create_token()
    _restart(token_file)
    after = security.get_or_create_token()

    assert before == after
    assert security.verify_token(before)
    assert SECRET not in before and len(before) >= 40          # derived, not the secret itself
    assert not token_file.exists()                             # nothing written to the wiped disk


def test_rotating_the_secret_rotates_the_token(token_file, monkeypatch):
    monkeypatch.setenv("WIPIT_HOSTED", "1")
    monkeypatch.setenv("WIPIT_JWT_SECRET", SECRET)
    old = security.get_or_create_token()
    monkeypatch.setenv("WIPIT_JWT_SECRET", SECRET + "-rotated")
    assert security.get_or_create_token() != old
    assert not security.verify_token(old)


def test_a_laptop_install_still_keeps_its_token_in_a_file(token_file, monkeypatch):
    monkeypatch.delenv("WIPIT_HOSTED", raising=False)
    monkeypatch.setenv("WIPIT_ENV", "development")
    monkeypatch.setenv("WIPIT_JWT_SECRET", SECRET)
    token = security.get_or_create_token()
    assert token_file.read_text(encoding="utf-8").strip() == token
    assert security.get_or_create_token() == token


def test_a_stale_token_is_refused_with_a_code_the_web_app_can_act_on(monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_SECURITY", "1")
    from app.main import security_middleware

    req = Request({
        "type": "http", "method": "GET", "path": "/api/v1/projects", "query_string": b"", "path_params": {},
        "headers": [(b"host", b"localhost"), (b"x-wipit-token", b"token-from-before-the-restart")],
    })

    async def call_next(_):
        return Response(status_code=200)

    response = asyncio.run(security_middleware(req, call_next))
    assert response.status_code == 401
    assert json.loads(response.body)["code"] == "INSTALL_TOKEN_INVALID"
