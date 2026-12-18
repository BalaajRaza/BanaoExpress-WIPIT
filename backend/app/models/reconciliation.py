import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Float, Boolean, Text, DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.orm import relationship
from app.database import Base


class Reconciliation(Base):
    __tablename__ = "reconciliations"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = Column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    commit_sha = Column(String(40), ForeignKey("commits.sha", ondelete="CASCADE"), nullable=False)
    previous_status = Column(String(50), nullable=False)
    new_status = Column(String(50), nullable=False)
    confidence_score = Column(Float, nullable=False)
    reasoning = Column(Text, nullable=False)
    stage1_score = Column(Float, default=0.0)
    evidence_json = Column(Text, default="{}")  # JSON metadata (touched files, criteria matched, etc.)
    is_auto_applied = Column(Boolean, default=False)
    is_approved = Column(Boolean, nullable=True)  # None = pending, True = approved, False = rejected
    # Explainability record behind this reconciliation (improve02 §4.1)
    decision_id = Column(String(36), ForeignKey("ai_decisions.id", ondelete="SET NULL"), nullable=True)
    reviewed_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_comment = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    reviewed_at = Column(DateTime, nullable=True)

    task = relationship("Task", back_populates="reconciliations")
    commit = relationship("Commit", back_populates="reconciliations")
    reviewer = relationship("User", back_populates="reconciliation_reviews")

    __table_args__ = (
        UniqueConstraint("task_id", "commit_sha", name="uq_task_commit"),
        Index("idx_reconciliations_pending", "is_approved"),
    )

