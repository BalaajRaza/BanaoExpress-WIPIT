"""Hosted servers: repositories are connected by URL, kept up to date by fetching, and the server's own disk is
never browsable. (On the hosted deployment the post-commit hook can't reach the server and the poller only read a
clone's frozen HEAD, so no new commit was ever picked up; local paths let users list and `git init` server folders.)"""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from app.core import git_ops
from app.services import remote_repos


def _git(*args, cwd=None):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


def _commit(work: Path, name: str):
    (work / name).write_text(name, encoding="utf-8")
    _git("add", name, cwd=work)
    _git("-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-m", f"add {name}", cwd=work)
    _git("push", "-q", "origin", "main", cwd=work)


@pytest.fixture
def remote(tmp_path, monkeypatch):
    """A bare repository standing in for GitHub, plus a working copy that pushes to it."""
    bare, work = tmp_path / "remote.git", tmp_path / "work"
    _git("init", "-q", "--bare", "-b", "main", str(bare))
    _git("clone", "-q", str(bare), str(work))
    _git("checkout", "-q", "-b", "main", cwd=work)
    _commit(work, "one.txt")
    # Local paths are refused as clone URLs in real use; allow this test's bare repo.
    monkeypatch.setattr(git_ops, "_REMOTE_URL", re.compile(r".+"))
    monkeypatch.setattr(remote_repos, "REPOS_DIR", tmp_path / "clones")
    return bare, work


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("WIPIT_HOSTED", "1")


def test_hosted_server_refuses_local_folders_and_browsing(client, hosted, tmp_path):
    assert client.get("/api/v1/repositories/fs").status_code == 404
    assert client.post("/api/v1/repositories/browse-native").status_code == 404
    res = client.post("/api/v1/repositories/validate", json={"path_or_url": str(tmp_path)})
    assert res.json()["valid"] is False and res.json()["state"] == "LOCAL_PATHS_DISABLED"
    res = client.post("/api/v1/repositories", json={"name": "x", "local_path": str(tmp_path), "default_branch": "main"})
    assert res.status_code == 422 and res.json()["detail"]["state"] == "LOCAL_PATHS_DISABLED"


def test_validate_checks_the_remote_and_lists_its_branches(client, remote):
    bare, _ = remote
    res = client.post("/api/v1/repositories/validate", json={"path_or_url": f"https://github.com/x/y"})
    assert res.json()["valid"] is False   # unreachable host: refused now, not at launch
    info = remote_repos.probe(str(bare))
    assert info["default_branch"] == "main" and info["branches"] == ["main"]


def test_same_name_different_repos_get_different_clones():
    a = remote_repos.clone_dir_for("https://github.com/alice/api.git")
    b = remote_repos.clone_dir_for("https://github.com/bob/api.git")
    assert a != b and a.name.startswith("api-")
    assert remote_repos.clone_dir_for("https://TOKEN@github.com/alice/api") == a


def test_poller_fetches_new_commits_and_reclones_a_wiped_clone(db_session, remote, monkeypatch):
    from app.models import Job, Repository
    from app.services.git_observer import GitObserverDaemon
    bare, work = remote
    path = remote_repos.clone_or_reuse(str(bare))
    repo = Repository(name="remote", local_path=path, default_branch="main", remote_url=str(bare))
    db_session.add(repo)
    db_session.commit()

    observer = GitObserverDaemon()
    observer._check_repo(db_session, repo)          # baseline
    baseline = repo.last_processed_sha
    _commit(work, "two.txt")
    _commit(work, "three.txt")
    observer._check_repo(db_session, repo)
    queued = [j.payload_data["commit_sha"] for j in db_session.query(Job).filter(Job.job_type == "PROCESS_COMMIT").all()]
    assert len(queued) == 3 and queued[0] == baseline   # baseline + the two pushed after it

    remote_repos.rmtree(path)                       # a redeploy wipes the disk
    _commit(work, "four.txt")
    observer._check_repo(db_session, repo)
    assert (Path(path) / ".git").exists()
    assert db_session.query(Job).filter(Job.job_type == "PROCESS_COMMIT").count() == 4


def test_private_repo_error_is_actionable_and_never_prompts():
    msg = git_ops.explain_remote_error("fatal: could not read Username for 'https://github.com': terminal prompts disabled", "")
    assert "private" in msg
    assert "***@" in git_ops.redact_url_credentials("https://ghp_secret@github.com/a/b")
