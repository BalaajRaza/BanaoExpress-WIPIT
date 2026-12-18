from datetime import datetime, timezone
from sqlalchemy import Column, String, Text, DateTime, ForeignKey, Index
from sqlalchemy.orm import relationship
from app.database import Base


class Commit(Base):
    __tablename__ = "commits"

    sha = Column(String(40), primary_key=True)
    repo_id = Column(String(36), ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False)
    author_name = Column(String(255), nullable=False)
    author_email = Column(String(255), nullable=False)
    message = Column(Text, nullable=False)
    branch = Column(String(100), nullable=False)
    committed_at = Column(DateTime, nullable=False)
    diff_summary = Column(Text, nullable=True)
    technical_tags = Column(Text, default="[]")  # JSON array string
    scope = Column(String(50), nullable=True)  # BACKEND, FRONTEND, etc.
    progress_indicator = Column(String(50), nullable=True)  # NEW_FEATURE, BUG_FIX, etc.
    processing_status = Column(String(50), default="PENDING")  # PENDING, PROCESSED, FAILED
    author_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    error_message = Column(Text, nullable=True)
    processed_at = Column(DateTime, nullable=True)

    repository = relationship("Repository", back_populates="commits")
    author = relationship("User", foreign_keys=[author_user_id])
    reconciliations = relationship("Reconciliation", back_populates="commit", cascade="all, delete-orphan")

    __table_args__ = (
        Index("idx_commits_repo", "repo_id"),
        Index("idx_commits_author", "author_email"),
        Index("idx_commits_processing", "processing_status"),
    )

