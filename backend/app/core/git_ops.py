import os
import subprocess
import shutil
from datetime import datetime, timezone
import re
from pathlib import Path
from typing import List, Optional, Dict, Any, Tuple
from pydantic import BaseModel, Field


class CommitMetadata(BaseModel):
    sha: str
    author_name: str
    author_email: str
    committed_at: datetime
    message: str
    branch: str


class ChangedFile(BaseModel):
    path: str
    status: str = "M"  # A (Added), M (Modified), D (Deleted), R (Renamed)
    lines_added: int = 0
    lines_deleted: int = 0


class GitOpsError(Exception):
    """Base exception for Git operations."""
    pass


class GitNotInstalledError(GitOpsError):
    """Raised when git binary is not found on PATH."""
    pass


class NotAGitRepositoryError(GitOpsError):
    """Raised when target directory is not a valid git repository."""
    pass


def _run_git(args: List[str], repo_path: Optional[str] = None, timeout: int = 30,
             extra_env: Optional[Dict[str, str]] = None) -> str:
    """Execute a git CLI command safely via subprocess."""
    if not shutil.which("git"):
        raise GitNotInstalledError("Git CLI is not installed or not found on PATH.")

    cmd = ["git", "--no-pager"]
    if repo_path:
        cmd.extend(["-C", str(repo_path)])
    cmd.extend(args)

    # Never wait for a username/password prompt: on a server nobody can answer it and the request would hang.
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": "",
           "SSH_ASKPASS": "", "GIT_SSH_COMMAND": os.environ.get("GIT_SSH_COMMAND") or "ssh -o BatchMode=yes"}
    if extra_env:   # e.g. a private repository's token, as config git reads from the environment
        env.update(extra_env)
    try:
        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            env=env,
        )
    except subprocess.TimeoutExpired as e:
        raise GitOpsError(f"Git command timed out after {timeout}s: {redact_url_credentials(' '.join(cmd))}") from e
    except Exception as e:
        raise GitOpsError(f"Failed to execute git command: {e}") from e

    if result.returncode != 0:
        stderr_msg = result.stderr.strip()
        if "not a git repository" in stderr_msg.lower():
            raise NotAGitRepositoryError(f"Directory is not a git repository: {repo_path}")
        raise GitOpsError(f"Git command failed ({result.returncode}): {stderr_msg}")

    return result.stdout


def check_git_available() -> bool:
    """Check if git CLI is accessible."""
    return shutil.which("git") is not None


def get_repo_root(repo_path: str) -> str:
    """Get the absolute top-level directory of the Git repository."""
    output = _run_git(["rev-parse", "--show-toplevel"], repo_path=repo_path)
    return str(Path(output.strip()).resolve())


def get_current_branch(repo_path: str) -> str:
    """Get the current branch name (or HEAD if detached)."""
    try:
        output = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], repo_path=repo_path)
        branch = output.strip()
        return branch if branch else "HEAD"
    except GitOpsError:
        return "HEAD"


def get_commit_metadata(repo_path: str, commit_sha: str = "HEAD") -> CommitMetadata:
    """Retrieve structured metadata for a given commit SHA."""
    # Format: SHA%x1fAuthorName%x1fAuthorEmail%x1fCommitTimestamp%x1fSubject%x1fBody
    fmt = "%H%x1f%an%x1f%ae%x1f%cI%x1f%s%x1f%b"
    output = _run_git(["show", "-s", f"--format={fmt}", commit_sha], repo_path=repo_path)
    parts = output.strip().split("\x1f")

    if len(parts) < 5:
        raise GitOpsError(f"Unexpected git output format for commit {commit_sha}")

    sha = parts[0]
    author_name = parts[1]
    author_email = parts[2]
    iso_timestamp = parts[3]
    subject = parts[4]
    body = parts[5] if len(parts) > 5 else ""

    message = f"{subject}\n\n{body}".strip() if body else subject

    try:
        committed_at = datetime.fromisoformat(iso_timestamp)
    except ValueError:
        committed_at = datetime.now(timezone.utc)

    branch = get_current_branch(repo_path)

    return CommitMetadata(
        sha=sha,
        author_name=author_name,
        author_email=author_email,
        committed_at=committed_at,
        message=message,
        branch=branch
    )


def get_commit_parents(repo_path: str, commit_sha: str) -> List[str]:
    """Return list of parent commit SHAs for a given commit."""
    try:
        output = _run_git(["rev-parse", f"{commit_sha}^@"], repo_path=repo_path)
        return [p.strip() for p in output.strip().splitlines() if p.strip()]
    except GitOpsError:
        return []


def is_root_commit(repo_path: str, commit_sha: str) -> bool:
    """Check if the given commit is the initial (root) commit without parents."""
    return len(get_commit_parents(repo_path, commit_sha)) == 0


def is_merge_commit(repo_path: str, commit_sha: str) -> bool:
    """Check if the commit is a merge commit with 2 or more parents."""
    return len(get_commit_parents(repo_path, commit_sha)) >= 2


def get_commit_diff(repo_path: str, commit_sha: str = "HEAD") -> str:
    """Extract raw patch diff of the commit against its parent(s)."""
    parents = get_commit_parents(repo_path, commit_sha)
    if not parents:
        # Initial commit has no parent, diff against the empty tree
        empty_tree_sha = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
        return _run_git(["diff", empty_tree_sha, commit_sha], repo_path=repo_path)
    elif len(parents) >= 2:
        # Merge commit: diff against first parent (base branch) to capture merged changes
        return _run_git(["diff", f"{commit_sha}^1", commit_sha], repo_path=repo_path)
    else:
        # Standard commit diff against primary parent
        return _run_git(["diff", f"{commit_sha}~1", commit_sha], repo_path=repo_path)


def get_changed_files(repo_path: str, commit_sha: str = "HEAD") -> List[ChangedFile]:
    """List files changed in a commit along with added/deleted line statistics."""
    files: List[ChangedFile] = []
    
    # Determine base parent reference
    parents = get_commit_parents(repo_path, commit_sha)
    if not parents:
        parent_ref = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"
    elif len(parents) >= 2:
        parent_ref = f"{commit_sha}^1"
    else:
        parent_ref = f"{commit_sha}~1"

    # 1. Get status (A, M, D, R)
    status_output = _run_git(["diff", "--name-status", parent_ref, commit_sha], repo_path=repo_path)
    status_map: Dict[str, str] = {}
    for line in status_output.strip().splitlines():
        if not line.strip():
            continue
        parts = line.split(maxsplit=1)
        if len(parts) == 2:
            status_code = parts[0][0]  # Just first letter (e.g. R100 -> R)
            file_path = parts[1]
            status_map[file_path] = status_code

    # 2. Get numstat for added/deleted counts
    numstat_output = _run_git(["diff", "--numstat", parent_ref, commit_sha], repo_path=repo_path)
    for line in numstat_output.strip().splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) >= 3:
            added_str, deleted_str, file_path = parts[0], parts[1], parts[2]
            added = int(added_str) if added_str.isdigit() else 0
            deleted = int(deleted_str) if deleted_str.isdigit() else 0
            status = status_map.get(file_path, "M")
            files.append(
                ChangedFile(
                    path=file_path,
                    status=status,
                    lines_added=added,
                    lines_deleted=deleted
                )
            )

    return files


def list_recent_commits(repo_path: str, max_count: int = 10, branch: Optional[str] = None) -> List[str]:
    """Return list of recent commit SHAs."""
    args = ["log", f"-n{max_count}", "--format=%H"]
    if branch:
        args.append(branch)
    output = _run_git(args, repo_path=repo_path)
    return [sha.strip() for sha in output.strip().splitlines() if sha.strip()]


def list_commits_between(repo_path: str, base_sha: str, head_sha: str = "HEAD") -> List[str]:
    """Return list of commit SHAs between base_sha and head_sha in chronological order."""
    output = _run_git(["log", "--reverse", "--format=%H", f"{base_sha}..{head_sha}"], repo_path=repo_path)
    return [sha.strip() for sha in output.strip().splitlines() if sha.strip()]


_REMOTE_URL = re.compile(r"^(https://[\w.\-]+(:\d+)?/\S+|ssh://\S+|git@[\w.\-]+:\S+)$")


def clone_remote_repo(url: str, dest_dir: str, branch: Optional[str] = None, timeout: int = 600,
                      token: Optional[str] = None) -> str:
    """
    Clone a remote repository into `dest_dir` and return the path.
    Only https, ssh and scp-style URLs are accepted: git's `ext::`, `file:` and option-looking arguments can run
    commands or read local files, and the URL comes from the user.
    (A second, unchecked definition further down this module used to override this one.)
    """
    url = (url or "").strip()
    if not _REMOTE_URL.match(url) or url.startswith("-"):
        raise GitOpsError("Use an https:// or ssh URL, for example https://github.com/owner/repo.git")
    args = ["clone", "--quiet"]
    if branch and re.match(r"^[\w./\-]+$", branch) and not branch.startswith("-"):
        args += ["--branch", branch]
    args += ["--", url, dest_dir]
    from app.core.repo_secrets import git_auth_env
    try:
        _run_git(args, timeout=timeout, extra_env=git_auth_env(url, token))
    except GitOpsError as e:
        raise GitOpsError(explain_remote_error(str(e), url)) from e
    return str(Path(dest_dir).resolve())


def fetch_remote(repo_path: str, timeout: int = 120, url: Optional[str] = None, token: Optional[str] = None) -> None:
    """Bring a clone up to date with its remote (all branches, deleted branches pruned)."""
    from app.core.repo_secrets import git_auth_env
    try:
        _run_git(["fetch", "--quiet", "--prune", "origin", "+refs/heads/*:refs/remotes/origin/*"],
                 repo_path=repo_path, timeout=timeout, extra_env=git_auth_env(url or "", token))
    except GitOpsError as e:
        raise GitOpsError(explain_remote_error(str(e), "")) from e


PRIVATE_REPO_MESSAGE = ("WIPit couldn't open this repository: it is private, or the URL is wrong. For a private "
                        "repository, add a read-only access token. If you added one, check it can read this "
                        "repository and hasn't expired.")


def explain_remote_error(stderr: str, url: str) -> str:
    """Turn git's clone/fetch errors into something a person can act on."""
    low = stderr.lower()
    if ("could not read username" in low or "authentication failed" in low or "terminal prompts disabled" in low
            or "repository not found" in low or "permission denied (publickey)" in low):
        return PRIVATE_REPO_MESSAGE
    if "could not resolve host" in low or "unable to access" in low:
        return "WIPit couldn't reach the repository's host. Check the URL."
    if "timed out" in low:
        return "Cloning took too long. Try again, or use a smaller repository."
    if "remote branch" in low and "not found" in low:
        return "That branch doesn't exist in the repository."
    return "git couldn't fetch the repository: " + redact_url_credentials(stderr.strip())[-300:]


def redact_url_credentials(text: str) -> str:
    """Hide tokens embedded in URLs (https://token@host/...) before showing or logging text."""
    return re.sub(r"(https?://)[^/@\s]+@", r"\1***@", text or "")


BOT_NAME = re.compile(r"(\[bot\]|^dependabot|^renovate|^github-actions|^snyk-bot|^greenkeeper|-bot$)", re.IGNORECASE)


def list_contributors(repo_path: str) -> List[Dict[str, Any]]:
    """
    Everyone who ever committed (all branches), grouped by email, with commit counts and the last commit date.
    `.mailmap` is honoured (`%aN`/`%aE`), so teams that already normalise names get that for free.
    """
    try:
        output = _run_git(["log", "--all", "--use-mailmap", "--format=%aN%x1f%aE%x1f%aI"], repo_path=repo_path, timeout=120)
    except Exception:
        return []
    people: Dict[str, Dict[str, Any]] = {}
    for line in output.splitlines():
        parts = line.split("")
        if len(parts) < 3 or not parts[1].strip():
            continue
        name, email, when = parts[0].strip(), parts[1].strip().lower(), parts[2].strip()
        p = people.setdefault(email, {"email": email, "names": {}, "commits": 0, "last_commit_at": when,
                                      "is_bot": bool(BOT_NAME.search(name) or BOT_NAME.search(email.split("@")[0]))})
        p["commits"] += 1
        p["names"][name] = p["names"].get(name, 0) + 1
        if when > p["last_commit_at"]:
            p["last_commit_at"] = when
    out = []
    for p in people.values():
        names = sorted(p["names"], key=lambda n: -p["names"][n])
        out.append({"email": p["email"], "name": names[0] if names else p["email"], "other_names": names[1:],
                    "commits": p["commits"], "last_commit_at": p["last_commit_at"], "is_bot": p["is_bot"]})
    return sorted(out, key=lambda x: -x["commits"])


def list_repo_authors(repo_path: str, max_count: int = 100) -> List[Dict[str, str]]:
    """Return unique authors (name, email) from recent repository history."""
    try:
        output = _run_git(["log", "--use-mailmap", f"-n{max_count}", "--format=%aN%x1f%aE"], repo_path=repo_path)
        seen = set()
        authors = []
        for line in output.strip().splitlines():
            if not line.strip():
                continue
            parts = line.split("\x1f")
            if len(parts) >= 2:
                name, email = parts[0].strip(), parts[1].strip()
                if email and email.lower() not in seen:
                    seen.add(email.lower())
                    authors.append({"name": name, "email": email})
        return authors
    except Exception:
        return []


def count_repo_commits(repo_path: str) -> int:
    """Return total number of commits on the current branch."""
    try:
        output = _run_git(["rev-list", "--count", "HEAD"], repo_path=repo_path)
        return int(output.strip())
    except Exception:
        return 0


def list_repo_branches(repo_path: str) -> List[str]:
    """Return list of local and remote branch names in the repository."""
    try:
        output = _run_git(["branch", "-a", "--format=%(refname:short)"], repo_path=repo_path)
        branches = set()
        for line in output.splitlines():
            b = line.strip()
            if not b or "->" in b:
                continue
            if b.startswith("origin/"):
                b = b[7:]
            if b != "HEAD":
                branches.add(b)
        return sorted(list(branches)) if branches else ["main"]
    except Exception:
        return ["main"]


def detect_tech_stack(repo_path: str) -> Tuple[List[str], Optional[str]]:
    """
    Detect languages, frameworks, and architecture stack from manifest files
    in repository root or common subdirectories and recommend an initial project archetype.
    """
    p = Path(repo_path)
    stack_set = set()
    archetype = "CUSTOM"

    search_dirs = [p] + [d for d in [p / "backend", p / "frontend", p / "server", p / "client", p / "app"] if d.is_dir()]

    for target_dir in search_dirs:
        if (target_dir / "package.json").is_file():
            stack_set.add("JavaScript / TypeScript")
            try:
                import json
                pkg = json.loads((target_dir / "package.json").read_text(encoding="utf-8"))
                deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
                if any(k in deps for k in ("react-native", "expo", "@react-navigation/native")):
                    stack_set.add("React Native")
                    archetype = "MOBILE"
                elif any(k in deps for k in ("next", "react", "vue", "svelte")):
                    stack_set.add("Web Frontend")
                    if archetype == "CUSTOM":
                        archetype = "SAAS"
                if any(k in deps for k in ("express", "fastify", "nest", "@nestjs/core")):
                    stack_set.add("Node.js Backend")
                    if archetype == "CUSTOM":
                        archetype = "API"
            except Exception:
                pass

        if (target_dir / "pyproject.toml").is_file() or (target_dir / "requirements.txt").is_file() or (target_dir / "Pipfile").is_file():
            stack_set.add("Python")
            if archetype == "CUSTOM":
                archetype = "API"

        if (target_dir / "go.mod").is_file():
            stack_set.add("Go")
            if archetype == "CUSTOM":
                archetype = "API"

        if (target_dir / "Cargo.toml").is_file():
            stack_set.add("Rust")

        if (target_dir / "pom.xml").is_file() or (target_dir / "build.gradle").is_file():
            stack_set.add("Java / JVM")

        if (target_dir / "pubspec.yaml").is_file():
            stack_set.add("Flutter / Dart")
            archetype = "MOBILE"

        if (target_dir / "Dockerfile").is_file() or (target_dir / "docker-compose.yml").is_file():
            stack_set.add("Docker")

    return sorted(list(stack_set)), archetype


