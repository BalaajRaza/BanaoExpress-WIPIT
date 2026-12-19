import uuid
from datetime import datetime, timezone
from sqlalchemy import Column, String, Integer, Float, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from app.database import Base


class Skill(Base):
    __tablename__ = "skills"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    name = Column(String(100), unique=True, nullable=False)
    category = Column(String(50), default="LANGUAGE", nullable=False)  # LANGUAGE, FRAMEWORK, DATABASE, DEVOPS, DOMAIN
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    user_skills = relationship("UserSkill", back_populates="skill", cascade="all, delete-orphan")


class UserSkill(Base):
    __tablename__ = "user_skills"

    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    skill_id = Column(String(36), ForeignKey("skills.id", ondelete="CASCADE"), primary_key=True)
    proficiency = Column(Integer, default=1, nullable=False)  # 1 (Beginner) to 4 (Expert)
    source = Column(String(20), default="MANUAL", nullable=False)  # MANUAL or INFERRED
    confirmed = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="skills")
    skill = relationship("Skill", back_populates="user_skills")


class UserDomain(Base):
    __tablename__ = "user_domains"

    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    domain = Column(String(100), primary_key=True)
    created_at = Column(DateTime, default=lambda: datetime.now(timezone.utc))

    user = relationship("User", back_populates="domains")


class MemberModuleOwnership(Base):
    __tablename__ = "member_module_ownership"

    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    path_prefix = Column(String(255), primary_key=True)
    share = Column(Float, default=0.0, nullable=False)
    commits_count = Column(Integer, default=0, nullable=False)
    lines_changed = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    project = relationship("Project")
    user = relationship("User")
