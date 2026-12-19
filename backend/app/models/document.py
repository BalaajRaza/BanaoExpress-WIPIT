import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base
from app.models.types import JSONText


class Document(Base):
    """
    An ingested requirements source (improve02 §5.1). Scoped to a project, or to an onboarding
    draft before the project exists (re-parented on launch).
    """

    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True)
    draft_id = Column(String(36), nullable=True)

    filename = Column(String(255), nullable=True)
    source_kind = Column(String(20), default="UPLOAD")        # UPLOAD | PASTE
    mime_detected = Column(String(120), nullable=True)
    detected_label = Column(String(120), nullable=True)
    size_bytes = Column(Integer, default=0)
    sha256 = Column(String(64), nullable=True)

    # RECEIVED | REJECTED | PROCESSING | NEEDS_CONFIRMATION | ACCEPTED | FAILED
    status = Column(String(30), default="RECEIVED")
    classification = Column(String(20), nullable=True)        # REQUIREMENTS | PARTIAL | NOT_A_SPEC | UNKNOWN
    category = Column(String(30), nullable=True)
    use_as = Column(String(20), default="REQUIREMENTS")       # REQUIREMENTS | CONTEXT (PM choice)
    rejection_code = Column(String(40), nullable=True)
    rejection_message = Column(Text, nullable=True)
    stats = Column(JSONText(empty={}), default=dict)
    injection_flags = Column(JSONText(empty=[]), default=list)
    decision_id = Column(String(36), ForeignKey("ai_decisions.id", ondelete="SET NULL"), nullable=True)
    job_id = Column(String(36), nullable=True)
    error = Column(Text, nullable=True)

    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc),
                        onupdate=lambda: datetime.now(timezone.utc))

    sections = relationship("DocumentSection", back_populates="document", cascade="all, delete-orphan",
                            order_by="DocumentSection.ordinal")

    __table_args__ = (
        Index("ix_documents_project", "project_id"),
        Index("ix_documents_draft", "draft_id"),
        Index("ix_documents_sha", "sha256"),
    )


class DocumentSection(Base):
    __tablename__ = "document_sections"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    document_id = Column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    ordinal = Column(Integer, nullable=False)
    heading = Column(String(255), nullable=True)
    page_start = Column(Integer, nullable=True)
    page_end = Column(Integer, nullable=True)
    text = Column(Text, nullable=False)
    char_count = Column(Integer, default=0)
    role = Column(String(20), default="REQUIREMENTS")          # REQUIREMENTS | CONTEXT | NON_REQUIREMENT
    included = Column(Boolean, default=True)

    document = relationship("Document", back_populates="sections")

    __table_args__ = (Index("ix_document_sections_doc", "document_id", "ordinal"),)
