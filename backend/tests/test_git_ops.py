import subprocess
import tempfile
import pytest
from pathlib import Path
from datetime import datetime
from app.core.git_ops import (
    check_git_available,
    get_repo_root,
    get_current_branch,
    get_commit_metadata,
    get_commit_diff,
    get_changed_files,
    list_recent_commits,
    list_commits_between,
    GitOpsError,
    NotAGitRepositoryError
)


@pytest.fixture
def temp_git_repo(tmp_path: Path):
    """Create a temporary initialized Git repository with sample commits."""
    # Initialize repo
    subprocess.run(["git", "init", "-b", "main", str(tmp_path)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.name", "Tester"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "config", "user.email", "tester@example.com"], check=True)

    # Initial commit (root commit)
    file1 = tmp_path / "hello.py"
    file1.write_text("print('hello world')\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "hello.py"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "Initial commit: add hello.py"], check=True)

    # Second commit
    file2 = tmp_path / "auth.py"
    file2.write_text("def authenticate(token):\n    return True\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(tmp_path), "add", "auth.py"], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "commit", "-m", "Add auth logic\n\nImplemented JWT verification."], check=True)

    return tmp_path


def test_check_git_available():
    assert check_git_available() is True


def test_get_repo_root(temp_git_repo: Path):
    root = get_repo_root(str(temp_git_repo))
    assert Path(root).resolve() == temp_git_repo.resolve()


def test_get_repo_root_invalid(tmp_path: Path):
    with pytest.raises(NotAGitRepositoryError):
        get_repo_root(str(tmp_path))


def test_get_current_branch(temp_git_repo: Path):
    branch = get_current_branch(str(temp_git_repo))
    assert branch in ("main", "master")


def test_get_commit_metadata(temp_git_repo: Path):
    meta = get_commit_metadata(str(temp_git_repo), "HEAD")
    assert meta.author_name == "Tester"
    assert meta.author_email == "tester@example.com"
    assert "Add auth logic" in meta.message
    assert "Implemented JWT verification." in meta.message
    assert len(meta.sha) == 40
    assert isinstance(meta.committed_at, datetime)


def test_get_commit_diff_subsequent(temp_git_repo: Path):
    diff = get_commit_diff(str(temp_git_repo), "HEAD")
    assert "auth.py" in diff
    assert "def authenticate(token):" in diff


def test_get_commit_diff_root_commit(temp_git_repo: Path):
    shas = list_recent_commits(str(temp_git_repo), max_count=5)
    root_sha = shas[-1]
    diff = get_commit_diff(str(temp_git_repo), root_sha)
    assert "hello.py" in diff
    assert "print('hello world')" in diff


def test_get_changed_files(temp_git_repo: Path):
    files = get_changed_files(str(temp_git_repo), "HEAD")
    assert len(files) == 1
    assert files[0].path == "auth.py"
    assert files[0].status == "A"
    assert files[0].lines_added == 2
    assert files[0].lines_deleted == 0


def test_list_recent_and_between(temp_git_repo: Path):
    shas = list_recent_commits(str(temp_git_repo), max_count=10)
    assert len(shas) == 2

    # Between root and HEAD
    between = list_commits_between(str(temp_git_repo), shas[1], shas[0])
    assert len(between) == 1
    assert between[0] == shas[0]

