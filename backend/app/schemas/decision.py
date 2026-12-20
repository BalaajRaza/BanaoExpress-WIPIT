from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class DecisionResponse(BaseModel):
    id: str
    project_id: Optional[str] = None
    draft_id: Optional[str] = None
    kind: str
    subject_type: Optional[str] = None
    subject_id: Optional[str] = None
    inputs: Dict[str, Any] = Field(default_factory=dict)
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    signals: List[Dict[str, Any]] = Field(default_factory=list)
    output: Dict[str, Any] = Field(default_factory=dict)
    alternatives: List[Dict[str, Any]] = Field(default_factory=list)
    confidence: Optional[float] = None
    confidence_method: Optional[str] = None
    calibration: Optional[Dict[str, Any]] = None
    engine: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    prompt_id: Optional[str] = None
    prompt_version: Optional[str] = None
    data_egress: bool = False
    status: str
    human_actor: Optional[str] = None
    human_note: Optional[str] = None
    created_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None

    # Convenience for the UI: the reconciliation this decision belongs to (COMMIT_MATCH)
    reconciliation_id: Optional[str] = None
    subject_label: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class DecisionResolveRequest(BaseModel):
    action: str = Field(..., pattern="^(ACCEPT|EDIT|REJECT|UNDO)$")
    note: Optional[str] = None
    actor: Optional[str] = None
    edited_output: Optional[Dict[str, Any]] = None
