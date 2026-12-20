import json
from datetime import datetime
from typing import Optional, Dict, Any, List
from pydantic import BaseModel, Field, ConfigDict, field_validator


class ProjectBase(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    archetype: str = Field(default="CUSTOM", pattern="^(FINTECH|SAAS|MOBILE|API|CUSTOM)$")
    repo_id: Optional[str] = None
    default_branch: str = "main"
    settings: Optional[Dict[str, Any]] = Field(default_factory=dict)


class ProjectCreate(ProjectBase):
    pass


class ProjectUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    archetype: Optional[str] = Field(None, pattern="^(FINTECH|SAAS|MOBILE|API|CUSTOM)$")
    repo_id: Optional[str] = None
    default_branch: Optional[str] = None
    settings: Optional[Dict[str, Any]] = None


class ProjectSettingsUpdate(BaseModel):
    automation_preset: Optional[str] = Field(None, pattern="^(MANUAL|CONSERVATIVE|BALANCED|AUTONOMOUS|manual|conservative|balanced|autonomous)$")
    auto_transition_threshold: Optional[float] = Field(None, ge=0.0, le=1.0)
    review_flag_threshold: Optional[float] = Field(None, ge=0.0, le=1.0)
    author_affinity_boost: Optional[float] = Field(None, ge=0.0, le=1.0)
    auto_transition_enabled: Optional[bool] = None
    tracked_branches: Optional[list[str]] = None
    observer_mode: Optional[str] = Field(None, pattern="^(hook|poll|watch|both)$")
    trust_level: Optional[str] = Field(None, pattern="^(SHADOW|ASSISTED|AUTONOMOUS)$")
    cloud_documents_allowed: Optional[bool] = None
    cloud_commits_allowed: Optional[bool] = None
    custom_overrides: Optional[Dict[str, Any]] = Field(default_factory=dict)


class ProjectScaffoldRequest(BaseModel):
    archetype: str = Field(default="CUSTOM", pattern="^(FINTECH|SAAS|MOBILE|API|CUSTOM)$")
    intent: str = Field(..., min_length=3)
    project_name: Optional[str] = None


class ProjectResponse(BaseModel):
    id: str
    name: str
    description: Optional[str] = None
    archetype: str
    repo_id: Optional[str] = None
    default_branch: str
    settings: Dict[str, Any] = Field(default_factory=dict)
    repo_name: Optional[str] = None
    repo_path: Optional[str] = None
    tasks_count: int = 0
    tasks_done_count: int = 0
    tasks_in_progress_count: int = 0
    owner_id: Optional[str] = None
    owner_name: Optional[str] = None
    access: Optional[str] = None          # OWNER | MANAGER | MEMBER for the signed-in user
    my_open_tasks: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProjectRepoLinkRequest(BaseModel):
    repo_id: str
    is_primary: bool = False
    tracked_branches: List[str] = Field(default_factory=list)


class ProjectRepoUpdateRequest(BaseModel):
    is_primary: Optional[bool] = None
    tracked_branches: Optional[List[str]] = None


class ProjectRepoResponse(BaseModel):
    repo_id: str
    repo_name: str
    repo_path: str
    default_branch: str
    is_primary: bool
    tracked_branches: List[str] = Field(default_factory=list)
    hook_installed: bool
    hook_verified_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ProjectMemberAddRequest(BaseModel):
    user_id: Optional[str] = None
    email: Optional[str] = None
    name: Optional[str] = None
    project_role: str = Field(default="FULLSTACK", pattern="^(PM|FRONTEND|BACKEND|FULLSTACK|DEVOPS|QA|DESIGN)$")
    allocation_pct: int = Field(default=100, ge=0, le=100)
    capacity_pts_per_week: Optional[int] = Field(None, ge=0, le=200)


class ProjectMemberUpdateRequest(BaseModel):
    project_role: Optional[str] = Field(None, pattern="^(PM|FRONTEND|BACKEND|FULLSTACK|DEVOPS|QA|DESIGN)$")
    allocation_pct: Optional[int] = Field(None, ge=0, le=100)
    capacity_pts_per_week: Optional[int] = Field(None, ge=0, le=200)


class ProjectMemberResponse(BaseModel):
    user_id: str
    name: str
    email: str
    global_role: str
    project_role: str
    allocation_pct: int
    capacity_pts_per_week: Optional[int] = None
    joined_at: datetime
    identities: List[Dict[str, Any]] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)
