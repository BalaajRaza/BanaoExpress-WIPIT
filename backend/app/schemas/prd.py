from app.core.task_status import STATUS_PATTERN, normalize as normalize_status
from typing import List, Optional
from pydantic import BaseModel, Field, field_validator


class PRDTaskProposal(BaseModel):
    temp_id: str
    title: str = Field(..., max_length=500)
    description: Optional[str] = None
    priority: str = Field(default="MEDIUM", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    target_role: str = Field(default="FULLSTACK", pattern="^(PM|FRONTEND|BACKEND|FULLSTACK|DEVOPS|QA|DESIGN)$")
    assigned_to: Optional[str] = None
    assigned_user_name: Optional[str] = None
    # Why this person was suggested (factor breakdown + alternatives). Explainability receipt.
    assignment_receipt: Optional[str] = None
    assignment_score: Optional[float] = None
    acceptance_criteria: List[str] = Field(default_factory=list)
    is_selected: bool = True
    module: Optional[str] = None


class PRDParseResponse(BaseModel):
    project_name: str
    project_summary: str
    detected_modules: List[str] = Field(default_factory=list)
    tasks: List[PRDTaskProposal] = Field(default_factory=list)


class PRDCommitTaskItem(BaseModel):
    title: str = Field(..., max_length=500)
    description: Optional[str] = None
    priority: str = Field(default="MEDIUM", pattern="^(LOW|MEDIUM|HIGH|CRITICAL)$")
    assigned_to: Optional[str] = None
    acceptance_criteria: List[str] = Field(default_factory=list)
    status: str = Field(default="TO_DO", pattern=STATUS_PATTERN)
    project_id: Optional[str] = None

    @field_validator("status", mode="before")
    @classmethod
    def _three_statuses(cls, v):
        return normalize_status(v)


class PRDCommitRequest(BaseModel):
    repo_id: str
    project_id: Optional[str] = None
    tasks: List[PRDCommitTaskItem] = Field(default_factory=list)


class PRDCommitResponse(BaseModel):
    created_tasks_count: int
    task_ids: List[str] = Field(default_factory=list)
    message: str
