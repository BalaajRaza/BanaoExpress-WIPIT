from datetime import datetime, timezone
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import Reconciliation, Task, Commit, User
from app.schemas.reconciliation import ReconciliationResponse, ReconciliationReviewRequest
from app.services.activity_service import activity_service, task_event_data

router = APIRouter(prefix="/reconciliations", tags=["Reconciliations"])


def enrich_reconciliation(r: Reconciliation, db: Session) -> ReconciliationResponse:
    import json
    task = db.query(Task).filter(Task.id == r.task_id).first()
    commit = db.query(Commit).filter(Commit.sha == r.commit_sha).first()
    evidence = json.loads(r.evidence_json) if getattr(r, "evidence_json", None) else {}

    return ReconciliationResponse(
        id=r.id,
        task_id=r.task_id,
        commit_sha=r.commit_sha,
        previous_status=r.previous_status,
        new_status=r.new_status,
        confidence_score=r.confidence_score,
        stage1_score=getattr(r, "stage1_score", 0.0) or 0.0,
        reasoning=r.reasoning,
        is_auto_applied=r.is_auto_applied,
        is_approved=r.is_approved,
        reviewed_by=r.reviewed_by,
        review_comment=r.review_comment,
        evidence=evidence,
        decision_id=getattr(r, "decision_id", None),
        created_at=r.created_at,
        reviewed_at=r.reviewed_at,
        task_title=task.title if task else None,
        commit_message=commit.message if commit else None,
        commit_author=commit.author_name if commit else None
    )


@router.get("", response_model=List[ReconciliationResponse])
def list_reconciliations(
    task_id: Optional[str] = Query(None, description="Filter by task ID"),
    project_id: Optional[str] = Query(None, description="Filter by project ID"),
    db: Session = Depends(get_db)
):
    """List all reconciliation audit trail events."""
    query = db.query(Reconciliation)
    if task_id:
        query = query.filter(Reconciliation.task_id == task_id)
    if project_id:
        query = query.join(Task, Task.id == Reconciliation.task_id).filter(Task.project_id == project_id)
    from app.core.access import accessible_project_ids, current_user_id
    if current_user_id() and not project_id:
        allowed = list(accessible_project_ids(db, current_user_id(), manage_only=True)) or ["__none__"]
        query = query.join(Task, Task.id == Reconciliation.task_id).filter(Task.project_id.in_(allowed))
    recons = query.order_by(Reconciliation.created_at.desc()).limit(100).all()
    return [enrich_reconciliation(r, db) for r in recons]


@router.get("/pending", response_model=List[ReconciliationResponse])
def list_pending_reviews(
    project_id: Optional[str] = Query(None, description="Filter by project ID"),
    db: Session = Depends(get_db)
):
    """List all flagged reconciliations awaiting PM review (HITL queue)."""
    query = db.query(Reconciliation).filter(Reconciliation.is_approved.is_(None))
    if project_id:
        query = query.join(Task, Task.id == Reconciliation.task_id).filter(Task.project_id == project_id)
    from app.core.access import accessible_project_ids, current_user_id
    if current_user_id() and not project_id:
        allowed = list(accessible_project_ids(db, current_user_id(), manage_only=True)) or ["__none__"]
        query = query.join(Task, Task.id == Reconciliation.task_id).filter(Task.project_id.in_(allowed))
    pending = query.order_by(Reconciliation.created_at.desc()).all()
    return [enrich_reconciliation(r, db) for r in pending]


@router.post("/{reconciliation_id}/review", response_model=ReconciliationResponse)
def review_reconciliation(
    reconciliation_id: str,
    review_in: ReconciliationReviewRequest,
    db: Session = Depends(get_db)
):
    """
    Human-In-The-Loop (HITL) PM review action:
    - APPROVE: Applies the suggested status change to the task.
    - REJECT: Discards the suggestion (task status remains unchanged).
    - OVERRIDE: Re-targets the commit to a different task.
    """
    from app.services.reconciliation_service import ReconciliationService
    try:
        recon = ReconciliationService().review(
            db,
            reconciliation_id,
            review_in.action,
            reviewed_by=review_in.reviewed_by,
            new_task_id=review_in.new_task_id,
            comment=review_in.comment,
        )
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return enrich_reconciliation(recon, db)


@router.post("/{reconciliation_id}/undo")
def undo_reconciliation(
    reconciliation_id: str,
    db: Session = Depends(get_db)
):
    """Roll back an applied reconciliation transition to its prior status."""
    from app.services.reconciliation_service import ReconciliationService
    recon_service = ReconciliationService()
    try:
        res = recon_service.undo_reconciliation(db, reconciliation_id)
        return res
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
