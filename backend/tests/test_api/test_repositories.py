import subprocess
import shutil
import pytest
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException

from app.database import Base
from app.schemas.repository import RepositoryCreate, RepositoryValidateRequest
from app.schemas.user import UserCreate
from app.api.repositories import (
    register_repository,
    list_repositories,
    get_repository,
    initialize_git_hook,
    validate_repository_path,
    browse_filesystem,
    browse_native_folder
)
from unittest.mock import patch
from app.api.users import create_users_batch, delete_user, get_user


@pytest.fixture
def memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)
    session = TestingSession()
    yield session
    session.close()


@pytest.fixture
def temp_repo():
    repo_dir = Path("./data/tmp_test_repo").resolve()
    if repo_dir.exists():
        shutil.rmtree(repo_dir, ignore_errors=True)
    repo_dir.mkdir(parents=True, exist_ok=True)

    subprocess.run(["git", "init", "-b", "main", str(repo_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Tester"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "tester@test.com"], check=True)
    (repo_dir / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-m", "init"], check=True)

    yield repo_dir

    if repo_dir.exists():
        shutil.rmtree(repo_dir, ignore_errors=True)


def test_register_and_list_repository(memory_db, temp_repo: Path):
    # 1. Register
    payload = RepositoryCreate(
        name="My Repo",
        local_path=str(temp_repo),
        default_branch="main"
    )
    repo = register_repository(payload, memory_db)
    assert repo.name == "My Repo"
    assert repo.id is not None
    repo_id = repo.id

    # 2. List
    repos = list_repositories(memory_db)
    assert any(r.id == repo_id for r in repos)

    # 3. Get single
    fetched = get_repository(repo_id, memory_db)
    assert fetched.id == repo_id


def test_init_git_hook(memory_db, temp_repo: Path):
    # Register repo
    payload = RepositoryCreate(name="Hook Repo", local_path=str(temp_repo))
    repo = register_repository(payload, memory_db)

    # Install hook
    res_hook = initialize_git_hook(repo.id, memory_db)
    assert res_hook["status"] == "SUCCESS"

    hook_file = temp_repo / ".git" / "hooks" / "post-commit"
    assert hook_file.exists()
    assert "curl" in hook_file.read_text(encoding="utf-8")


def test_create_users_batch(memory_db):
    payload = [
        UserCreate(name="Alex Rivera", email="alex.test@company.com", role="FRONTEND", git_usernames=["alexr"]),
        UserCreate(name="Maya Patel", email="maya.test@company.com", role="DEVOPS", git_usernames=["mayap"])
    ]
    data = create_users_batch(payload, memory_db)
    assert len(data) == 2
    assert data[0].name == "Alex Rivera"
    assert data[1].role == "DEVOPS"

    # Test deleting a user
    user_id = data[0].id
    delete_user(user_id, memory_db)

    # Verify user is gone
    with pytest.raises(HTTPException) as exc:
        get_user(user_id, memory_db)
    assert exc.value.status_code == 404


def test_validate_repository_path(temp_repo: Path):
    # 1. Valid local path
    req = RepositoryValidateRequest(path_or_url=str(temp_repo))
    data = validate_repository_path(req)
    assert data.valid is True
    assert data.is_remote is False
    assert data.name == temp_repo.name
    assert data.default_branch == "main"
    assert data.commit_count >= 1
    assert any(a.email == "tester@test.com" for a in data.authors)

    # 2. Remote URL recognition
    remote_req = RepositoryValidateRequest(path_or_url="https://github.com/test-org/chronos.git")
    # The remote is asked for its branches (git ls-remote) before the URL is accepted; stand in for GitHub here.
    with patch("app.services.remote_repos.probe", return_value={"name": "chronos", "default_branch": "main",
                                                               "branches": ["main"]}):
        remote_data = validate_repository_path(remote_req)
    assert remote_data.valid is True
    assert remote_data.is_remote is True
    assert remote_data.name == "chronos"

    # 3. Nonexistent local path
    bad_req = RepositoryValidateRequest(path_or_url="/nonexistent/path/12345")
    bad_data = validate_repository_path(bad_req)
    assert bad_data.valid is False


def test_browse_filesystem(temp_repo: Path):
    res = browse_filesystem(str(temp_repo))
    assert res.current_path == str(temp_repo)
    assert len(res.quick_access) > 0
    assert isinstance(res.directories, list)
    assert isinstance(res.drives, list)


def test_browse_native_folder():
    with patch("app.api.repositories.pick_folder_dialog", return_value="C:\\Mock\\Path"):
        res = browse_native_folder()
        assert res.selected_path == "C:\\Mock\\Path"


def test_clone_remote_repo(temp_repo: Path, tmp_path: Path, monkeypatch):
    from app.core import git_ops
    from app.core.git_ops import clone_remote_repo
    target = tmp_path / "cloned_repo"
    # Local paths are refused in real use (see test_clone_url_validation_blocks_dangerous_urls); allow one here.
    monkeypatch.setattr(git_ops, "_REMOTE_URL", __import__("re").compile(r".+"))
    cloned_path = clone_remote_repo(str(temp_repo), str(target))
    assert Path(cloned_path).exists()
    assert (Path(cloned_path) / ".git").exists()
    assert (Path(cloned_path) / "README.md").exists()


def test_clone_remote_repo_failure(tmp_path: Path):
    from app.core.git_ops import clone_remote_repo, GitOpsError
    target = tmp_path / "fail_repo"
    with pytest.raises(GitOpsError):
        clone_remote_repo("https://invalid-host-name-xyz123.com/nonexistent/repo.git", str(target), timeout=5)


