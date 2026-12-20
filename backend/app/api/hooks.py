from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.schemas.hook import HookCommitPayload
from app.services.job_worker import job_worker

router = APIRouter(prefix="/hooks", tags=["Hooks"])


@router.post("/commit", status_code=status.HTTP_202_ACCEPTED)
def intercept_git_commit(payload: HookCommitPayload, db: Session = Depends(get_db)):
    """
    Webhook endpoint invoked by local Git post-commit hook.
    Idempotently enqueues PROCESS_COMMIT background job and returns HTTP 202 in <50ms.
    """
    dedupe_key = f"commit:{payload.commit_sha}"
    job = job_worker.enqueue(
        db=db,
        job_type="PROCESS_COMMIT",
        payload={
            "commit_sha": payload.commit_sha,
            "repo_path": payload.repo_path,
            "author_email": payload.author_email,
            "branch": payload.branch,
            "source": "hook",  # lets the worker mark the hook as verified once this job succeeds
        },
        dedupe_key=dedupe_key
    )
    return {
        "status": "ACCEPTED",
        "job_id": job.id,
        "message": "Commit queued for background reconciliation"
    }
