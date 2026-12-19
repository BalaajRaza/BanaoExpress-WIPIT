import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text

from app.database import Base
from app.models.types import JSONText


def _uuid() -> str:
    return str(uuid.uuid4())


def _now():
    return datetime.now(timezone.utc)


class Requirement(Base):
    """Pass A output (improve02 §6.1): one testable requirement with its verified source quote."""

    __tablename__ = "requirements"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    draft_id = Column(String(36), nullable=True)
    key = Column(String(20), nullable=False)                  # "R-12" (per scope)
    statement = Column(Text, nullable=False)
    kind = Column(String(20), default="FUNCTIONAL")           # FUNCTIONAL | NON_FUNCTIONAL | CONSTRAINT | ASSUMPTION
    priority_hint = Column(String(12), default="UNSPECIFIED")  # MUST | SHOULD | COULD | UNSPECIFIED
    module = Column(String(120), nullable=True)
    status = Column(String(12), default="PROPOSED")           # PROPOSED | CONFIRMED | REJECTED | MERGED
    merged_into_id = Column(String(36), nullable=True)

    document_id = Column(String(36), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    section_id = Column(String(36), nullable=True)
    quote = Column(Text, nullable=True)
    verification = Column(String(16), default="UNVERIFIED")   # VERIFIED | VERIFIED_FUZZY | UNVERIFIED
    verification_ratio = Column(Float, nullable=True)
    matched_span = Column(Text, nullable=True)
    source_role = Column(String(16), default="REQUIREMENTS")  # REQUIREMENTS | CONTEXT (from a PARTIAL doc)
    extra_citations = Column(JSONText(empty=[]), default=list)  # citations of merged duplicates
    decision_id = Column(String(36), ForeignKey("ai_decisions.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=_now)

    __table_args__ = (
        Index("ix_requirements_project", "project_id"),
        Index("ix_requirements_draft", "draft_id"),
    )


class OpenQuestion(Base):
    __tablename__ = "open_questions"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    draft_id = Column(String(36), nullable=True)
    text = Column(Text, nullable=False)
    why_it_matters = Column(Text, nullable=True)
    severity = Column(String(12), default="IMPORTANT")        # BLOCKING | IMPORTANT | MINOR
    status = Column(String(12), default="OPEN")               # OPEN | ANSWERED | DISMISSED
    answer = Column(Text, nullable=True)
    related_requirement_ids = Column(JSONText(empty=[]), default=list)
    document_id = Column(String(36), nullable=True)
    section_id = Column(String(36), nullable=True)
    decision_id = Column(String(36), ForeignKey("ai_decisions.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=_now)

    __table_args__ = (
        Index("ix_open_questions_project", "project_id"),
        Index("ix_open_questions_draft", "draft_id"),
    )


class TaskProposal(Base):
    """Pass B output (improve02 §6.2): a reviewable task, traced to requirements, before it becomes a Task."""

    __tablename__ = "task_proposals"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    draft_id = Column(String(36), nullable=True)
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    module = Column(String(120), nullable=True)
    requirement_keys = Column(JSONText(empty=[]), default=list)
    acceptance_criteria = Column(JSONText(empty=[]), default=list)
    skill_tags = Column(JSONText(empty=[]), default=list)
    expected_paths = Column(JSONText(empty=[]), default=list)
    size = Column(String(2), default="M")                     # S | M | L
    priority = Column(String(12), default="MEDIUM")
    target_role = Column(String(20), default="FULLSTACK")
    depends_on = Column(JSONText(empty=[]), default=list)       # proposal ids
    split_rationale = Column(Text, nullable=True)
    issues = Column(JSONText(empty=[]), default=list)           # validation notes shown in the review grid
    pm_added = Column(Boolean, default=False)
    source = Column(String(16), default="REQUIREMENTS")       # REQUIREMENTS | INTENT | MANUAL
    assignee_ref = Column(String(255), nullable=True)         # user id (project) or roster email (draft)
    assignee_name = Column(String(255), nullable=True)
    assignment_decision_id = Column(String(36), nullable=True)
    decision_id = Column(String(36), ForeignKey("ai_decisions.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(12), default="PROPOSED")           # PROPOSED | REJECTED | COMMITTED
    task_id = Column(String(36), nullable=True)
    ordinal = Column(Integer, default=0)
    # Planning v2
    feature_id = Column(String(36), nullable=True)
    phase_id = Column(String(36), nullable=True)
    estimate_days = Column(Float, nullable=True)
    steps = Column(JSONText(empty=[]), default=list)
    planned_start = Column(Date, nullable=True)
    planned_end = Column(Date, nullable=True)
    created_at = Column(DateTime, default=_now)

    __table_args__ = (
        Index("ix_task_proposals_project", "project_id"),
        Index("ix_task_proposals_draft", "draft_id"),
    )


class RequirementTaskLink(Base):
    __tablename__ = "requirement_task_links"

    requirement_id = Column(String(36), ForeignKey("requirements.id", ondelete="CASCADE"), primary_key=True)
    task_id = Column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True)
