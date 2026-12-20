import json
import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.diff_sanitizer import redact_secrets
from app.core.git_ops import GitOpsError, get_changed_files, get_commit_diff
from app.models import Commit, Reconciliation, Repository, Task
from app.schemas.commit import CommitResponse
from app.services.remote_repos import ensure_local_copy

logger = logging.getLogger("wipit.commits")

router = APIRouter(prefix="/commits", tags=["Commits"])


def format_commit_response(c: Commit) -> CommitResponse:
    tags = json.loads(c.technical_tags) if c.technical_tags else []
    return CommitResponse(
        sha=c.sha,
        repo_id=c.repo_id,
        author_name=c.author_name,
        author_email=c.author_email,
        message=c.message,
        branch=c.branch,
        committed_at=c.committed_at,
        diff_summary=c.diff_summary,
        technical_tags=tags,
        scope=c.scope,
        progress_indicator=c.progress_indicator,
        processing_status=c.processing_status,
        error_message=c.error_message,
        processed_at=c.processed_at
    )


@router.get("", response_model=List[CommitResponse])
def list_commits(
    repo_id: Optional[str] = Query(None, description="Filter by repository ID"),
    author: Optional[str] = Query(None, description="Filter by author email"),
    db: Session = Depends(get_db)
):
    """List analyzed commits."""
    query = db.query(Commit)
    if repo_id:
        query = query.filter(Commit.repo_id == repo_id)
    if author:
        query = query.filter(Commit.author_email == author)
    from app.core.access import accessible_project_ids, current_user_id
    me = current_user_id()
    if me:  # commits of repositories linked to projects you manage
        from app.models import ProjectRepository
        allowed = list(accessible_project_ids(db, me, manage_only=True)) or ["__none__"]
        repo_ids = [r for (r,) in db.query(ProjectRepository.repo_id).filter(ProjectRepository.project_id.in_(allowed)).all()]
        query = query.filter(Commit.repo_id.in_(repo_ids or ["__none__"]))
    commits = query.order_by(Commit.committed_at.desc()).limit(100).all()
    return [format_commit_response(c) for c in commits]


@router.get("/{sha}")
def get_commit(sha: str, db: Session = Depends(get_db)):
    """Get commit details including matched reconciliation records."""
    c = db.query(Commit).filter(Commit.sha == sha).first()
    if not c:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Commit not found")

    resp = format_commit_response(c).model_dump()

    # Find reconciliation details if matched
    recons = db.query(Reconciliation).filter(Reconciliation.commit_sha == sha).all()
    matched_tasks = []
    for r in recons:
        task = db.query(Task).filter(Task.id == r.task_id).first()
        matched_tasks.append({
            "task_id": r.task_id,
            "task_title": task.title if task else None,
            "transition": f"{r.previous_status} -> {r.new_status}",
            "confidence_score": r.confidence_score,
            "reasoning": r.reasoning,
            "is_auto_applied": r.is_auto_applied,
            "is_approved": r.is_approved
        })

    resp["reconciliations"] = matched_tasks

    # The diff is read from the repository's clone, which a new deploy wipes: restore it when needed.
    resp["diff"], resp["changed_files"], resp["diff_error"] = "", [], None
    repo = db.query(Repository).filter(Repository.id == c.repo_id).first()
    if repo:
        try:
            try:
                diff_text = get_commit_diff(repo.local_path, sha)
            except GitOpsError:
                if not ensure_local_copy(repo):
                    raise
                diff_text = get_commit_diff(repo.local_path, sha)
            resp["diff"] = redact_secrets(diff_text)[0]
            resp["changed_files"] = [f.model_dump() for f in get_changed_files(repo.local_path, sha)]
        except Exception as e:
            logger.warning("No diff for commit %s: %s", sha[:8], e)
            resp["diff_error"] = "The code for this commit couldn't be read from the repository."

    return resp
