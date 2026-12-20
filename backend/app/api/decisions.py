from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.models import AIDecision, Reconciliation, Task
from app.schemas.decision import DecisionResolveRequest, DecisionResponse
from app.services.decision_resolution import resolve_decision
from app.services.decision_service import decision_service

router = APIRouter(prefix="/decisions", tags=["AI Decisions"])


def to_response(db: Session, d: AIDecision) -> DecisionResponse:
    resp = DecisionResponse.model_validate(d)
    if d.kind == "COMMIT_MATCH":
        recon = db.query(Reconciliation.id).filter(Reconciliation.decision_id == d.id).first()
        resp.reconciliation_id = recon[0] if recon else None
    if d.subject_type == "TASK" and d.subject_id:
        title = db.query(Task.title).filter(Task.id == d.subject_id).first()
        resp.subject_label = title[0] if title else None
    return resp


@router.get("", response_model=List[DecisionResponse])
def list_decisions(
    project_id: Optional[str] = Query(None),
    draft_id: Optional[str] = Query(None),
    kind: Optional[List[str]] = Query(None, description="Repeatable: kind=COMMIT_MATCH&kind=ASSIGNMENT"),
    status_filter: Optional[List[str]] = Query(None, alias="status"),
    subject_id: Optional[str] = Query(None),
    data_egress: Optional[bool] = Query(None, description="true = only decisions whose content was sent to a cloud provider (egress audit)"),
    limit: int = Query(200, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    """List explainability records (newest first)."""
    decisions = decision_service.list(
        db, project_id=project_id, draft_id=draft_id, kinds=kind, statuses=status_filter,
        subject_id=subject_id, data_egress=data_egress, limit=limit,
    )
    from app.core.access import accessible_project_ids, current_user_id
    me = current_user_id()
    if me and not project_id and not draft_id:
        allowed = accessible_project_ids(db, me, manage_only=True)
        decisions = [d for d in decisions if d.project_id in allowed]
    return [to_response(db, d) for d in decisions]


@router.get("/{decision_id}", response_model=DecisionResponse)
def get_decision(decision_id: str, db: Session = Depends(get_db)):
    decision = decision_service.get(db, decision_id)
    if not decision:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Decision not found")
    return to_response(db, decision)


@router.post("/{decision_id}/resolve", response_model=DecisionResponse)
def resolve(decision_id: str, body: DecisionResolveRequest, db: Session = Depends(get_db)):
    """Accept / Edit / Reject / Undo any AI decision. Applies the domain change for its kind."""
    try:
        decision = resolve_decision(
            db, decision_id, body.action, actor=body.actor, note=body.note, edited_output=body.edited_output
        )
    except LookupError as e:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    return to_response(db, decision)
