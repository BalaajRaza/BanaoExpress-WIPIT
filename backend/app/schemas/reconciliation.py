from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field, ConfigDict


class ReconciliationResponse(BaseModel):
    id: str
    task_id: str
    commit_sha: str
    previous_status: str
    new_status: str
    confidence_score: float
    stage1_score: Optional[float] = 0.0
    reasoning: str
    is_auto_applied: bool
    is_approved: Optional[bool] = None
    reviewed_by: Optional[str] = None
    review_comment: Optional[str] = None
    evidence: Optional[dict] = None
    decision_id: Optional[str] = None
    created_at: datetime
    reviewed_at: Optional[datetime] = None

    # Enriched fields for UI
    task_title: Optional[str] = None
    commit_message: Optional[str] = None
    commit_author: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class ReconciliationReviewRequest(BaseModel):
    action: str = Field(..., pattern="^(APPROVE|REJECT|OVERRIDE)$")
    reviewed_by: Optional[str] = None
    new_task_id: Optional[str] = None  # For OVERRIDE action
    comment: Optional[str] = None
