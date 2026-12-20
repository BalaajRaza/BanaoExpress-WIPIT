"""
Resolving AI decisions (improve02 §4.1.4): one entry point behind every Accept / Edit / Reject / Undo.

Each decision kind registers a handler that performs the domain change (apply a status, set an
assignee, confirm a requirement, ...). Kinds without a handler only record the human action.
"""
from typing import Any, Callable, Dict, Optional

from sqlalchemy.orm import Session

from app.models import AIDecision, Reconciliation
from app.services.decision_service import decision_service

Handler = Callable[[Session, AIDecision, str, Optional[str], Optional[str], Optional[Dict[str, Any]]], None]
_HANDLERS: Dict[str, Handler] = {}


def register(kind: str):
    def wrap(fn: Handler) -> Handler:
        _HANDLERS[kind] = fn
        return fn
    return wrap


def resolve_decision(
    db: Session,
    decision_id: str,
    action: str,
    *,
    actor: Optional[str] = None,
    note: Optional[str] = None,
    edited_output: Optional[Dict[str, Any]] = None,
) -> AIDecision:
    decision = decision_service.get(db, decision_id)
    if not decision:
        raise LookupError("Decision not found")
    action = action.upper()
    if action == "UNDO":
        if decision.status not in ("APPLIED", "ACCEPTED", "EDITED"):
            raise ValueError("Only applied or accepted decisions can be undone.")
    elif decision.status != "PROPOSED":
        raise ValueError(f"Decision is already {decision.status.lower()}.")

    handler = _HANDLERS.get(decision.kind)
    if handler:
        handler(db, decision, action, actor, note, edited_output)
    else:
        decision_service.mark(db, decision, action, actor=actor, note=note, edited_output=edited_output)
        db.commit()
    db.refresh(decision)
    return decision


@register("COMMIT_MATCH")
def _resolve_commit_match(db, decision, action, actor, note, edited_output):
    from app.services.reconciliation_service import ReconciliationService

    recon = (
        db.query(Reconciliation)
        .filter(Reconciliation.decision_id == decision.id)
        .order_by(Reconciliation.created_at.asc())
        .first()
    )
    if not recon:
        raise LookupError("No reconciliation is linked to this decision.")
    service = ReconciliationService()
    if action == "UNDO":
        service.undo_reconciliation(db, recon.id, reviewer_id=actor)
        return
    mapping = {"ACCEPT": "APPROVE", "REJECT": "REJECT", "EDIT": "OVERRIDE"}
    new_task_id = (edited_output or {}).get("task_id") if action == "EDIT" else None
    service.review(db, recon.id, mapping[action], reviewed_by=actor, new_task_id=new_task_id, comment=note)


@register("TRUST_PROPOSAL")
def _resolve_trust_proposal(db, decision, action, actor, note, edited_output):
    """Accepting a trust proposal changes the project's trust level; the PM always decides (§4.3)."""
    from app.services.calibration_service import apply_trust_proposal

    if action == "ACCEPT":
        apply_trust_proposal(db, decision)
    decision_service.mark(db, decision, action, actor=actor, note=note, edited_output=edited_output)
    db.commit()


@register("ASSIGNMENT")
def _resolve_assignment(db, decision, action, actor, note, edited_output):
    """Accept / reject a suggested owner on a task proposal (assignment is never automatic)."""
    from app.models import TaskProposal

    proposal = db.query(TaskProposal).filter(TaskProposal.assignment_decision_id == decision.id).first()
    if proposal and action == "REJECT":
        proposal.assignee_ref, proposal.assignee_name = None, None
    elif proposal and action == "EDIT" and edited_output and "assignee_ref" in edited_output:
        proposal.assignee_ref = edited_output["assignee_ref"]
        proposal.assignee_name = edited_output.get("assignee_name")
    decision_service.mark(db, decision, action, actor=actor, note=note, edited_output=edited_output)
    db.commit()
