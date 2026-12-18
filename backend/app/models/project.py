import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, DateTime, ForeignKey
from sqlalchemy.orm import relationship
from app.database import Base


class Project(Base):
    __tablename__ = "projects"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    key = Column(String(10), nullable=True)          # short prefix for task keys, e.g. "PAY"
    description = Column(Text, nullable=True)
    archetype = Column(String(50), default="CUSTOM")  # FINTECH | SAAS | MOBILE | API | CUSTOM
    repo_id = Column(String(36), ForeignKey("repositories.id", ondelete="SET NULL"), nullable=True)
    default_branch = Column(String(100), default="main")
    settings_json = Column(Text, default="{}")  # Project-scoped configuration overrides
    owner_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)  # the creator
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    repository = relationship("Repository", foreign_keys=[repo_id])
    tasks = relationship("Task", back_populates="project", cascade="all, delete-orphan")
    project_repositories = relationship("ProjectRepository", back_populates="project", cascade="all, delete-orphan")
    members = relationship("ProjectMember", back_populates="project", cascade="all, delete-orphan")



from sqlalchemy import event as _event  # noqa: E402


@_event.listens_for(Project, "before_insert")
def _default_project_key(mapper, connection, target):
    if not target.key:
        from app.core.keys import project_key_from_name
        target.key = project_key_from_name(target.name)
