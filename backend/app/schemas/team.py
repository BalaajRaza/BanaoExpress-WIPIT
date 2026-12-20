from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


class SkillItem(BaseModel):
    id: str
    name: str
    category: str
    proficiency: int = 1
    source: str = "MANUAL"
    confirmed: bool = True

    model_config = ConfigDict(from_attributes=True)


class SkillCreate(BaseModel):
    name: str = Field(..., min_length=1)
    category: str = "LANGUAGE"
    proficiency: int = Field(default=1, ge=1, le=4)
    source: str = "MANUAL"
    confirmed: bool = True


class UserProfileUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    title: Optional[str] = None
    seniority: Optional[str] = None  # JUNIOR, MID, SENIOR, LEAD
    years_experience: Optional[int] = None
    timezone: Optional[str] = None
    notes: Optional[str] = None


class UserProfileResponse(BaseModel):
    id: str
    name: str
    email: str
    role: str
    title: Optional[str] = None
    seniority: Optional[str] = None
    years_experience: Optional[int] = None
    timezone: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    identities: List[str] = []
    skills: List[SkillItem] = []
    domains: List[str] = []
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ModuleOwnershipItem(BaseModel):
    project_id: str
    user_id: str
    user_name: Optional[str] = None
    path_prefix: str
    share: float
    commits_count: int
    lines_changed: int

    model_config = ConfigDict(from_attributes=True)


class MemberWorkloadItem(BaseModel):
    user_id: str
    name: str
    email: str
    role: str
    project_role: str
    seniority: Optional[str] = None
    allocation_pct: int
    capacity_pts_per_week: Optional[int] = None
    open_tasks_count: int
    open_points: int
    effective_capacity: Optional[int] = None
    load_pct: Optional[int] = None
    is_overloaded: bool = False
    inferred_skills: List[str] = []


class ProjectWorkloadResponse(BaseModel):
    project_id: str
    total_open_tasks: int
    total_open_points: int
    members: List[MemberWorkloadItem]
    overloaded_members_count: int
    suggested_rebalances_available: bool
