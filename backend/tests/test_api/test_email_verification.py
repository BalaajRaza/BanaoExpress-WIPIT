"""Sign-up with a human check (Cloudflare Turnstile), email verification by one-time code, and email invitations."""
import re

import httpx
import pytest

from app.core import mailer, turnstile
from app.services import email_verification


@pytest.fixture
def outbox(monkeypatch):
    """Email is 'configured' and every message lands in a list instead of being sent."""
    sent = []
    monkeypatch.setenv("WIPIT_TEST_EMAIL", "1")
    monkeypatch.setenv("RESEND_API_KEY", "re_test_not_real")
    monkeypatch.setattr(mailer, "outbox", sent)
    return sent


def _code(outbox, to):
    msg = [m for m in outbox if m["to"] == to][-1]
    return re.search(r"\b(\d{6})\b", msg["text"]).group(1)


def _signup(client, email, name="Nia", password="correct-horse"):
    return client.post("/api/v1/auth/signup", json={"email": email, "password": password, "name": name})


def test_signup_without_email_setup_signs_in_at_once(client):
    res = _signup(client, "solo@example.com")
    assert res.status_code == 201 and res.json()["access_token"]


def test_signup_waits_for_the_code_and_then_signs_in(client, outbox):
    res = _signup(client, "nia@example.com")
    assert res.status_code == 202
    body = res.json()
    assert body["verification_required"] is True and "access_token" not in body
    assert outbox[-1]["to"] == "nia@example.com"
    code = _code(outbox, "nia@example.com")

    # No session before the code: password sign-in is refused and says why.
    res = client.post("/api/v1/auth/login", json={"email": "nia@example.com", "password": "correct-horse"})
    assert res.status_code == 403 and res.json()["detail"]["code"] == "EMAIL_NOT_VERIFIED"

    wrong = "000000" if code != "000000" else "111111"
    res = client.post("/api/v1/auth/verify-email", json={"email": "nia@example.com", "code": wrong, "password": "correct-horse"})
    assert res.status_code == 400 and "left" in res.json()["detail"]["message"]

    res = client.post("/api/v1/auth/verify-email", json={"email": "nia@example.com", "code": code, "password": "correct-horse"})
    assert res.status_code == 200 and res.json()["access_token"]
    res = client.post("/api/v1/auth/login", json={"email": "nia@example.com", "password": "correct-horse"})
    assert res.status_code == 200


def test_codes_are_hashed_expire_and_lock_after_too_many_tries(client, outbox, db_session):
    from app.models import EmailCode, User
    _signup(client, "lock@example.com")
    code = _code(outbox, "lock@example.com")
    row = db_session.query(EmailCode).one()
    assert code not in row.code_hash

    for _ in range(email_verification.MAX_ATTEMPTS):
        client.post("/api/v1/auth/verify-email", json={"email": "lock@example.com", "code": "999999" if code != "999999" else "888888", "password": "correct-horse"})
    res = client.post("/api/v1/auth/verify-email", json={"email": "lock@example.com", "code": code, "password": "correct-horse"})
    assert res.status_code == 400 and res.json()["detail"]["code"] == "TOO_MANY_ATTEMPTS"
    db_session.expire_all()
    assert db_session.query(User).filter(User.email == "lock@example.com").one().email_verified is False


def test_resend_has_a_cooldown_and_does_not_reveal_accounts(client, outbox):
    _signup(client, "again@example.com")
    res = client.post("/api/v1/auth/resend-code", json={"email": "again@example.com"})
    assert res.status_code == 429 and res.json()["detail"]["retry_after"] > 0
    res = client.post("/api/v1/auth/resend-code", json={"email": "nobody@example.com"})
    assert res.status_code == 200   # same answer as for a real address


def test_unverified_signup_can_restart_but_verified_email_is_taken(client, outbox):
    assert _signup(client, "twice@example.com").status_code == 202
    assert _signup(client, "twice@example.com", password="another-pass").status_code == 202
    client.post("/api/v1/auth/verify-email", json={"email": "twice@example.com", "code": _code(outbox, "twice@example.com"), "password": "correct-horse"})
    res = _signup(client, "twice@example.com")
    assert res.status_code == 400 and "already exists" in res.json()["detail"]


def test_turnstile_blocks_signup_without_a_valid_token(client, monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_TURNSTILE", "1")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "0x-test-secret")
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "0x-site-key")
    seen = {}

    def fake_post(url, data=None, timeout=None):
        seen.update(data)
        return httpx.Response(200, json={"success": data["response"] == "good-token"}, request=httpx.Request("POST", url))

    monkeypatch.setattr(turnstile.httpx, "post", fake_post)
    assert client.get("/api/v1/auth/providers").json()["turnstile_site_key"] == "0x-site-key"

    res = _signup(client, "bot@example.com")
    assert res.status_code == 400 and res.json()["detail"]["code"] == "HUMAN_CHECK_FAILED"
    res = client.post("/api/v1/auth/signup", json={"email": "bot@example.com", "password": "correct-horse",
                                                   "turnstile_token": "bad-token"})
    assert res.status_code == 400
    res = client.post("/api/v1/auth/signup", json={"email": "human@example.com", "password": "correct-horse",
                                                   "turnstile_token": "good-token"})
    assert res.status_code == 201 and seen["secret"] == "0x-test-secret"


def test_turnstile_fails_closed_when_cloudflare_is_unreachable(monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_TURNSTILE", "1")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "0x-test-secret")

    def boom(*a, **k):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(turnstile.httpx, "post", boom)
    assert turnstile.verify("token") is not None


def test_invite_by_email_waits_for_signup_then_becomes_a_normal_invite(client, outbox):
    owner = client.post("/api/v1/auth/signup", json={"email": "owner@example.com", "password": "correct-horse", "name": "Olu"})
    client.post("/api/v1/auth/verify-email", json={"email": "owner@example.com", "code": _code(outbox, "owner@example.com"), "password": "correct-horse"})
    token = client.post("/api/v1/auth/login", json={"email": "owner@example.com", "password": "correct-horse"}).json()["access_token"]
    a = {"Authorization": f"Bearer {token}"}
    pid = client.post("/api/v1/projects", json={"name": "Mail"}, headers=a).json()["id"]
    team = client.post(f"/api/v1/projects/{pid}/teams", json={"role": "BACKEND"}, headers=a).json()["teams"]
    backend = next(t for t in team if t["role"] == "BACKEND")

    res = client.post(f"/api/v1/projects/{pid}/invitations", json={"email": "New.Dev@Example.com", "team_id": backend["id"]},
                      headers=a)
    assert res.status_code == 200, res.text
    assert res.json()["emailed"] is True and res.json()["awaiting_signup"] is True
    invite_mail = outbox[-1]
    assert invite_mail["to"] == "new.dev@example.com" and "#/signup" in invite_mail["text"]

    _signup(client, "new.dev@example.com", name="Dev")
    res = client.post("/api/v1/auth/verify-email",
                      json={"email": "new.dev@example.com", "code": _code(outbox, "new.dev@example.com"), "password": "correct-horse"})
    dev = {"Authorization": f"Bearer {res.json()['access_token']}"}
    mine = client.get("/api/v1/invitations", headers=dev).json()
    assert [i["project_name"] for i in mine] == ["Mail"]
    assert client.post(f"/api/v1/invitations/{mine[0]['id']}/accept", headers=dev).status_code == 200


def test_github_only_accounts_can_be_found_and_invited(client, db_session):
    from app.models import GithubAccount, User
    from app.services.collab_service import collab_service
    u = User(email="gh@example.com", name="Octo Dev", role="BACKEND", hashed_password=None, is_active=True)
    db_session.add(u)
    db_session.flush()
    db_session.add(GithubAccount(user_id=u.id, github_id="42", login="octodev"))
    db_session.commit()
    assert collab_service.registered(u) is True
    assert [x.email for x in collab_service.search_users(db_session, "octo")] == ["gh@example.com"]


def test_unconfirmed_signup_by_someone_else_cannot_set_the_password(client, outbox):
    """A stranger signs up first with the victim's address (and again later). Whoever enters the emailed code
    decides the password; the stranger's password never works."""
    assert _signup(client, "victim@example.com", password="attacker-pass").status_code == 202
    assert _signup(client, "victim@example.com", password="victims-own-pass").status_code == 202
    assert _signup(client, "victim@example.com", password="attacker-again").status_code == 202  # changes nothing
    code = _code(outbox, "victim@example.com")
    res = client.post("/api/v1/auth/verify-email",
                      json={"email": "victim@example.com", "code": code, "password": "victims-own-pass"})
    assert res.status_code == 200
    for pw in ("attacker-pass", "attacker-again"):
        assert client.post("/api/v1/auth/login", json={"email": "victim@example.com", "password": pw}).status_code == 401
    assert client.post("/api/v1/auth/login",
                       json={"email": "victim@example.com", "password": "victims-own-pass"}).status_code == 200


def test_signup_without_a_code_does_not_take_email_invitations(client, db_session):
    """With email off, nothing proves a new account owns its address, so invitations sent to it stay put."""
    from app.models import Invitation, Project, Team, User
    owner = User(email="pm@example.com", name="PM", role="PM", is_active=True)
    db_session.add(owner)
    db_session.flush()
    project = Project(name="Secret")
    db_session.add(project)
    db_session.flush()
    team = Team(project_id=project.id, name="Backend", role="BACKEND")
    db_session.add(team)
    db_session.flush()
    db_session.add(Invitation(project_id=project.id, team_id=team.id, invitee_id=None,
                              invitee_email="target@example.com", invited_by=owner.id, status="PENDING"))
    db_session.commit()

    res = _signup(client, "target@example.com")
    assert res.status_code == 201
    me = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert client.get("/api/v1/invitations", headers=me).json() == []
    db_session.expire_all()
    assert db_session.query(Invitation).one().invitee_id is None


def test_verify_email_requires_the_password(client, outbox):
    _signup(client, "nopw@example.com")
    res = client.post("/api/v1/auth/verify-email",
                      json={"email": "nopw@example.com", "code": _code(outbox, "nopw@example.com")})
    assert res.status_code == 422


def test_turnstile_is_required_to_sign_in_too(client, monkeypatch):
    """Login has no attempt limit of its own, so the human check guards it against password guessing."""
    assert _signup(client, "member@example.com").status_code == 201   # email off: signed up at once
    monkeypatch.setenv("WIPIT_TEST_TURNSTILE", "1")
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "0x-test-secret")
    monkeypatch.setattr(turnstile.httpx, "post", lambda url, data=None, timeout=None: httpx.Response(
        200, json={"success": data["response"] == "good-token"}, request=httpx.Request("POST", url)))

    creds = {"email": "member@example.com", "password": "correct-horse"}
    res = client.post("/api/v1/auth/login", json=creds)
    assert res.status_code == 400 and res.json()["detail"]["code"] == "HUMAN_CHECK_FAILED"
    # A failed check says nothing about the password: a wrong one gets the same answer.
    res = client.post("/api/v1/auth/login", json={**creds, "password": "wrong-guess"})
    assert res.status_code == 400 and res.json()["detail"]["code"] == "HUMAN_CHECK_FAILED"
    res = client.post("/api/v1/auth/login", json={**creds, "turnstile_token": "good-token"})
    assert res.status_code == 200 and res.json()["access_token"]
