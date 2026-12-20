"""
Reported while creating a project on wipit.dev:

- A brand-new repository was refused ("This repository has no commits yet. Push a first commit, then connect
  it."). It is now accepted, and every commit pushed to it afterwards is processed.
- Private repositories only worked with a token pasted into the URL, which was then stored in plain text (in
  the repository row and the onboarding draft). The token now has its own field, is stored encrypted, reaches git
  only through its environment, and never lands in a URL, a draft or a response.
- The team step had no way to pick people you already work with. GET /people/known lists them, with their roles
  in the projects you share (and only those).
"""
import json
import re
import subprocess
from pathlib import Path

import pytest

from app.core import git_ops, repo_secrets
from app.services import remote_repos


def _git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _commit_and_push(work: Path, name: str, branch: str):
    (work / name).write_text(name, encoding="utf-8")
    _git("add", name, cwd=work)
    _git("-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q", "-m", f"add {name}", cwd=work)
    _git("push", "-q", "origin", f"HEAD:{branch}", cwd=work)


@pytest.fixture
def empty_remote(tmp_path, monkeypatch):
    """A bare repository with no commits at all (what GitHub's "Create repository" gives you)."""
    bare = tmp_path / "new.git"
    _git("init", "-q", "--bare", str(bare))
    monkeypatch.setattr(git_ops, "_REMOTE_URL", re.compile(r".+"))
    monkeypatch.setattr(remote_repos, "REPOS_DIR", tmp_path / "clones")
    return bare


# ----------------------------------------------------------------------------- empty repositories

def test_empty_repository_is_accepted_and_its_first_commits_are_processed(db_session, empty_remote, tmp_path):
    from app.models import Job, Repository
    from app.services.git_observer import GitObserverDaemon

    info = remote_repos.probe(str(empty_remote))
    assert info["empty"] is True and info["branches"] == []

    path = remote_repos.clone_or_reuse(str(empty_remote), branch="main")   # cloning an empty repo works
    repo = Repository(name="new", local_path=path, default_branch="main", remote_url=str(empty_remote))
    db_session.add(repo)
    db_session.commit()

    observer = GitObserverDaemon()
    observer._check_repo(db_session, repo)          # nothing yet: remembered as empty, no error, nothing queued
    assert repo.last_processed_sha == remote_repos.EMPTY_BASELINE
    assert db_session.query(Job).count() == 0

    # The team's first pushes go to `master`, not the `main` WIPit assumed
    work = tmp_path / "work"
    _git("clone", "-q", str(empty_remote), str(work))
    _commit_and_push(work, "one.txt", "master")
    _commit_and_push(work, "two.txt", "master")
    observer._check_repo(db_session, repo)
    queued = [j.payload_data["commit_sha"] for j in db_session.query(Job).filter(Job.job_type == "PROCESS_COMMIT")]
    assert len(queued) == 2                           # both, not just the latest as for an existing repo
    assert repo.default_branch == "master"

    _commit_and_push(work, "three.txt", "master")
    observer._check_repo(db_session, repo)
    assert db_session.query(Job).filter(Job.job_type == "PROCESS_COMMIT").count() == 3


def test_commits_pushed_to_a_repository_connected_while_empty_are_reconciled_not_skipped(db_session, empty_remote, tmp_path):
    """
    Seen on wipit.dev: a project connected to a brand-new repository saw every later commit as "Commit on untracked
    branch 'HEAD'" and matched none of them to tasks. WIPit's clone of an empty repository has no branch checked
    out, and the branch was read from that checkout instead of from the branch the commits were found on.
    """
    from app.models import Commit, Job, Project, ProjectRepository, Repository
    from app.services.git_observer import GitObserverDaemon
    from app.services.reconciliation_service import ReconciliationService

    path = remote_repos.clone_or_reuse(str(empty_remote), branch="main")
    repo = Repository(name="new", local_path=path, default_branch="main", remote_url=str(empty_remote))
    project = Project(name="Fresh")
    db_session.add_all([repo, project])
    db_session.flush()
    db_session.add(ProjectRepository(project_id=project.id, repo_id=repo.id, is_primary=True, tracked_branches=["main"]))
    db_session.commit()

    observer = GitObserverDaemon()
    observer._check_repo(db_session, repo)
    work = tmp_path / "work"
    _git("clone", "-q", str(empty_remote), str(work))
    _commit_and_push(work, "one.txt", "main")
    observer._check_repo(db_session, repo)

    job = db_session.query(Job).filter(Job.job_type == "PROCESS_COMMIT").one()
    assert job.payload_data["branch"] == "main"
    ReconciliationService().process_commit(db_session, commit_sha=job.payload_data["commit_sha"],
                                           repo_path=job.payload_data["repo_path"], branch=job.payload_data["branch"])
    commit = db_session.query(Commit).filter(Commit.sha == job.payload_data["commit_sha"]).one()
    assert commit.processing_status != "SKIPPED_BRANCH"
    assert commit.branch == "main"


def test_commits_skipped_by_the_old_branch_bug_are_queued_again_once(db_session, empty_remote, tmp_path):
    """Commits already recorded as "untracked branch 'HEAD'" before the fix get one more run, on the real branch."""
    from datetime import datetime
    from app.models import Commit, Job, Repository
    from app.services.git_observer import GitObserverDaemon

    path = remote_repos.clone_or_reuse(str(empty_remote), branch="main")
    repo = Repository(name="new", local_path=path, default_branch="main", remote_url=str(empty_remote))
    db_session.add(repo)
    db_session.commit()
    work = tmp_path / "work"
    _git("clone", "-q", str(empty_remote), str(work))
    _commit_and_push(work, "one.txt", "main")
    observer = GitObserverDaemon()
    observer._check_repo(db_session, repo)                  # first scan sets the baseline
    sha = db_session.query(Job).filter(Job.job_type == "PROCESS_COMMIT").first().payload_data["commit_sha"]
    db_session.add(Commit(sha=sha, repo_id=repo.id, author_name="T", author_email="t@example.com", message="add one.txt",
                          branch="HEAD", committed_at=datetime.now(), processing_status="SKIPPED_BRANCH"))
    db_session.commit()

    observer._check_repo(db_session, repo)
    observer._check_repo(db_session, repo)                  # and only once
    repairs = db_session.query(Job).filter(Job.dedupe_key == f"commit:{sha}:branch-repair").all()
    assert len(repairs) == 1
    assert repairs[0].payload_data["branch"] == "main"


def test_validate_reports_an_empty_repository_as_connectable(client, monkeypatch):
    monkeypatch.setattr(remote_repos, "probe", lambda url, token=None: {
        "name": "fresh", "default_branch": "main", "branches": [], "empty": True})
    res = client.post("/api/v1/repositories/validate", json={"path_or_url": "https://github.com/acme/fresh.git"})
    body = res.json()
    assert body["valid"] is True and body["state"] == "EMPTY"
    assert "first commit" in body["message"]


def test_history_import_on_an_empty_repository_does_nothing(db_session, empty_remote, monkeypatch):
    from app.models import Repository
    from app.services.job_worker import JobWorker
    from tests.test_api.conftest import TestingSessionLocal
    monkeypatch.setattr("app.services.job_worker.SessionLocal", TestingSessionLocal)
    path = remote_repos.clone_or_reuse(str(empty_remote))
    repo = Repository(name="new", local_path=path, default_branch="main", remote_url=str(empty_remote))
    db_session.add(repo)
    db_session.commit()
    result = JobWorker()._handle_import_history({"repo_id": repo.id, "count": 20})
    assert result["processed"] == 0 and result["failed"] == []


# ----------------------------------------------------------------------------- private repositories

def test_token_is_split_from_the_url_and_sent_only_as_a_scoped_header():
    assert repo_secrets.split_credentials("https://ghp_abc@github.com/a/b.git") == ("https://github.com/a/b.git", "ghp_abc")
    assert repo_secrets.split_credentials("https://me:glpat-x@gitlab.com/a/b") == ("https://gitlab.com/a/b", "glpat-x")
    assert repo_secrets.split_credentials("https://github.com/a/b") == ("https://github.com/a/b", None)

    env = repo_secrets.git_auth_env("https://github.com/a/b.git", "ghp_abc")
    assert env["GIT_CONFIG_KEY_0"] == "http.https://github.com/.extraHeader"
    assert env["GIT_CONFIG_VALUE_0"].startswith("Authorization: Basic ")
    assert repo_secrets.git_auth_env("https://github.com/a/b.git", None) == {}
    assert repo_secrets.git_auth_env("git@github.com:a/b.git", "t") == {}   # ssh uses keys, not tokens


def test_token_is_encrypted_at_rest(monkeypatch):
    monkeypatch.setenv("WIPIT_REPO_TOKEN_KEY", "k1")
    stored = repo_secrets.encrypt("ghp_secret")
    assert "ghp_secret" not in stored and repo_secrets.decrypt(stored) == "ghp_secret"
    monkeypatch.setenv("WIPIT_REPO_TOKEN_KEY", "k2")           # key rotated: unreadable, not an error
    assert repo_secrets.decrypt(stored) is None


def test_probe_hands_the_token_to_git_through_its_environment(monkeypatch):
    seen = {}

    def fake_run_git(args, repo_path=None, timeout=30, extra_env=None):
        seen["args"], seen["env"] = args, extra_env or {}
        return "ref: refs/heads/main\tHEAD\nabc\tHEAD\nabc\trefs/heads/main\n"
    monkeypatch.setattr(remote_repos, "_run_git", fake_run_git)
    info = remote_repos.probe("https://github.com/acme/secret.git", token="ghp_secret")
    assert info["branches"] == ["main"]
    assert not any("ghp_secret" in a for a in seen["args"])     # not on the command line
    assert "GIT_CONFIG_VALUE_0" in seen["env"]


def test_private_repo_answer_asks_for_a_token(client, monkeypatch):
    def refuse(url, token=None):
        raise git_ops.GitOpsError(git_ops.PRIVATE_REPO_MESSAGE)
    monkeypatch.setattr(remote_repos, "probe", refuse)
    body = client.post("/api/v1/repositories/validate",
                       json={"path_or_url": "https://ghp_x@github.com/acme/secret.git"}).json()
    assert body["valid"] is False and body["state"] == "AUTH_REQUIRED"
    assert body["clean_url"] == "https://github.com/acme/secret.git"


def test_connecting_with_a_token_stores_it_encrypted_and_never_returns_it(client, db_session, monkeypatch, tmp_path):
    from app.models import Repository
    got = {}

    def fake_clone(url, branch=None, token=None):
        got["url"], got["token"] = url, token
        (tmp_path / "secret").mkdir(exist_ok=True)
        return str(tmp_path / "secret")
    monkeypatch.setattr(remote_repos, "clone_or_reuse", fake_clone)
    res = client.post("/api/v1/repositories", json={"remote_url": "https://ghp_inurl@github.com/acme/secret.git",
                                                     "default_branch": "main"})
    assert res.status_code == 201, res.text
    assert got == {"url": "https://github.com/acme/secret.git", "token": "ghp_inurl"}
    assert "ghp_inurl" not in res.text and res.json()["has_access_token"] is True
    row = db_session.query(Repository).filter(Repository.id == res.json()["id"]).first()
    assert row.remote_url == "https://github.com/acme/secret.git"
    assert "ghp_inurl" not in (row.access_token_enc or "") and remote_repos.token_of(row) == "ghp_inurl"


def test_drafts_never_keep_a_repository_token(client):
    res = client.post("/api/v1/projects/drafts", json={"current_step": 2, "data": {"codebase": {
        "path_or_url": "https://ghp_one@github.com/a/b.git", "access_token": "ghp_two"}}})
    assert res.status_code == 201, res.text
    draft_id = res.json()["id"]
    res = client.put(f"/api/v1/projects/drafts/{draft_id}", json={"data": {"codebase": {
        "path_or_url": "https://ghp_three@github.com/a/b.git", "access_token": "ghp_four"}}})
    assert res.status_code == 200, res.text
    stored = json.dumps(client.get("/api/v1/projects/drafts").json())
    assert not any(t in stored for t in ("ghp_one", "ghp_two", "ghp_three", "ghp_four"))
    assert "https://github.com/a/b.git" in stored


# ----------------------------------------------------------------------------- people you already work with

def _signup(client, name):
    res = client.post("/api/v1/auth/signup", json={"email": f"{name.lower()}@acme.com", "password": "pass1234",
                                                   "name": name})
    assert res.status_code == 201, res.text
    return {"Authorization": f"Bearer {res.json()['access_token']}"}, res.json()["user"]["id"]


def _join(client, owner, member, member_id, project_id, role):
    teams = client.get(f"/api/v1/projects/{project_id}/teams", headers=owner).json()["teams"]
    team = next((t for t in teams if t["role"] == role), None) or next(
        t for t in client.post(f"/api/v1/projects/{project_id}/teams", json={"role": role}, headers=owner).json()["teams"]
        if t["role"] == role)
    inv = client.post(f"/api/v1/projects/{project_id}/invitations", json={"user_id": member_id, "team_id": team["id"]},
                      headers=owner).json()["id"]
    assert client.post(f"/api/v1/invitations/{inv}/accept", headers=member).status_code == 200


def test_known_people_lists_teammates_with_roles_in_shared_projects_only(client):
    hassan, _ = _signup(client, "Hassan")
    balaaj, balaaj_id = _signup(client, "Balaaj")
    zara, zara_id = _signup(client, "Zara")
    _stranger, _ = _signup(client, "Stranger")

    p1 = client.post("/api/v1/projects", json={"name": "Alpha"}, headers=hassan).json()["id"]
    p2 = client.post("/api/v1/projects", json={"name": "Beta"}, headers=hassan).json()["id"]
    hidden = client.post("/api/v1/projects", json={"name": "Zara's own"}, headers=zara).json()["id"]
    _join(client, hassan, balaaj, balaaj_id, p1, "FULLSTACK")
    _join(client, hassan, balaaj, balaaj_id, p2, "FULLSTACK")
    _join(client, hassan, zara, zara_id, p2, "QA")
    _join(client, zara, balaaj, balaaj_id, hidden, "BACKEND")    # Hassan can't see this project

    res = client.get("/api/v1/people/known", headers=hassan)
    assert res.status_code == 200, res.text
    people = {p["name"]: p for p in res.json()}
    assert set(people) == {"Balaaj", "Zara"}                  # not Hassan himself, not a stranger
    b = people["Balaaj"]
    assert b["usual_role"] == "FULLSTACK"
    assert [(r["project_name"], r["roles"]) for r in b["projects"]] == [("Alpha", ["FULLSTACK"]), ("Beta", ["FULLSTACK"])]
    assert people["Zara"]["usual_role"] == "QA"
    assert "Zara's own" not in res.text

    assert client.get("/api/v1/people/known").status_code == 401
