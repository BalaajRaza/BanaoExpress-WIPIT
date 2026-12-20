from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.api.deps import get_db
from app.models.job import Job
from app.schemas.job import JobResponse

router = APIRouter(prefix="/jobs", tags=["Jobs"])


@router.get("", response_model=List[JobResponse])
def list_jobs(
    project_id: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db)
):
    """List background jobs filtered by project_id and/or status."""
    target_project_id = project_id if isinstance(project_id, str) and project_id else None
    target_status = status if isinstance(status, str) and status else None
    safe_limit = int(limit) if isinstance(limit, (int, str)) and str(limit).isdigit() else 50

    query = db.query(Job)
    if target_project_id:
        query = query.filter(Job.project_id == target_project_id)
    if target_status:
        query = query.filter(Job.status == target_status)
    from app.core.access import accessible_project_ids, current_user_id
    me = current_user_id()
    if me and not target_project_id:
        allowed = list(accessible_project_ids(db, me, manage_only=True)) or ["__none__"]
        query = query.filter(Job.project_id.in_(allowed))
    return query.order_by(desc(Job.created_at)).limit(safe_limit).all()


@router.get("/{job_id}", response_model=JobResponse)
def get_job(job_id: str, db: Session = Depends(get_db)):
    """Get status and details of a specific background job."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found."
        )
    return job


@router.post("/{job_id}/retry", response_model=JobResponse)
def retry_failed_job(job_id: str, db: Session = Depends(get_db)):
    """Reset a FAILED job back to QUEUED for another execution attempt."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found."
        )
    if job.status not in ("FAILED", "QUEUED"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot retry job in '{job.status}' state."
        )

    job.status = "QUEUED"
    job.attempts = 0
    job.error = None
    job.progress = 0.0
    job.progress_message = "Retrying job execution"
    db.commit()
    db.refresh(job)
    return job


@router.post("/{job_id}/cancel", response_model=JobResponse)
def cancel_job(job_id: str, db: Session = Depends(get_db)):
    """Cancel or pause a QUEUED or RUNNING background job."""
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Job '{job_id}' not found."
        )
    if job.status not in ("SUCCEEDED", "FAILED", "CANCELLED"):
        job.status = "CANCELLED"
        job.progress_message = "Paused by user"
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(job)
    return job
