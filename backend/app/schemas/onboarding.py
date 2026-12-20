from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict


class OnboardingRosterMember(BaseModel):
    name: str = Field(..., min_length=1)
    email: str = Field(..., min_length=3)
    role: str = "FULLSTACK"
    git_alias: Optional[str] = None
    # Other commit emails grouped as the same person during onboarding (D11)
    extra_emails: List[str] = Field(default_factory=list)
    allocation_pct: int = 100


class OnboardingTaskItem(BaseModel):
    title: str = Field(..., min_length=1)
    description: Optional[str] = None
    priority: str = "MEDIUM"
    target_role: Optional[str] = None
    assigned_to_email: Optional[str] = None
    acceptance_criteria: List[str] = Field(default_factory=list)


class OnboardingDraftCreate(BaseModel):
    current_step: int = 1
    data: Dict[str, Any] = Field(default_factory=dict)


class OnboardingDraftUpdate(BaseModel):
    current_step: Optional[int] = None
    data: Optional[Dict[str, Any]] = None


class OnboardingDraftResponse(BaseModel):
    id: str
    current_step: int
    data: Dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OnboardingLaunchRequest(BaseModel):
    draft_id: Optional[str] = None
    basics: Dict[str, Any]  # name, description, archetype
    codebase: Optional[Dict[str, Any]] = None  # path_or_url, is_remote, tracked_branches, init_if_missing, install_hook
    roster: List[OnboardingRosterMember] = Field(default_factory=list)
    backlog: List[OnboardingTaskItem] = Field(default_factory=list)
    automation: Optional[Dict[str, Any]] = None  # preset, overrides


class OnboardingLaunchResponse(BaseModel):
    project_id: str
    name: str
    warnings: List[str] = []
    job_ids: List[str] = []
    message: str = "Project onboarded successfully"
