"""
Teams, invitations and notifications.

A project has teams (one per role, plus the PM/PO team that manages the project). People can be in more than
one team. Nobody is added to a team directly: they are invited, and join when they accept. `project_members`
stays as the flat list of everyone in a project (kept in sync with team membership) because assignment,
reconciliation and the board read from it.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import backref, relationship
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Index, String, Text, UniqueConstraint

from app.database import Base
from app.models.types import JSONText


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


TEAM_ROLES = ("PM", "BACKEND", "FRONTEND", "FULLSTACK", "DEVOPS", "QA", "DESIGN")
DEFAULT_TEAM_NAMES = {
    "PM": "PM / PO", "BACKEND": "Backend", "FRONTEND": "Frontend", "FULLSTACK": "Full-stack",
    "DEVOPS": "DevOps", "QA": "Testing", "DESIGN": "Design",
}


class Team(Base):
    __tablename__ = "teams"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    role = Column(String(20), nullable=False, default="FULLSTACK")   # one of TEAM_ROLES; PM = manages the project
    created_at = Column(DateTime, default=_now)


class TeamMember(Base):
    __tablename__ = "team_members"

    team_id = Column(String(36), ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    added_by = Column(String(36), nullable=True)
    joined_at = Column(DateTime, default=_now)


class Invitation(Base):
    __tablename__ = "invitations"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True)
    team_id = Column(String(36), ForeignKey("teams.id", ondelete="CASCADE"), nullable=False)
    # Null for someone invited by email who has no account yet; filled in when they sign up with that email.
    invitee_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    invitee_email = Column(String(255), nullable=True, index=True)
    invited_by = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    message = Column(Text, nullable=True)
    status = Column(String(12), default="PENDING")           # PENDING | ACCEPTED | REJECTED | CANCELLED
    preferred_team_id = Column(String(36), nullable=True)    # set by the invitee when declining
    response_note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=_now)
    responded_at = Column(DateTime, nullable=True)


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String(36), primary_key=True, default=_uuid)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind = Column(String(32), nullable=False)
    title = Column(String(300), nullable=False)
    body = Column(Text, nullable=True)
    project_id = Column(String(36), nullable=True)
    data = Column(JSONText(empty={}), default=dict)          # e.g. {"invitation_id": ..., "task_id": ...}
    dedupe_key = Column(String(200), nullable=True)
    read_at = Column(DateTime, nullable=True)
    resolved = Column(Boolean, default=False)                # an invite that was answered, a review that was done
    created_at = Column(DateTime, default=_now)

    __table_args__ = (
        Index("ix_notifications_user_created", "user_id", "created_at"),
        UniqueConstraint("user_id", "dedupe_key", name="uq_notifications_user_dedupe"),
    )


class GithubAccount(Base):
    """A GitHub account a user proved they own by signing in with GitHub. No token is kept."""
    __tablename__ = "github_accounts"

    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    github_id = Column(String(20), nullable=False, unique=True)
    login = Column(String(100), nullable=False, unique=True)   # lower-case
    name = Column(String(255), nullable=True)
    avatar_url = Column(String(500), nullable=True)
    connected_at = Column(DateTime, default=_now)

    user = relationship("User", backref=backref("github_account", uselist=False, cascade="all, delete-orphan"))


class IgnoredAuthor(Base):
    """A commit author a PM decided isn't a teammate (bots, one-off contributors). Per project."""
    __tablename__ = "ignored_authors"

    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    email = Column(String(255), primary_key=True)              # lower-case
    created_at = Column(DateTime, default=_now)
