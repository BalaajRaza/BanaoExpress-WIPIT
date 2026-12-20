"""Finding the GitHub account behind someone's sign-in email (GitHub's search API faked)."""
import httpx
import pytest

from app.core import github as gh


def _signup(client, name, email):
    res = client.post("/api/v1/auth/signup", json={"email": email, "password": "pass1234", "name": name})
    assert res.status_code == 201, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


class FakeGithub:
    def __init__(self, commits=None, users=None, profiles=None, status=200):
        self.commits, self.users, self.profiles, self.status = commits or [], users or [], profiles or {}, status
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get(self, url, headers=None, params=None):
        self.calls.append((url, params))
        req = httpx.Request("GET", url)
        if self.status != 200:
            return httpx.Response(self.status, json={}, request=req)
        if url.endswith("/search/commits"):
            return httpx.Response(200, json={"items": self.commits}, request=req)
        if url.endswith("/search/users"):
            return httpx.Response(200, json={"items": self.users}, request=req)
        login = url.rsplit("/", 1)[-1]
        if login in self.profiles:
            return httpx.Response(200, json=self.profiles[login], request=req)
        return httpx.Response(404, json={}, request=req)


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr(gh, "_lookup_cache", {})
    holder = {}

    def use(**kw):
        holder["gh"] = FakeGithub(**kw)
        monkeypatch.setattr(gh, "http_client_factory", lambda: holder["gh"])
        return holder["gh"]
    return use


def test_finds_the_account_from_commits_made_with_the_sign_in_email(client, fake):
    headers, _ = _signup(client, "Ada", "ada@acme.com")
    fake(commits=[{"commit": {"author": {"email": "ADA@acme.com"}},
                   "author": {"login": "ada-l", "avatar_url": "https://a/x.png", "html_url": "https://github.com/ada-l",
                              "type": "User"}}])
    body = client.get("/api/v1/auth/github/lookup", headers=headers).json()
    assert body["status"] == "found" and body["account"]["login"] == "ada-l" and body["email"] == "ada@acme.com"


def test_falls_back_to_an_exact_public_profile_email(client, fake):
    headers, _ = _signup(client, "Bob", "bob@acme.com")
    fake(users=[{"login": "bobby"}, {"login": "bob"}],
         profiles={"bobby": {"login": "bobby", "email": "bobby@acme.com"},
                   "bob": {"login": "bob", "email": "Bob@Acme.com", "name": "Bob B", "type": "User"}})
    body = client.get("/api/v1/auth/github/lookup", headers=headers).json()
    assert body["status"] == "found" and body["account"]["login"] == "bob" and body["account"]["name"] == "Bob B"


def test_no_match_says_not_found(client, fake):
    headers, _ = _signup(client, "Cy", "cy@acme.com")
    fake(users=[{"login": "cyrus"}], profiles={"cyrus": {"login": "cyrus", "email": "other@acme.com"}})
    assert client.get("/api/v1/auth/github/lookup", headers=headers).json() == {
        "status": "not_found", "email": "cy@acme.com", "account": None}


def test_rate_limit_reports_unavailable_rather_than_not_found(client, fake):
    headers, _ = _signup(client, "Di", "di@acme.com")
    fake(status=403)
    body = client.get("/api/v1/auth/github/lookup", headers=headers).json()
    assert body["status"] == "unavailable" and body["detail"]


def test_lookup_needs_a_signed_in_user(client, fake, monkeypatch):
    monkeypatch.setenv("WIPIT_TEST_SECURITY", "1")
    fake()
    assert client.get("/api/v1/auth/github/lookup").status_code == 401


def test_confirming_your_sign_in_email_marks_it_as_yours(client):
    headers, uid = _signup(client, "Eve", "eve@acme.com")
    res = client.post(f"/api/v1/users/{uid}/identities", headers=headers,
                      json={"identity_type": "EMAIL", "identity_value": "eve@acme.com"})
    assert res.status_code in (200, 201), res.text
    emails = [i for i in client.get("/api/v1/auth/me", headers=headers).json()["identities"]
              if i["identity_type"] == "EMAIL" and i["identity_value"] == "eve@acme.com"]
    assert emails and emails[0]["source"] == "USER_CLAIMED"


def test_a_rejected_token_falls_back_to_searching_without_it(client, fake, monkeypatch):
    monkeypatch.setenv("WIPIT_GITHUB_TOKEN", "expired-token")
    headers, _ = _signup(client, "Fay", "fay@acme.com")
    gh_fake = fake(commits=[{"commit": {"author": {"email": "fay@acme.com"}},
                             "author": {"login": "fay", "type": "User"}}])
    real_get = gh_fake.get

    def get(url, headers=None, params=None):
        if headers and "Authorization" in headers:
            return httpx.Response(401, json={}, request=httpx.Request("GET", url))
        return real_get(url, headers=headers, params=params)
    gh_fake.get = get
    body = client.get("/api/v1/auth/github/lookup", headers=headers).json()
    assert body["status"] == "found" and body["account"]["login"] == "fay"
