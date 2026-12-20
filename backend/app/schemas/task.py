from app.core.task_status import STATUS_PATTERN, normalize as normalize_status
from datetime import date, datetime
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict, field_validator


class TaskBase(BaseModel):
    title: str = Field(..., max_length=500)
    description: Optional[str] = None
    acceptance_criteria: List[str] = Field(default_factory=list)
    status: str = Field(default="TO_DO", pattern=STATUS_PATTERN)
    assigned_to: Optional[str] = None
    priority: str = Field(default="MEDIUM", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    sort_order: int = 0
    project_id: Optional[str] = None
    blocked_by: List[str] = Field(default_factory=list)
    blocks: List[str] = Field(default_factory=list)

    @field_validator("status", mode="before")
    @classmethod
    def _three_statuses(cls, v):
        return normalize_status(v)


class TaskCreate(TaskBase):
    repo_id: Optional[str] = None


class TaskUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    acceptance_criteria: Optional[List[str]] = None
    status: Optional[str] = Field(None, pattern=STATUS_PATTERN)
    assigned_to: Optional[str] = None
    priority: Optional[str] = Field(None, pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    sort_order: Optional[int] = None
    project_id: Optional[str] = None
    repo_id: Optional[str] = None
    blocked_by: Optional[List[str]] = None
    blocks: Optional[List[str]] = None
    phase_id: Optional[str] = None
    estimate_days: Optional[float] = None
    planned_start: Optional[date] = None
    planned_end: Optional[date] = None

    @field_validator("status", mode="before")
    @classmethod
    def _three_statuses(cls, v):
        return normalize_status(v)


class TaskStatusUpdate(BaseModel):
    status: str = Field(..., pattern=STATUS_PATTERN)
    reason: Optional[str] = "Manual PM override"

    @field_validator("status", mode="before")
    @classmethod
    def _three_statuses(cls, v):
        return normalize_status(v)


class TaskResponse(TaskBase):
    id: str
    key: Optional[str] = None  # e.g. "PAY-12"; mention it in a commit or branch name to link work explicitly
    repo_id: Optional[str] = None
    phase_id: Optional[str] = None
    feature_id: Optional[str] = None
    estimate_days: Optional[float] = None
    steps: List[str] = Field(default_factory=list)
    planned_start: Optional[date] = None
    planned_end: Optional[date] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
