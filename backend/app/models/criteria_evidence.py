import uuid
from datetime import datetime, timezone

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, String, Text

from app.database import Base


class TaskCriteriaEvidence(Base):
    """Which commit addressed which acceptance criterion (improve02 §8.3: coverage accumulates across commits)."""

    __tablename__ = "task_criteria_evidence"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    task_id = Column(String(36), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False)
    criterion_index = Column(Integer, nullable=False)
    criterion = Column(Text, nullable=False)
    verdict = Column(String(16), nullable=False)          # ADDRESSED | PARTIAL
    commit_sha = Column(String(40), nullable=False)
    file = Column(String(1024), nullable=True)
    hunk_header = Column(String(255), nullable=True)
    decision_id = Column(String(36), ForeignKey("ai_decisions.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (Index("ix_task_criteria_evidence_task", "task_id", "criterion_index"),)
