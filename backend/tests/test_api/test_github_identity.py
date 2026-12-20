"""GitHub connect, commit attribution, contributor import, unmapped authors, and the body-parsing rules."""
import json
import subprocess
from pathlib import Path

import httpx
import pytest

from app.core import github as gh
from app.models import Commit, GitIdentity, Project, ProjectRepository, Repository, User
from app.services.identity_resolver import IdentityResolver

REDIRECT = "http://localhost:3000/auth/github/callback"


def _signup(client, name, email=None):
    email = email or f"{name.lower()}@acme.com"
    res = client.post("/api/v1/auth/signup", json={"email": email, "password": "pass1234", "name": name})
    assert res.status_code == 201, res.text
    body = res.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["user"]["id"]


@pytest.fixture
def github(monkeypatch):
    """A fake GitHub: `accounts` maps one-time codes to profiles."""
    monkeypatch.setenv(gh.CLIENT_ID_ENV, "cid")
    monkeypatch.setenv(gh.CLIENT_SECRET_ENV, "secret")
    accounts = {}

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url == gh.TOKEN_URL:
            code = dict(x.split("=") for x in request.content.decode().split("&"))["code"]
            return httpx.Response(200, json={"access_token": f"tok-{code}"} if code in accounts else {"error": "bad_code"})
        token = request.headers["authorization"].split()[1].removeprefix("tok-")
        profile = accounts[token]
        if url.endswith("/user/emails"):
            return httpx.Response(200, json=profile["emails"])
        return httpx.Response(200, json=profile["user"])

    monkeypatch.setattr(gh, "http_client_factory", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    return accounts


def _profile(gid, login, name, emails):
    return {"user": {"id": gid, "login": login, "name": name, "avatar_url": f"https://a/{login}.png"},
            "emails": [{"email": e, "verified": v, "primary": i == 0} for i, (e, v) in enumerate(emails)]}


def _connect(client, auth, code):
    start = client.post("/api/v1/auth/github/start", json={"redirect_uri": REDIRECT, "connect": True}, headers=auth)
    assert start.status_code == 200, start.text
    assert "client_id=cid" in start.json()["url"] and "read%3Auser+user%3Aemail" in start.json()["url"]
    return client.post("/api/v1/auth/github/callback",
                       json={"code": code, "state": start.json()["state"], "redirect_uri": REDIRECT}, headers=auth)


# ----------------------------------------------------------------------------- connect

def test_connecting_github_trusts_its_verified_emails_and_credits_old_commits(client, db_session, github):
    auth, uid = _signup(client, "Hassan", "hassan@acme.com")
    repo = Repository(name="r", local_path="/tmp/none")
    db_session.add(repo)
    db_session.flush()
    for sha, email in [("a" * 40, "i230126@isb.nu.edu.pk"), ("b" * 40, "12345+hassan-i@users.noreply.github.com"),
                       ("c" * 40, "stranger@x.com")]:
        db_session.add(Commit(sha=sha, repo_id=repo.id, author_name="Hassan-i230126", author_email=email, message="m",
                              branch="main", committed_at=__import__("datetime").datetime(2026, 1, 1)))
    db_session.commit()

    github["code1"] = _profile("777", "Hassan-I", "Hassan Ali", [("hassan@acme.com", True), ("i230126@isb.nu.edu.pk", True),
                                                                   ("unverified@x.com", False)])
    res = _connect(client, auth, "code1")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["user"]["github_login"] == "hassan-i" and body["summary"]["commits_credited"] == 2
    assert sorted(body["summary"]["emails_added"]) == ["hassan@acme.com", "i230126@isb.nu.edu.pk"]

    db_session.expire_all()
    credited = {c.sha[0]: c.author_user_id for c in db_session.query(Commit).all()}
    assert credited == {"a": uid, "b": uid, "c": None}                # verified email and noreply count; a stranger doesn't
    sources = {i.identity_value: i.source for i in db_session.query(GitIdentity).filter(GitIdentity.user_id == uid)}
    assert sources["i230126@isb.nu.edu.pk"] == "GITHUB_VERIFIED" and "unverified@x.com" not in sources

    # The same GitHub account can't be connected to a second person
    other, _ = _signup(client, "Imposter")
    github["code2"] = github["code1"]
    res = _connect(client, other, "code2")
    assert res.status_code == 409 and "already connected" in res.json()["detail"]


def test_sign_in_with_github_creates_or_finds_the_account(client, github):
    github["c1"] = _profile("1", "newbie", "New Bie", [("newbie@x.com", True)])
    start = client.post("/api/v1/auth/github/start", json={"redirect_uri": REDIRECT}).json()
    res = client.post("/api/v1/auth/github/callback", json={"code": "c1", "state": start["state"], "redirect_uri": REDIRECT})
    assert res.status_code == 200 and res.json()["created"] is True
    token = {"Authorization": f"Bearer {res.json()['access_token']}"}
    assert client.get("/api/v1/auth/me", headers=token).json()["github_login"] == "newbie"
    # Second time: signs into the same account
    start = client.post("/api/v1/auth/github/start", json={"redirect_uri": REDIRECT}).json()
    again = client.post("/api/v1/auth/github/callback", json={"code": "c1", "state": start["state"], "redirect_uri": REDIRECT})
    assert again.json()["created"] is False and again.json()["user"]["id"] == res.json()["user"]["id"]
    # An existing password account with the same email is never linked automatically (pre-account hijacking):
    # its owner must sign in with the password and connect GitHub themselves
    old_auth, _ = _signup(client, "Old", "old@x.com")
    github["c2"] = _profile("2", "oldie", "Old", [("old@x.com", True)])
    start = client.post("/api/v1/auth/github/start", json={"redirect_uri": REDIRECT}).json()
    refused = client.post("/api/v1/auth/github/callback", json={"code": "c2", "state": start["state"], "redirect_uri": REDIRECT})
    detail = refused.json()["detail"]
    assert refused.status_code == 409 and detail["code"] == "PASSWORD_REQUIRED" and detail["email"] == "old@x.com"
    # Proving the account with its password links it (a wrong password does not)
    wrong = client.post("/api/v1/auth/github/link", json={"link_token": detail["link_token"], "password": "nope"})
    assert wrong.status_code == 401
    linked = client.post("/api/v1/auth/github/link", json={"link_token": detail["link_token"], "password": "pass1234"})
    assert linked.status_code == 200 and linked.json()["user"]["github_login"] == "oldie"
    assert client.post("/api/v1/auth/github/link", json={"link_token": "forged", "password": "pass1234"}).status_code == 400
    assert old_auth


def test_github_flow_refuses_bad_state_foreign_redirect_and_missing_keys(client, github, monkeypatch):
    assert client.post("/api/v1/auth/github/start", json={"redirect_uri": "https://evil.example/auth/github/callback"}).status_code == 400
    res = client.post("/api/v1/auth/github/callback", json={"code": "x", "state": "not-a-state", "redirect_uri": REDIRECT})
    assert res.status_code == 400 and "expired" in res.json()["detail"]
    # No keys anywhere (neither the environment nor the machine's .env file)
    monkeypatch.delenv(gh.CLIENT_ID_ENV)
    monkeypatch.setattr(gh, "get_secret", lambda *a, **k: None)
    res = client.post("/api/v1/auth/github/start", json={"redirect_uri": REDIRECT})
    assert res.status_code == 503 and "WIPIT_GITHUB_CLIENT_ID" in res.json()["detail"]
    assert client.get("/api/v1/auth/providers").json() == {"github": False, "mock": True, "turnstile_site_key": None,
                                                          "email_verification": False, "hosted": False,
                                                              "supabase": {"github": False, "google": False}}   # mock only under tests


def test_mock_social_login_is_off_unless_enabled(client, monkeypatch):
    monkeypatch.delenv("WIPIT_TESTING")
    assert client.post("/api/v1/auth/social-mock", json={"provider": "google", "mock_email": "victim@acme.com"}).status_code == 404


# ----------------------------------------------------------------------------- resolver

def test_resolver_prefers_trusted_identities_and_never_guesses_across_projects(db_session):
    a = User(name="Alice Archer", email="alice@acme.com", role="BACKEND", hashed_password="x")
    b = User(name="Alice Archer", email="alice2@other.com", role="BACKEND", hashed_password="x")
    c = User(name="Carl", email="carl@acme.com", role="BACKEND", hashed_password="x")
    db_session.add_all([a, b, c])
    db_session.flush()
    project = Project(name="P")
    repo = Repository(name="r", local_path="/tmp/r2")
    db_session.add_all([project, repo])
    db_session.flush()
    db_session.add(ProjectRepository(project_id=project.id, repo_id=repo.id, is_primary=True))
    from app.models import ProjectMember
    db_session.add(ProjectMember(project_id=project.id, user_id=b.id, project_role="BACKEND"))
    IdentityResolver.add_identity(db_session, c.id, "EMAIL", "carl.work@acme.com", "USER_CLAIMED")
    db_session.commit()

    # Two users share a name: the one on this project wins by name, and only because exactly one is on it
    assert IdentityResolver.resolve_user(db_session, author_name="alice archer", repo_id=repo.id).id == b.id
    # Without a project scope a name is never enough
    assert IdentityResolver.resolve_user(db_session, author_name="alice archer") is None
    # A claimed email counts only inside a project the claimant is on (Carl is not on this project)
    assert IdentityResolver.resolve_user(db_session, author_email="carl.work@acme.com", repo_id=repo.id) is None
    assert IdentityResolver.resolve_user(db_session, author_email="carl.work@acme.com").id == c.id
    # Signing up with someone else's address proves nothing: it can't take credit inside a project you're not on
    spoof = User(name="Spoof", email="victim@acme.com", role="BACKEND", hashed_password="x")
    db_session.add(spoof)
    db_session.commit()
    assert IdentityResolver.resolve_user(db_session, author_email="victim@acme.com", repo_id=repo.id) is None
    # Suggestions are offered, never applied
    assert IdentityResolver.suggest(db_session, "Alice", "alice.a@gmail.com", project.id)[0]["user_id"] == b.id


# ----------------------------------------------------------------------------- contributors

def _git(repo: Path, *args, env=None):
    import os
    full = {**os.environ, "GIT_CONFIG_GLOBAL": "NUL" if os.name == "nt" else "/dev/null", **(env or {})}
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, env=full)


def _commit(repo: Path, name, email, fname):
    (repo / fname).write_text(fname)
    _git(repo, "add", fname)
    _git(repo, "-c", f"user.name={name}", "-c", f"user.email={email}", "commit", "-q", "-m", f"add {fname}")


@pytest.fixture
def repo_with_authors(tmp_path):
    repo = tmp_path / "proj"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, "Hassan-i230126", "i230126@isb.nu.edu.pk", "a.txt")
    _commit(repo, "Hassan Ali", "i230126@isb.nu.edu.pk", "b.txt")            # same email, other name
    _commit(repo, "m-wajdan", "99+m-wajdan@users.noreply.github.com", "c.txt")
    _commit(repo, "dependabot[bot]", "bot@github.com", "d.txt")
    _commit(repo, "Unknown Dev", "unknown@elsewhere.org", "e.txt")
    return repo


def _project_with_repo(client, owner, db_session, repo_path):
    pid = client.post("/api/v1/projects", json={"name": "P"}, headers=owner).json()["id"]
    repo = Repository(name="proj", local_path=str(repo_path))
    db_session.add(repo)
    db_session.flush()
    db_session.add(ProjectRepository(project_id=pid, repo_id=repo.id, is_primary=True))
    db_session.commit()
    return pid, repo.id


def test_contributors_are_matched_across_name_differences(client, db_session, github, repo_with_authors):
    owner, _ = _signup(client, "Olga")
    hassan_auth, hassan_id = _signup(client, "Hassan", "hassan@acme.com")      # called "Hassan" in WIPit
    wajdan_auth, wajdan_id = _signup(client, "Muhammad Wajdan", "wajdan@acme.com")
    github["h"] = _profile("1", "hassan-i230126", "Hassan", [("i230126@isb.nu.edu.pk", True)])
    github["w"] = _profile("99", "m-wajdan", "Wajdan", [("wajdan@acme.com", True)])
    assert _connect(client, hassan_auth, "h").status_code == 200
    assert _connect(client, wajdan_auth, "w").status_code == 200
    pid, _ = _project_with_repo(client, owner, db_session, repo_with_authors)

    data = client.get(f"/api/v1/projects/{pid}/contributors", headers=owner).json()
    rows = {r["name"]: r for r in data["contributors"]}
    hassan = next(r for r in data["contributors"] if r["user"] and r["user"]["id"] == hassan_id)
    assert hassan["commits"] == 2 and hassan["how"] == "github" and hassan["github_login"] == "hassan-i230126"
    assert hassan["already_member"] is False
    wajdan = next(r for r in data["contributors"] if r["user"] and r["user"]["id"] == wajdan_id)
    assert wajdan["how"] == "github" and wajdan["emails"] == ["99+m-wajdan@users.noreply.github.com"]
    bot = rows["dependabot[bot]"]
    assert bot["is_bot"] and bot["user"] is None
    unknown = rows["Unknown Dev"]
    assert unknown["user"] is None and "sign up and connect GitHub" in unknown["note"]

    # One click invites the matched people (and reports the ones it can't)
    teams = client.get(f"/api/v1/projects/{pid}/teams", headers=owner).json()["teams"]
    team = client.post(f"/api/v1/projects/{pid}/teams", json={"role": "BACKEND"}, headers=owner).json()["teams"]
    backend = next(t for t in team if t["role"] == "BACKEND")
    res = client.post(f"/api/v1/projects/{pid}/invitations/bulk", headers=owner, json={"items": [
        {"user_id": hassan_id, "team_id": backend["id"]}, {"user_id": "nobody", "team_id": backend["id"]}]})
    assert res.json()["sent"] == 1 and res.json()["results"][1]["ok"] is False and teams
    again = client.get(f"/api/v1/projects/{pid}/contributors", headers=owner).json()["contributors"]
    assert next(r for r in again if r["user"] and r["user"]["id"] == hassan_id)["invite_pending"] is True

    # Members can't see the list
    inv = next(n for n in client.get("/api/v1/notifications", headers=hassan_auth).json()["items"] if n["kind"] == "INVITE")
    client.post(f"/api/v1/invitations/{inv['data']['invitation_id']}/accept", headers=hassan_auth)
    assert client.get(f"/api/v1/projects/{pid}/contributors", headers=hassan_auth).status_code == 403


def test_unmapped_authors_can_be_mapped_ignored_and_credited(client, db_session, repo_with_authors):
    owner, owner_id = _signup(client, "Olga")
    pid, repo_id = _project_with_repo(client, owner, db_session, repo_with_authors)
    for sha, name, email in [("1" * 40, "Olga O", "olga.private@gmail.com"), ("2" * 40, "Olga O", "olga.private@gmail.com"),
                             ("3" * 40, "dependabot[bot]", "bot@github.com")]:
        db_session.add(Commit(sha=sha, repo_id=repo_id, author_name=name, author_email=email, message="m", branch="main",
                              committed_at=__import__("datetime").datetime(2026, 1, 1)))
    db_session.commit()

    unmapped = client.get(f"/api/v1/projects/{pid}/unmapped-authors", headers=owner).json()
    by_email = {u["email"]: u for u in unmapped}
    assert by_email["olga.private@gmail.com"]["commits"] == 2
    assert by_email["olga.private@gmail.com"]["suggestions"][0]["user_id"] == owner_id     # "Olga" ~ "Olga O"
    assert by_email["bot@github.com"]["is_bot"]

    res = client.post(f"/api/v1/projects/{pid}/unmapped-authors/map", headers=owner,
                      json={"email": "Olga.Private@gmail.com", "user_id": owner_id})
    assert res.status_code == 200 and res.json()["commits_credited"] >= 2
    db_session.expire_all()
    assert {c.author_user_id for c in db_session.query(Commit).filter(Commit.sha.in_(["1" * 40, "2" * 40]))} == {owner_id}
    assert client.post(f"/api/v1/projects/{pid}/unmapped-authors/ignore", json={"email": "bot@github.com"}, headers=owner).status_code == 200
    left = [u["email"] for u in client.get(f"/api/v1/projects/{pid}/unmapped-authors", headers=owner).json()]
    assert "bot@github.com" not in left and "olga.private@gmail.com" not in left

    # Mapping to someone off the project, or claiming a GitHub private address by hand, is refused
    other, other_id = _signup(client, "Other")
    assert client.post(f"/api/v1/projects/{pid}/unmapped-authors/map", headers=owner,
                       json={"email": "x@y.com", "user_id": other_id}).status_code == 422
    claim = client.post(f"/api/v1/users/{owner_id}/identities", headers=owner,
                        json={"identity_type": "EMAIL", "identity_value": "1+someone@users.noreply.github.com"})
    assert claim.status_code == 422


# ----------------------------------------------------------------------------- git helpers

def test_clone_url_validation_blocks_dangerous_urls():
    from app.core.git_ops import GitOpsError, clone_remote_repo
    for bad in ["file:///etc", "ext::sh -c touch /tmp/x", "--upload-pack=evil", "/local/path", ""]:
        with pytest.raises(GitOpsError):
            clone_remote_repo(bad, "dest")


def test_mailmap_is_honoured_when_listing_contributors(tmp_path):
    from app.core.git_ops import list_contributors
    repo = tmp_path / "mm"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    _commit(repo, "hassan-wrong", "old@x.com", "a.txt")
    (repo / ".mailmap").write_text("Hassan Ali <hassan@acme.com> <old@x.com>\n")
    _commit(repo, "Hassan Ali", "hassan@acme.com", "b.txt")
    people = list_contributors(str(repo))
    assert [(p["email"], p["commits"], p["name"]) for p in people] == [("hassan@acme.com", 2, "Hassan Ali")]


# ----------------------------------------------------------------------------- body parsing (security)

def test_bodies_are_classified_by_real_media_type(client):
    a, _ = _signup(client, "Amy")
    b, _ = _signup(client, "Bo")
    pb = client.post("/api/v1/projects", json={"name": "B"}, headers=b).json()["id"]
    payload = json.dumps({"title": "x", "project_id": pb})
    # A content type that only *contains* "form" is not a form: the JSON inside is still checked
    for ctype in ["application/x-not-a-form", "text/formatted", "application/json; note=form"]:
        res = client.post("/api/v1/tasks", content=payload, headers={**a, "Content-Type": ctype})
        assert res.status_code in (403, 404), (ctype, res.status_code)
    # A body that is neither JSON nor a real form is refused outright
    res = client.post("/api/v1/tasks", content=b"\x00\x01 not json", headers={**a, "Content-Type": "text/plain"})
    assert res.status_code == 400
    # DELETE bodies are inspected too
    res = client.request("DELETE", "/api/v1/tasks/nonexistent", content=payload, headers={**a, "Content-Type": "text/formatted"})
    assert res.status_code in (403, 404)


def test_noreply_backfill_is_exact_and_typed_emails_stay_in_scope(client, db_session, github):
    import datetime as dt
    from app.models import ProjectMember
    auth, uid = _signup(client, "Bob", "bob@acme.com")
    repo_in, repo_out = Repository(name="in", local_path="/tmp/in"), Repository(name="out", local_path="/tmp/out")
    db_session.add_all([repo_in, repo_out])
    db_session.flush()
    rows = [("1", repo_out.id, "1+bob@users.noreply.github.com"), ("2", repo_out.id, "bob@users.noreply.github.com"),
            ("3", repo_out.id, "9+bigbob@users.noreply.github.com"), ("4", repo_out.id, "xbob@users.noreply.github.com"),
            ("5", repo_in.id, "typed@acme.com"), ("6", repo_out.id, "typed@acme.com")]
    for sha, rid, email in rows:
        db_session.add(Commit(sha=sha * 40, repo_id=rid, author_name="n", author_email=email, message="m", branch="main",
                              committed_at=dt.datetime(2026, 1, 1)))
    db_session.commit()
    owner, _ = _signup(client, "Boss")
    pid = client.post("/api/v1/projects", json={"name": "P"}, headers=owner).json()["id"]
    db_session.add(ProjectRepository(project_id=pid, repo_id=repo_in.id, is_primary=True))
    db_session.add(ProjectMember(project_id=pid, user_id=uid, project_role="BACKEND"))
    db_session.commit()
    assert client.post(f"/api/v1/users/{uid}/identities", headers=auth,
                       json={"identity_type": "EMAIL", "identity_value": "typed@acme.com"}).status_code == 201
    github["b"] = _profile("5", "bob", "Bob", [("bob@acme.com", True)])
    assert _connect(client, auth, "b").status_code == 200
    db_session.expire_all()
    credited = {c.sha[0]: c.author_user_id for c in db_session.query(Commit).all()}
    # exact noreply logins are credited; look-alikes are not; a typed email only counts in the user's own project's repo
    assert credited == {"1": uid, "2": uid, "3": None, "4": None, "5": uid, "6": None}


def test_mapping_is_limited_to_real_authors_of_the_project(client, db_session, repo_with_authors):
    owner, owner_id = _signup(client, "Olga")
    pid, _ = _project_with_repo(client, owner, db_session, repo_with_authors)
    res = client.post(f"/api/v1/projects/{pid}/unmapped-authors/map", headers=owner,
                      json={"email": "someone.else@elsewhere.com", "user_id": owner_id})
    assert res.status_code == 422 and "hasn't committed" in res.json()["detail"]


def test_username_alias_cannot_steal_noreply_credit_and_pms_cannot_map_arbitrary_emails(client, db_session):
    victim_auth, victim_id = _signup(client, "Victim")
    thief_auth, thief_id = _signup(client, "Thief")
    # The thief claims "victim-gh" as a username alias; it must not make noreply commits resolve to them
    assert client.post(f"/api/v1/users/{thief_id}/identities", headers=thief_auth,
                       json={"identity_type": "USERNAME", "identity_value": "victim-gh"}).status_code == 201
    assert IdentityResolver.resolve_user(db_session, author_email="5+victim-gh@users.noreply.github.com") is None
    # A PM can't attach an arbitrary email to a teammate through the generic identities endpoint
    pid = client.post("/api/v1/projects", json={"name": "P"}, headers=victim_auth).json()["id"]
    teams = client.post(f"/api/v1/projects/{pid}/teams", json={"role": "BACKEND"}, headers=victim_auth).json()["teams"]
    backend = next(t for t in teams if t["role"] == "BACKEND")
    inv = client.post(f"/api/v1/projects/{pid}/invitations", json={"user_id": thief_id, "team_id": backend["id"]}, headers=victim_auth).json()["id"]
    client.post(f"/api/v1/invitations/{inv}/accept", headers=thief_auth)
    res = client.post(f"/api/v1/users/{thief_id}/identities", headers=victim_auth,
                      json={"identity_type": "EMAIL", "identity_value": "anyone@elsewhere.com"})
    assert res.status_code == 403 and "Reviews page" in res.json()["detail"]
