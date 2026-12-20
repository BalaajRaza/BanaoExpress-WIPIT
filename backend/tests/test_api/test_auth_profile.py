"""Account menu: edit your own profile, change password, and sessions that end when the server restarts."""
import importlib


def _signup(client, email="sam@acme.com", password="pass1234", name="Sam"):
    res = client.post("/api/v1/auth/signup", json={"email": email, "password": password, "name": name})
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_update_own_profile(client):
    auth = _signup(client)
    res = client.patch("/api/v1/auth/me", json={"name": "  Samira Khan ", "company_name": "Acme", "role": "PM"}, headers=auth)
    assert res.status_code == 200
    body = res.json()
    assert (body["name"], body["company_name"], body["role"]) == ("Samira Khan", "Acme", "PM")
    assert client.get("/api/v1/auth/me", headers=auth).json()["name"] == "Samira Khan"

    assert client.patch("/api/v1/auth/me", json={"name": "   "}, headers=auth).status_code == 400
    assert client.patch("/api/v1/auth/me", json={"role": "CEO"}, headers=auth).status_code == 422
    assert client.patch("/api/v1/auth/me", json={"company_name": ""}, headers=auth).json()["company_name"] is None


def test_profile_requires_sign_in(client):
    assert client.patch("/api/v1/auth/me", json={"name": "X"}).status_code == 401


def test_change_password(client):
    auth = _signup(client, email="pw@acme.com")
    wrong = client.post("/api/v1/auth/me/password", json={"current_password": "nope", "new_password": "newpass1"}, headers=auth)
    assert wrong.status_code == 400 and "incorrect" in wrong.json()["detail"]
    ok = client.post("/api/v1/auth/me/password", json={"current_password": "pass1234", "new_password": "newpass1"}, headers=auth)
    assert ok.status_code == 204
    assert client.post("/api/v1/auth/login", json={"email": "pw@acme.com", "password": "pass1234"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "pw@acme.com", "password": "newpass1"}).status_code == 200


def test_social_account_can_set_a_first_password(client):
    token = client.post("/api/v1/auth/social-mock", json={"provider": "github", "mock_email": "gh@acme.com"}).json()["access_token"]
    res = client.post("/api/v1/auth/me/password", json={"new_password": "first-pass"}, headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 204


def test_sessions_end_when_the_server_restarts(client, monkeypatch):
    auth = _signup(client, email="restart@acme.com")
    assert client.get("/api/v1/auth/me", headers=auth).status_code == 200
    import app.core.security as security
    monkeypatch.delenv("WIPIT_JWT_SECRET", raising=False)
    old_key = security.SECRET_KEY
    try:
        importlib.reload(security)              # what a new server process does
        assert security.SECRET_KEY != old_key
        import app.api.deps as deps
        monkeypatch.setattr(deps, "decode_access_token", security.decode_access_token)
        assert client.get("/api/v1/auth/me", headers=auth).status_code == 401
    finally:
        security.SECRET_KEY = old_key
