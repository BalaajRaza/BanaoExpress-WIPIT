"""
Repositories connected by URL (the only kind a hosted server accepts).

- `probe(url)` checks the URL is reachable (git ls-remote) and lists its branches, before anything is cloned.
- `clone_dir_for(url)` is one folder per URL (name + hash), so two repos called "api" never share a clone.
- `ensure_local_copy(repo)` re-clones a repository whose clone vanished (a hosted server's disk is wiped on every
  deploy) and fetches the latest commits; the poller calls it before looking for new commits.
- A brand-new repository with no commits yet is accepted: it is watched, and every commit pushed to it is new work.
- Private repositories use a read-only access token kept apart from the URL (see `app.core.repo_secrets`).
"""
import hashlib
import logging
import re
import shutil
import uuid
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import HTTPException, status

from app.config import is_hosted
from app.core import repo_secrets
from app.core.git_ops import GitOpsError, _run_git, clone_remote_repo, explain_remote_error, fetch_remote

logger = logging.getLogger("wipit.remote_repos")

REPOS_DIR = Path("data") / "repos"

HOSTED_LOCAL_PATH_MESSAGE = ("This WIPit server is online, so it can't open folders on your computer. "
                             "Connect the repository by its URL instead, e.g. https://github.com/owner/repo.git")


def refuse_local_paths_when_hosted(step: Optional[int] = None) -> None:
    if is_hosted():
        detail = {"state": "LOCAL_PATHS_DISABLED", "message": HOSTED_LOCAL_PATH_MESSAGE}
        if step is not None:
            detail.update({"step": step, "field": "path_or_url"})
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=detail)


def _normalized(url: str) -> str:
    u = (url or "").strip().rstrip("/")
    u = re.sub(r"(https?://)[^/@]+@", r"\1", u)   # credentials don't change which repository it is
    return re.sub(r"\.git$", "", u).lower()


def repo_name(url: str) -> str:
    return re.sub(r"\.git$", "", (url or "").strip().rstrip("/").rsplit("/", 1)[-1].rsplit(":", 1)[-1]) or "repo"


def clone_dir_for(url: str) -> Path:
    safe = re.sub(r"[^a-zA-Z0-9_\-]", "_", repo_name(url))[:60]
    digest = hashlib.sha1(_normalized(url).encode()).hexdigest()[:10]
    return (REPOS_DIR / f"{safe}-{digest}").resolve()


# Stored as `last_processed_sha` for a repository that had no commits when it was first scanned (git's own "no
# commit" id): once commits arrive, all of them are new work, not history to skip.
EMPTY_BASELINE = "0" * 40


def probe(url: str, timeout: int = 25, token: Optional[str] = None) -> Dict[str, object]:
    """Branches and default branch of a remote, or GitOpsError with a message a person can act on.
    A reachable repository without commits comes back with `empty: True` and no branches."""
    from app.core.git_ops import _REMOTE_URL
    url = (url or "").strip()
    if not _REMOTE_URL.match(url) or url.startswith("-"):
        raise GitOpsError("Use an https:// or ssh URL, for example https://github.com/owner/repo.git")
    try:
        out = _run_git(["ls-remote", "--symref", "--", url, "HEAD", "refs/heads/*"], timeout=timeout,
                       extra_env=repo_secrets.git_auth_env(url, token))
    except GitOpsError as e:
        raise GitOpsError(explain_remote_error(str(e), url)) from e
    default, branches = None, []
    for line in out.splitlines():
        if line.startswith("ref: ") and line.endswith("\tHEAD"):
            default = line[5:].split("\t")[0].replace("refs/heads/", "")
        elif "\trefs/heads/" in line:
            branches.append(line.split("\trefs/heads/", 1)[1])
    if not branches:
        return {"name": repo_name(url), "default_branch": default or "main", "branches": [], "empty": True}
    default = default if default in branches else ("main" if "main" in branches else branches[0])
    return {"name": repo_name(url), "default_branch": default, "empty": False,
            "branches": sorted(branches, key=lambda b: (b != default, b))}


def token_of(repo) -> Optional[str]:
    return repo_secrets.decrypt(getattr(repo, "access_token_enc", None))


def _origin_matches(path: Path, url: str) -> bool:
    try:
        origin = _run_git(["config", "--get", "remote.origin.url"], repo_path=str(path)).strip()
    except GitOpsError:
        return False
    return _normalized(origin) == _normalized(url)


def rmtree(path) -> None:
    """Remove a folder, including git's read-only object files (Windows refuses to delete those otherwise)."""
    import os
    import stat

    def _force(func, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        func(target)
    if Path(path).exists():
        shutil.rmtree(path, onexc=_force)  # Python 3.12+ (the Docker image is 3.12)


def clone_into(url: str, dest: Path, branch: Optional[str] = None, token: Optional[str] = None) -> str:
    """Clone `url` to `dest` through a temporary folder, so a failed clone never leaves a half-made repository.
    `branch` is accepted for older callers and not used: the clone follows the remote's HEAD, commits are read from
    `origin/<branch>` (see `tracking_ref`), and an empty repository has no branch to check out yet."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.parent / f".tmp-{uuid.uuid4()}"
    try:
        clone_remote_repo(url, str(tmp), token=token)
        rmtree(dest)
        tmp.rename(dest)
    finally:
        if tmp.exists():
            rmtree(tmp)
    return str(dest.resolve())


def clone_or_reuse(url: str, branch: Optional[str] = None, token: Optional[str] = None) -> str:
    """The clone for this URL: reused (and fetched) when it is already there, otherwise cloned."""
    dest = clone_dir_for(url)
    if (dest / ".git").exists() and _origin_matches(dest, url):
        try:
            fetch_remote(str(dest), url=url, token=token)
        except GitOpsError as e:
            logger.warning("Fetch failed for an existing clone: %s", e)
        return str(dest)
    return clone_into(url, dest, branch, token=token)


def ensure_local_copy(repo) -> bool:
    """For a URL-connected repository: re-clone it if its folder is gone, then fetch. Returns False if the
    repository can't be reached (logged; the next poll tries again)."""
    if not getattr(repo, "remote_url", None):
        return Path(repo.local_path or "").exists()
    path = Path(repo.local_path) if repo.local_path else clone_dir_for(repo.remote_url)
    token = token_of(repo)
    try:
        if not (path / ".git").exists():
            logger.info("Clone of '%s' is missing (new deploy?); cloning it again.", repo.name)
            clone_into(repo.remote_url, path, repo.default_branch, token=token)
        else:
            fetch_remote(str(path), url=repo.remote_url, token=token)
        return True
    except GitOpsError as e:
        logger.warning("Could not update repository '%s': %s", repo.name, e)
        return False


def tracking_ref(repo) -> str:
    """What "the latest commit" means: the remote's branch for URL-connected repos, HEAD for local folders."""
    if getattr(repo, "remote_url", None):
        return f"origin/{repo.default_branch or 'main'}"
    return "HEAD"


def branch_of_ref(ref: str) -> Optional[str]:
    """'origin/main' -> 'main'. None for 'HEAD' (a local folder: its checkout is the branch)."""
    if ref and ref.startswith("origin/"):
        return ref[len("origin/"):] or None
    return None


def branch_exists(path: str, ref: str) -> bool:
    try:
        _run_git(["rev-parse", "--verify", "--quiet", ref + "^{commit}"], repo_path=path)
        return True
    except GitOpsError:
        return False


def has_commits(path: str, ref: str = "HEAD") -> bool:
    return branch_exists(path, ref)


def adopt_branch(path: str, preferred: Optional[str]) -> Optional[str]:
    """For a clone whose tracked branch doesn't exist (e.g. it was empty, and the first push went to `master`):
    the branch to watch now, or None while the remote still has no branches."""
    branches = list_branches(path)
    if not branches:
        return None
    for name in (preferred, "main", "master"):
        if name and name in branches:
            return name
    return sorted(branches)[0]


def list_branches(path: str) -> List[str]:
    try:
        out = _run_git(["for-each-ref", "--format=%(refname:short)", "refs/remotes/origin"], repo_path=path)
    except GitOpsError:
        return []
    return [b.replace("origin/", "", 1) for b in out.split() if b != "origin/HEAD"]
