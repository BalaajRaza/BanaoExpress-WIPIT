import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, String, Text

from app.database import Base
from app.models.types import JSONText


class AIDecision(Base):
    """
    Explainability record for every AI output (improve02 §4.1).

    One row per decision: what was examined (inputs), what it is based on (sources/citations),
    how it was scored (signals), what it decided (output), what else was considered
    (alternatives), which engine/model/prompt produced it, and what the human did about it.
    """

    __tablename__ = "ai_decisions"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    # Pre-launch work (onboarding) is scoped to a draft until the project exists.
    draft_id = Column(String(36), nullable=True)

    # DOC_CLASSIFICATION | REQUIREMENT_EXTRACTION | OPEN_QUESTION | TASK_DECOMPOSITION | ASSIGNMENT
    # | COMMIT_MATCH | STATUS_SUGGESTION | RISK_FLAG | STATUS_SUMMARY | TRUST_PROPOSAL
    kind = Column(String(40), nullable=False)
    subject_type = Column(String(30), nullable=True)   # DOCUMENT | REQUIREMENT | TASK | COMMIT | PROJECT
    subject_id = Column(String(64), nullable=True)

    inputs = Column(JSONText(empty={}), default=dict)
    sources = Column(JSONText(empty=[]), default=list)
    signals = Column(JSONText(empty=[]), default=list)
    output = Column(JSONText(empty={}), default=dict)
    alternatives = Column(JSONText(empty=[]), default=list)
    confidence = Column(Float, nullable=True)
    confidence_method = Column(String(40), nullable=True)
    calibration = Column(JSONText(empty=None), nullable=True)

    engine = Column(String(20), nullable=True)          # LLM | HEURISTIC | DETERMINISTIC | HYBRID
    provider = Column(String(60), nullable=True)
    model = Column(String(100), nullable=True)
    prompt_id = Column(String(60), nullable=True)
    prompt_version = Column(String(20), nullable=True)
    data_egress = Column(Boolean, default=False)

    # PROPOSED | APPLIED | ACCEPTED | EDITED | REJECTED | UNDONE | SUPERSEDED
    status = Column(String(20), default="PROPOSED")
    human_actor = Column(String(36), nullable=True)
    human_note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    resolved_at = Column(DateTime, nullable=True)

    __table_args__ = (
        Index("ix_ai_decisions_project_kind", "project_id", "kind"),
        Index("ix_ai_decisions_subject", "subject_type", "subject_id"),
        Index("ix_ai_decisions_status", "status"),
        Index("ix_ai_decisions_draft", "draft_id"),
        Index("ix_ai_decisions_created", "created_at"),
    )
