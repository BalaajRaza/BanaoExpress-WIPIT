"""
Planning v2 (docs/plan_planning_v2.md): understand -> timeline -> phases & features -> tasks -> schedule.

A ProjectPlan belongs to exactly one scope (an onboarding draft or a project), like requirements do.
When a draft becomes a project, the plan and everything under it are re-parented to the project.
"""
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, String, Text

from app.database import Base
from app.models.types import JSONText


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ProjectPlan(Base):
    __tablename__ = "project_plans"

    id = Column(String(36), primary_key=True, default=_uuid)
    project_id = Column(String(36), ForeignKey("projects.id", ondelete="CASCADE"), nullable=True, index=True)
    draft_id = Column(String(36), nullable=True, index=True)

    brief = Column(JSONText(empty={}), default=dict)            # what WIPit understood (PM-editable)
    brief_status = Column(String(12), default="EMPTY")         # EMPTY | PROPOSED | CONFIRMED
    brief_engine = Column(JSONText(empty={}), default=dict)    # {engine, provider, model}

    start_date = Column(Date, nullable=True)
    deadline = Column(Date, nullable=True)
    working_days = Column(String(7), default="1111100")        # Mon..Sun, 1 = working day
    hours_per_day = Column(Float, default=6.0)
    holidays = Column(JSONText(empty=[]), default=list)         # ["2026-12-25", ...]
    timeline_source = Column(String(12), default="NONE")       # NONE | DOCUMENT | PM
    timeline_confirmed = Column(Boolean, default=False)

    cloud_allowed = Column(Boolean, default=True)              # PM's choice in the Understand step
    features_engine = Column(JSONText(empty={}), default=dict)
    coverage_notes = Column(JSONText(empty=[]), default=list)   # sections no feature came from
    schedule = Column(JSONText(empty={}), default=dict)         # last scheduler summary (warnings, end date)

    created_at = Column(DateTime, default=_now)
    updated_at = Column(DateTime, default=_now, onupdate=_now)


class PlanPhase(Base):
    __tablename__ = "plan_phases"

    id = Column(String(36), primary_key=True, default=_uuid)
    plan_id = Column(String(36), ForeignKey("project_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id = Column(String(36), nullable=True, index=True)
    ordinal = Column(Integer, default=0)
    name = Column(String(200), nullable=False)
    goal = Column(Text, nullable=True)
    duration_days = Column(Integer, nullable=True)              # working days; PM- or document-set
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True)
    fixed_dates = Column(Boolean, default=False)                # dates came from the document / the PM
    source = Column(JSONText(empty={}), default=dict)           # {section_id, quote}
    created_at = Column(DateTime, default=_now)


class Feature(Base):
    __tablename__ = "features"

    id = Column(String(36), primary_key=True, default=_uuid)
    plan_id = Column(String(36), ForeignKey("project_plans.id", ondelete="CASCADE"), nullable=False, index=True)
    phase_id = Column(String(36), ForeignKey("plan_phases.id", ondelete="SET NULL"), nullable=True)
    project_id = Column(String(36), nullable=True, index=True)
    key = Column(String(20), nullable=False)                    # "F-3"
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    user_value = Column(Text, nullable=True)
    priority = Column(String(8), default="MUST")                # MUST | SHOULD | COULD
    quality_notes = Column(JSONText(empty=[]), default=list)    # technical constraints that apply to this feature
    sources = Column(JSONText(empty=[]), default=list)          # [{section_id, heading, quote, verification}]
    depends_on = Column(JSONText(empty=[]), default=list)       # feature ids
    status = Column(String(12), default="PROPOSED")             # PROPOSED | REMOVED
    task_status = Column(String(12), default="NONE")            # NONE | READY | FAILED
    task_error = Column(Text, nullable=True)                    # why WIPit could not break it down
    ordinal = Column(Integer, default=0)
    decision_id = Column(String(36), nullable=True)
    created_at = Column(DateTime, default=_now)
