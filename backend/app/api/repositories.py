import re
import os
import shutil
import string
from pathlib import Path
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Repository
from app.schemas.repository import (
    RepositoryCreate, 
    RepositoryResponse, 
    RepositoryUpdate,
    RepositoryValidateRequest,
    RepositoryValidateResponse,
    RepositoryAuthor,
    DirectoryItem,
    QuickAccessItem,
    FileSystemBrowseResponse,
    NativeBrowseResponse
)
from app.core.git_ops import (
    get_repo_root, 
    get_current_branch, 
    list_repo_authors, 
    count_repo_commits,
    list_repo_branches,
    detect_tech_stack,
    _run_git,
    GitOpsError,
    NotAGitRepositoryError,
)
from app.core.dialog import pick_folder_dialog
from app.services.hook_service import install_git_hook
from app.services.git_observer import git_observer
from app.services import remote_repos
from app.core import repo_secrets
from app.core.git_ops import PRIVATE_REPO_MESSAGE

router = APIRouter(prefix="/repositories", tags=["Repositories"])


def _laptop_only() -> None:
    """Folder browsing and git hooks act on this machine's disk: on a hosted server that is the server itself,
    which no user should be able to list or write to."""
    if remote_repos.is_hosted():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=remote_repos.HOSTED_LOCAL_PATH_MESSAGE)


@router.post("/validate", response_model=RepositoryValidateResponse)
def validate_repository_path(req: RepositoryValidateRequest):
    """Validate a local repository path or remote Git URL and detect project tech stack."""
    val = req.path_or_url.strip()
    if not val:
        return RepositoryValidateResponse(
            valid=False,
            state="NOT_FOUND",
            message="Please provide a valid path or URL."
        )

    is_remote = val.startswith("http://") or val.startswith("https://") or val.startswith("git@") or "github.com" in val

    if is_remote:
        # Ask the remote now (a second or two) rather than accept any URL and fail later at launch: a private or
        # mistyped repository is the most common reason a connection "worked" but nothing ever showed up.
        url, url_token = repo_secrets.split_credentials(val)
        token = (req.access_token or "").strip() or url_token
        clean_url = url if url_token else None
        try:
            info = remote_repos.probe(url, token=token)
        except GitOpsError as e:
            state = "AUTH_REQUIRED" if str(e) == PRIVATE_REPO_MESSAGE else "REMOTE_UNREACHABLE"
            return RepositoryValidateResponse(valid=False, state=state, is_remote=True, message=str(e),
                                              clean_url=clean_url)
        if info.get("empty"):
            return RepositoryValidateResponse(
                valid=True, state="EMPTY", is_remote=True, name=info["name"],
                default_branch=info["default_branch"], branches=[], clean_url=clean_url,
                message=(f"Found '{info['name']}'. It has no commits yet: WIPit will start tracking from the first "
                         f"commit you push."))
        return RepositoryValidateResponse(
            valid=True,
            state="OK",
            is_remote=True,
            name=info["name"],
            default_branch=info["default_branch"],
            branches=info["branches"],
            clean_url=clean_url,
            message=f"Found '{info['name']}' with {len(info['branches'])} branch(es)."
        )

    if remote_repos.is_hosted():
        return RepositoryValidateResponse(valid=False, state="LOCAL_PATHS_DISABLED", is_remote=False,
                                          message=remote_repos.HOSTED_LOCAL_PATH_MESSAGE)

    local_path = Path(val).expanduser()
    if not local_path.exists():
        return RepositoryValidateResponse(
            valid=False,
            state="NOT_FOUND",
            is_remote=False,
            message=f"Folder not found: {val}"
        )

    try:
        resolved = get_repo_root(str(local_path))
        branch = get_current_branch(resolved)
        authors_raw = list_repo_authors(resolved, max_count=50)
        commit_count = count_repo_commits(resolved)
        authors = [RepositoryAuthor(**a) for a in authors_raw]
        repo_name = Path(resolved).name
        branches = list_repo_branches(resolved)
        stack, suggested_archetype = detect_tech_stack(resolved)

        return RepositoryValidateResponse(
            valid=True,
            state="OK",
            is_remote=False,
            resolved_path=resolved,
            name=repo_name,
            default_branch=branch,
            branches=branches,
            commit_count=commit_count,
            authors=authors,
            detected_stack=stack,
            detected_archetype=suggested_archetype,
            message="Valid local Git repository detected."
        )
    except NotAGitRepositoryError as e:
        # Directory exists but is not a git repo (D7)
        return RepositoryValidateResponse(
            valid=False,
            state="NOT_A_REPO",
            is_remote=False,
            resolved_path=str(local_path.resolve()),
            message=f"Directory is not an initialized Git repository: {e}"
        )
    except GitOpsError as e:
        # Git itself failed (not installed, timeout, permissions): do NOT suggest `git init`.
        return RepositoryValidateResponse(
            valid=False,
            state="GIT_ERROR",
            is_remote=False,
            resolved_path=str(local_path.resolve()),
            message=f"Git could not read this folder: {e}"
        )


@router.post("", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
def register_repository(repo_in: RepositoryCreate, db: Session = Depends(get_db)):
    """Register or clone a Git repository in WIPIT."""
    resolved_path = None
    remote_url, token = None, None

    if repo_in.remote_url and not repo_in.local_path:
        # The token never stays in the URL: it is stored encrypted, on its own.
        remote_url, url_token = repo_secrets.split_credentials(repo_in.remote_url)
        token = (repo_in.access_token or "").strip() or url_token
        # One clone per URL (name + hash of the URL): a clone is only reused for the same repository.
        try:
            resolved_path = remote_repos.clone_or_reuse(remote_url, branch=repo_in.default_branch, token=token)
        except GitOpsError as e:
            # D7: never fall back to an empty `git init` that only *looks* connected.
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"state": "CLONE_FAILED", "message": str(e)},
            )
    else:
        remote_repos.refuse_local_paths_when_hosted()
        if not repo_in.local_path:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Either local_path or remote_url must be provided."
            )
        folder = Path(repo_in.local_path).expanduser().resolve()
        if not folder.is_dir():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail={"state": "NOT_FOUND", "message": f"Folder not found: {repo_in.local_path}"}
            )
        try:
            resolved_path = get_repo_root(str(folder))
        except NotAGitRepositoryError:
            if not repo_in.init_if_missing:
                # D7: initializing Git in a user's folder requires explicit consent.
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "state": "NOT_A_REPO",
                        "message": f"'{folder}' is not a Git repository. Confirm to initialize one "
                                   f"(resend with init_if_missing=true).",
                    },
                )
            try:
                _run_git(["init", "-b", repo_in.default_branch or "main"], repo_path=str(folder))
                resolved_path = get_repo_root(str(folder))
            except Exception as init_err:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Failed to initialize git repository in '{folder}': {init_err}"
                )
        except GitOpsError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Could not read Git repository at '{folder}': {e}"
            )

    # Check if already registered
    existing = db.query(Repository).filter(Repository.local_path == resolved_path).first()
    if existing:
        if token:   # connecting again with a (new) token replaces the stored one
            existing.access_token_enc = repo_secrets.encrypt(token)
            db.commit()
            db.refresh(existing)
        return existing

    repo_name = repo_in.name or Path(resolved_path).name
    repo = Repository(
        name=repo_name,
        local_path=resolved_path,
        default_branch=repo_in.default_branch,
        remote_url=remote_url,
        access_token_enc=repo_secrets.encrypt(token) if remote_url else None,
    )
    db.add(repo)
    db.commit()
    db.refresh(repo)
    return repo



@router.get("", response_model=List[RepositoryResponse])
def list_repositories(db: Session = Depends(get_db)):
    """Repositories linked to your projects (and ones not linked to any project yet)."""
    from app.core.access import accessible_project_ids, current_user_id
    from app.models import ProjectRepository
    query = db.query(Repository)
    me = current_user_id()
    if me:
        allowed = list(accessible_project_ids(db, me, manage_only=True)) or ["__none__"]
        mine = [r for (r,) in db.query(ProjectRepository.repo_id).filter(ProjectRepository.project_id.in_(allowed)).all()]
        linked = [r for (r,) in db.query(ProjectRepository.repo_id).distinct().all()]
        query = query.filter(Repository.id.in_(mine or ["__none__"]) | ~Repository.id.in_(linked or ["__none__"]))
    return query.order_by(Repository.created_at.desc()).all()


@router.get("/fs", response_model=FileSystemBrowseResponse)
def browse_filesystem(path: Optional[str] = None):
    """Browse local file system directories for interactive in-app folder picker."""
    _laptop_only()
    if not path or not path.strip():
        target = Path.cwd().resolve()
    else:
        target = Path(path).expanduser().resolve()

    if not target.exists() or not target.is_dir():
        target = Path.cwd().resolve()

    parent = str(target.parent.resolve()) if target.parent != target else None

    home = Path.home().resolve()
    quick_access = [
        {"name": "Current Workspace", "path": str(Path.cwd().resolve())},
        {"name": "Desktop", "path": str((home / "Desktop").resolve())},
        {"name": "Documents", "path": str((home / "Documents").resolve())},
        {"name": "Downloads", "path": str((home / "Downloads").resolve())},
        {"name": "Home", "path": str(home)},
    ]
    quick_access = [q for q in quick_access if Path(q["path"]).exists()]

    drives = []
    for letter in string.ascii_uppercase:
        d = Path(f"{letter}:\\")
        if d.exists():
            drives.append(str(d))

    directories = []
    try:
        with os.scandir(target) as it:
            for entry in it:
                if entry.name.startswith("."):
                    continue
                try:
                    if entry.is_dir(follow_symlinks=False):
                        is_git = (Path(entry.path) / ".git").exists()
                        directories.append({
                            "name": entry.name,
                            "path": str(Path(entry.path).resolve()),
                            "is_git_repo": is_git
                        })
                except (PermissionError, OSError):
                    continue
    except (PermissionError, OSError):
        pass

    directories.sort(key=lambda x: (not x["is_git_repo"], x["name"].lower()))

    return FileSystemBrowseResponse(
        current_path=str(target),
        parent_path=parent,
        quick_access=[QuickAccessItem(**q) for q in quick_access],
        drives=drives,
        directories=[DirectoryItem(**d) for d in directories]
    )


@router.api_route("/browse-native", methods=["GET", "POST"], response_model=NativeBrowseResponse)
def browse_native_folder():
    """Trigger native OS file explorer folder picker dialog window."""
    _laptop_only()
    path = pick_folder_dialog(title="Select Repository Folder")
    return NativeBrowseResponse(selected_path=path)


class AccessTokenBody(BaseModel):
    access_token: Optional[str] = Field(None, max_length=500)


@router.put("/{repo_id}/access-token", response_model=RepositoryResponse)
def set_access_token(repo_id: str, body: AccessTokenBody, db: Session = Depends(get_db)):
    """Replace (or, with an empty value, remove) the read-only token of a private repository connected by URL.
    The new token is tried against the repository first, so a wrong one is refused instead of breaking the sync."""
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")
    if not repo.remote_url:
        raise HTTPException(status_code=422, detail="Only repositories connected by URL use an access token.")
    url, _ = repo_secrets.split_credentials(repo.remote_url)
    token = (body.access_token or "").strip() or None
    try:
        remote_repos.probe(url, token=token)
    except GitOpsError as e:
        raise HTTPException(status_code=422, detail={"state": "REMOTE_UNREACHABLE", "message": str(e)})
    repo.remote_url = url
    repo.access_token_enc = repo_secrets.encrypt(token)
    db.commit()
    db.refresh(repo)
    return repo


@router.get("/{repo_id}", response_model=RepositoryResponse)
def get_repository(repo_id: str, db: Session = Depends(get_db)):
    """Get repository details by ID."""
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")
    return repo


@router.delete("/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_repository(repo_id: str, db: Session = Depends(get_db)):
    """Unregister a repository."""
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")
    db.delete(repo)
    db.commit()
    return None


@router.post("/{repo_id}/init-hook")
def initialize_git_hook(repo_id: str, db: Session = Depends(get_db)):
    """Install post-commit hook in target repository."""
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    _laptop_only()
    try:
        hook_path = install_git_hook(repo.local_path)
        return {"status": "SUCCESS", "message": "Git hook installed successfully", "hook_path": hook_path}
    except Exception as e:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(e))


@router.post("/{repo_id}/scan", status_code=status.HTTP_202_ACCEPTED)
def scan_repository(repo_id: str, db: Session = Depends(get_db)):
    """Manually trigger background commit scan for this repository."""
    repo = db.query(Repository).filter(Repository.id == repo_id).first()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    from app.services.job_worker import job_worker
    job = job_worker.enqueue(
        db=db,
        job_type="SCAN_REPO",
        payload={"repo_id": repo_id}
    )
    return {"status": "ACCEPTED", "job_id": job.id, "message": f"Scan queued for {repo.name}"}

