"""Sign in with GitHub / Google through Supabase Auth (PKCE), with Supabase's HTTP API faked."""
import hashlib

import httpx
import pytest

from app.core import supabase_auth

URL = "https://proj.supabase.co"
REDIRECT = "http://localhost:3000/auth/supabase/callback"
VERIFIER = "v" * 64
CHALLENGE = supabase_auth.b64url(hashlib.sha256(VERIFIER.encode()).digest())


def _identity(provider, sub, email, verified=True, login=None, name="Ada Lovelace"):
    data = {"provider_id": sub, "sub": sub, "email": email, "email_verified": verified, "full_name": name,
            "avatar_url": "https://example.com/a.png"}
    if login:
        data["user_name"] = login
    return {"provider": provider, "identity_data": data}


@pytest.fixture
def supabase(monkeypatch):
    """Supabase is configured with GitHub and Google on; `state['user']` is what the next code exchange returns."""
    monkeypatch.setenv("SUPABASE_URL", URL)
    monkeypatch.setenv("SUPABASE_ANON_KEY", "anon-test-key")
    monkeypatch.setattr(supabase_auth, "_settings_cache", {"at": 0.0, "url": None, "value": None})
    state = {"user": None, "exchanges": []}

    def fake_get(url, headers=None, timeout=None):
        assert url == f"{URL}/auth/v1/settings" and headers["apikey"] == "anon-test-key"
        return httpx.Response(200, json={"external": {"github": True, "google": True, "apple": False}},
                              request=httpx.Request("GET", url))

    def fake_post(url, params=None, headers=None, json=None, timeout=None):
        req = httpx.Request("POST", url)
        if url.endswith("/logout"):
            return httpx.Response(204, request=req)
        state["exchanges"].append(json)
        if json["code_verifier"] != VERIFIER or json["auth_code"] != "good-code":
            return httpx.Response(400, json={"error": "invalid_grant"}, request=req)
        return httpx.Response(200, json={"access_token": "sb-at", "user": state["user"]}, request=req)

    monkeypatch.setattr(supabase_auth.httpx, "get", fake_get)
    monkeypatch.setattr(supabase_auth.httpx, "post", fake_post)
    return state


def _callback(client, provider, code="good-code", headers=None, connect=False):
    return client.post("/api/v1/auth/supabase/callback", headers=headers or {}, json={
        "provider": provider, "code": code, "code_verifier": VERIFIER, "redirect_uri": REDIRECT, "connect": connect})


def test_providers_reflect_the_supabase_project(client, supabase):
    assert client.get("/api/v1/auth/providers").json()["supabase"] == {"github": True, "google": True}


def test_providers_are_off_without_supabase_settings(client, monkeypatch):
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    assert client.get("/api/v1/auth/providers").json()["supabase"] == {"github": False, "google": False}


def test_start_builds_a_pkce_authorize_url_and_rejects_foreign_return_addresses(client, supabase):
    res = client.post("/api/v1/auth/supabase/start",
                      json={"provider": "google", "redirect_uri": REDIRECT, "code_challenge": CHALLENGE})
    assert res.status_code == 200, res.text
    url = httpx.URL(res.json()["url"])
    assert str(url).startswith(f"{URL}/auth/v1/authorize")
    assert url.params["provider"] == "google" and url.params["code_challenge"] == CHALLENGE
    assert url.params["code_challenge_method"] == "s256" and url.params["redirect_to"] == REDIRECT
    res = client.post("/api/v1/auth/supabase/start", json={
        "provider": "google", "redirect_uri": "https://evil.example/auth/supabase/callback", "code_challenge": CHALLENGE})
    assert res.status_code == 400


def test_google_sign_up_then_sign_in(client, supabase):
    supabase["user"] = {"identities": [_identity("google", "g-123", "Ada@Example.com")]}
    res = _callback(client, "google")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["created"] is True and body["user"]["email"] == "ada@example.com" and body["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    again = _callback(client, "google").json()
    assert again["created"] is False and again["user"]["id"] == body["user"]["id"]


def test_a_code_without_this_browsers_verifier_is_refused(client, supabase):
    supabase["user"] = {"identities": [_identity("google", "g-1", "x@example.com")]}
    assert _callback(client, "google", code="someone-elses-code").status_code == 400


def test_google_with_unverified_email_is_refused(client, supabase):
    supabase["user"] = {"identities": [_identity("google", "g-9", "nope@example.com", verified=False)]}
    assert _callback(client, "google").status_code == 409


def test_google_into_a_password_account_needs_the_password(client, supabase):
    client.post("/api/v1/auth/signup", json={"email": "pw@example.com", "password": "correct-horse"})
    supabase["user"] = {"identities": [_identity("google", "g-pw", "pw@example.com")]}
    res = _callback(client, "google")
    assert res.status_code == 409 and res.json()["detail"]["code"] == "PASSWORD_REQUIRED"
    token = res.json()["detail"]["link_token"]
    bad = client.post("/api/v1/auth/github/link", json={"link_token": token, "password": "wrong-one"})
    assert bad.status_code == 401
    ok = client.post("/api/v1/auth/github/link", json={"link_token": token, "password": "correct-horse"})
    assert ok.status_code == 200 and ok.json()["user"]["email"] == "pw@example.com"
    assert _callback(client, "google").json()["user"]["email"] == "pw@example.com"   # now signs straight in


def test_github_through_supabase_uses_the_github_account_rules(client, supabase, db_session):
    from app.models import GithubAccount
    supabase["user"] = {"identities": [_identity("github", "4242", "octo@example.com", login="OctoCat")]}
    res = _callback(client, "github")
    assert res.status_code == 200, res.text
    assert res.json()["summary"]["login"] == "octocat"
    acct = db_session.query(GithubAccount).filter(GithubAccount.github_id == "4242").one()
    assert acct.login == "octocat"


def test_google_only_accounts_can_be_invited(client, supabase, db_session):
    from app.models import User
    from app.services.collab_service import collab_service
    supabase["user"] = {"identities": [_identity("google", "g-inv", "teammate@example.com", name="Tea Mate")]}
    assert _callback(client, "google").status_code == 200
    u = db_session.query(User).filter(User.email == "teammate@example.com").one()
    assert collab_service.registered(u) is True
