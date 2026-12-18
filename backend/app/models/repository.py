import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Boolean, DateTime, Text
from sqlalchemy.orm import relationship
from app.database import Base


class Repository(Base):
    __tablename__ = "repositories"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    local_path = Column(String(1024), nullable=False, unique=True)
    default_branch = Column(String(100), default="main")
    remote_url = Column(String(1024), nullable=True)  # where it was cloned from, when it was (never with credentials)
    # Read-only token for a private repository, encrypted (app.core.repo_secrets). Never returned by the API.
    access_token_enc = Column(Text, nullable=True)
    last_processed_sha = Column(String(40), nullable=True)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    tasks = relationship("Task", back_populates="repository", cascade="all, delete-orphan")
    commits = relationship("Commit", back_populates="repository", cascade="all, delete-orphan")
    project_repositories = relationship("ProjectRepository", back_populates="repository", cascade="all, delete-orphan")

    @property
    def has_access_token(self) -> bool:
        return bool(self.access_token_enc)

