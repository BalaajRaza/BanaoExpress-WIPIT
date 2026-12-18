import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Boolean, DateTime, Text, ForeignKey
from sqlalchemy.orm import relationship
from app.database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(255), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    role = Column(String(50), nullable=False)  # PM, FRONTEND, BACKEND, FULLSTACK, DEVOPS
    hashed_password = Column(String(255), nullable=True)
    company_name = Column(String(255), nullable=True)
    onboarding_completed = Column(Boolean, default=False)
    git_usernames = Column(Text, default="[]")  # JSON array string
    is_active = Column(Boolean, default=True)
    # False only while a new email/password account waits for its one-time code (when the server sends email).
    email_verified = Column(Boolean, default=True, nullable=False, server_default="1")
    # The Google account (its `sub`) used to sign in through Supabase; one WIPit user per Google account.
    google_sub = Column(String(64), nullable=True, unique=True, index=True)   # unique index ix_users_google_sub
    title = Column(String(100), nullable=True)
    seniority = Column(String(20), nullable=True)  # JUNIOR, MID, SENIOR, LEAD
    years_experience = Column(Integer, nullable=True)
    timezone = Column(String(50), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    tasks = relationship("Task", back_populates="assignee")
    reconciliation_reviews = relationship("Reconciliation", back_populates="reviewer")
    git_identities = relationship("GitIdentity", back_populates="user", cascade="all, delete-orphan")
    project_memberships = relationship("ProjectMember", back_populates="user", cascade="all, delete-orphan")
    skills = relationship("UserSkill", back_populates="user", cascade="all, delete-orphan")
    domains = relationship("UserDomain", back_populates="user", cascade="all, delete-orphan")

    @property
    def identities(self):
        return self.git_identities



class EmailCode(Base):
    """A one-time code emailed to confirm an address. Only a hash is stored; it expires and allows few attempts."""
    __tablename__ = "email_codes"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose = Column(String(20), nullable=False, default="SIGNUP")
    code_hash = Column(String(128), nullable=False)
    attempts = Column(Integer, nullable=False, default=0)
    expires_at = Column(DateTime, nullable=False)
    consumed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))
