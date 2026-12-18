import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, Date, Float, String, Integer, Text, LargeBinary, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from app.database import Base


class Task(Base):
    __tablename__ = "tasks"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    repo_id = Column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=True)
    key = Column(String(20), nullable=True)          # "PAY-12"; assigned on insert
    title = Column(String(500), nullable=False)
    description = Column(Text, nullable=True)
    acceptance_criteria = Column(Text, default="[]")  # JSON array string
    status = Column(String(50), default="TO_DO")  # TO_DO | IN_REVIEW | DONE (app.core.task_status)
    assigned_to = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    priority = Column(String(50), default="MEDIUM")  # LOW, MEDIUM, HIGH, CRITICAL
    sort_order = Column(Integer, default=0)
    blocked_by = Column(Text, default="[]")  # JSON array string of task IDs
    blocks = Column(Text, default="[]")  # JSON array string of task IDs
    expected_paths = Column(Text, nullable=True)  # JSON array of code areas (from planning)
    embedding = Column(LargeBinary, nullable=True)  # float32 bytes
    # Planning v2: where the task sits in the plan and when it is scheduled.
    phase_id = Column(String(36), nullable=True)
    feature_id = Column(String(36), nullable=True)
    estimate_days = Column(Float, nullable=True)
    steps = Column(Text, nullable=True)  # JSON array of short ordered steps
    planned_start = Column(Date, nullable=True)
    planned_end = Column(Date, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    project = relationship("Project", back_populates="tasks")
    repository = relationship("Repository", back_populates="tasks")
    assignee = relationship("User", back_populates="tasks")
    reconciliations = relationship("Reconciliation", back_populates="task", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_tasks_repo_status", "repo_id", "status"),
        Index("idx_tasks_project_status", "project_id", "status"),
        Index("idx_tasks_assigned", "assigned_to"),
    )


from sqlalchemy import event as _event, text as _text  # noqa: E402


@_event.listens_for(Task, "before_insert")
def _assign_task_key(mapper, connection, target):
    """Give every task the next <PROJECTKEY>-<n> key in its project, regardless of how it was created."""
    if target.key or not target.project_id:
        return
    row = connection.execute(_text("SELECT key, name FROM projects WHERE id = :id"), {"id": target.project_id}).first()
    if not row:
        return
    from app.core.keys import project_key_from_name
    prefix = row[0] or project_key_from_name(row[1])
    existing = connection.execute(
        _text("SELECT key FROM tasks WHERE project_id = :p AND key LIKE :pattern"),
        {"p": target.project_id, "pattern": f"{prefix}-%"},
    ).fetchall()
    numbers = [int(k[0].rsplit("-", 1)[1]) for k in existing if k[0] and k[0].rsplit("-", 1)[1].isdigit()]
    target.key = f"{prefix}-{max(numbers, default=0) + 1}"
