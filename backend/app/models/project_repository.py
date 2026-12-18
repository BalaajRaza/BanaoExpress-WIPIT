import json
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, Text, ForeignKey
from sqlalchemy.types import TypeDecorator
from sqlalchemy.orm import relationship
from app.database import Base


class JsonEncodedList(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return "[]"
        if isinstance(value, str):
            return value
        return json.dumps(value)

    def process_result_value(self, value, dialect):
        if not value:
            return []
        if isinstance(value, list):
            return value
        try:
            return json.loads(value)
        except Exception:
            return []


class ProjectRepository(Base):
    __tablename__ = "project_repositories"

    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    repo_id = Column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), primary_key=True)
    is_primary = Column(Boolean, default=True)
    tracked_branches = Column(JsonEncodedList, default=list)
    hook_installed = Column(Boolean, default=False)
    hook_verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    project = relationship("Project", back_populates="project_repositories")
    repository = relationship("Repository", back_populates="project_repositories")

    @property
    def branches_list(self):
        if isinstance(self.tracked_branches, list):
            return self.tracked_branches
        if not self.tracked_branches:
            return []
        try:
            return json.loads(self.tracked_branches)
        except Exception:
            return []
