"""
AIDecision lifecycle (improve02 §4.1).

Every AI output is recorded here *before* it reaches the UI. Helpers keep the record honest:
signals without a value are stored as `value: None` with an explanation instead of a made-up number.
"""
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

from sqlalchemy.orm import Session

from app.models.ai_decision import AIDecision

RESOLUTION_STATUS = {
    "ACCEPT": "ACCEPTED",
    "EDIT": "EDITED",
    "REJECT": "REJECTED",
    "UNDO": "UNDONE",
    "SUPERSEDE": "SUPERSEDED",
}
OPEN_STATUSES = ("PROPOSED",)


def signal(
    name: str,
    value: Optional[float],
    weight: Optional[float] = None,
    explanation: str = "",
    *,
    display: Optional[str] = None,
) -> Dict[str, Any]:
    """
    One scored factor. `value=None` means "not available" and contributes nothing;
    the UI renders it as such (rule 4.1.3.2: no invented values).
    """
    contribution = None
    if value is not None and weight is not None:
        contribution = round(float(value) * float(weight), 4)
    return {
        "name": name,
        "value": None if value is None else round(float(value), 4),
        "weight": weight,
        "contribution": contribution,
        "display": display,
        "explanation": explanation,
    }


class DecisionService:
    @staticmethod
    def create(
        db: Session,
        *,
        kind: str,
        project_id: Optional[str] = None,
        draft_id: Optional[str] = None,
        subject_type: Optional[str] = None,
        subject_id: Optional[str] = None,
        inputs: Optional[Dict[str, Any]] = None,
        sources: Optional[List[Dict[str, Any]]] = None,
        signals: Optional[List[Dict[str, Any]]] = None,
        output: Optional[Dict[str, Any]] = None,
        alternatives: Optional[List[Dict[str, Any]]] = None,
        confidence: Optional[float] = None,
        confidence_method: Optional[str] = None,
        calibration: Optional[Dict[str, Any]] = None,
        engine: str = "DETERMINISTIC",
        provider: Optional[str] = None,
        model: Optional[str] = None,
        prompt_id: Optional[str] = None,
        prompt_version: Optional[str] = None,
        data_egress: bool = False,
        status: str = "PROPOSED",
        flush: bool = True,
    ) -> AIDecision:
        decision = AIDecision(
            kind=kind,
            project_id=project_id,
            draft_id=draft_id,
            subject_type=subject_type,
            subject_id=str(subject_id) if subject_id is not None else None,
            inputs=inputs or {},
            sources=sources or [],
            signals=signals or [],
            output=output or {},
            alternatives=alternatives or [],
            confidence=None if confidence is None else round(float(confidence), 4),
            confidence_method=confidence_method,
            calibration=calibration,
            engine=engine,
            provider=provider,
            model=model,
            prompt_id=prompt_id,
            prompt_version=prompt_version,
            data_egress=bool(data_egress),
            status=status,
            resolved_at=datetime.now(timezone.utc) if status != "PROPOSED" else None,
        )
        db.add(decision)
        if flush:
            db.flush()
        return decision

    @staticmethod
    def get(db: Session, decision_id: str) -> Optional[AIDecision]:
        return db.query(AIDecision).filter(AIDecision.id == decision_id).first()

    @staticmethod
    def mark(
        db: Session,
        decision: AIDecision,
        action: str,
        *,
        actor: Optional[str] = None,
        note: Optional[str] = None,
        edited_output: Optional[Dict[str, Any]] = None,
    ) -> AIDecision:
        """Record a human action on a decision (does not commit)."""
        status = RESOLUTION_STATUS.get(action.upper())
        if not status:
            raise ValueError(f"Unknown decision action '{action}'.")
        decision.status = status
        decision.human_actor = actor or "PM"
        decision.human_note = note
        decision.resolved_at = datetime.now(timezone.utc)
        if edited_output is not None:
            output = dict(decision.output or {})
            output["edited"] = edited_output
            decision.output = output
        return decision

    @staticmethod
    def list(
        db: Session,
        *,
        project_id: Optional[str] = None,
        draft_id: Optional[str] = None,
        kinds: Optional[Iterable[str]] = None,
        statuses: Optional[Iterable[str]] = None,
        subject_id: Optional[str] = None,
        data_egress: Optional[bool] = None,
        limit: int = 200,
    ) -> List[AIDecision]:
        query = db.query(AIDecision)
        if project_id:
            query = query.filter(AIDecision.project_id == project_id)
        if draft_id:
            query = query.filter(AIDecision.draft_id == draft_id)
        if kinds:
            query = query.filter(AIDecision.kind.in_(list(kinds)))
        if statuses:
            query = query.filter(AIDecision.status.in_(list(statuses)))
        if subject_id:
            query = query.filter(AIDecision.subject_id == subject_id)
        if data_egress is not None:
            query = query.filter(AIDecision.data_egress == data_egress)
        return query.order_by(AIDecision.created_at.desc()).limit(limit).all()


decision_service = DecisionService()
