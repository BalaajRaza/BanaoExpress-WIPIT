from datetime import datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel, ConfigDict


class JobResponse(BaseModel):
    id: str
    job_type: str
    project_id: Optional[str] = None
    dedupe_key: Optional[str] = None
    status: str
    progress: float
    progress_message: Optional[str] = None
    result: Optional[str] = None
    error: Optional[str] = None
    attempts: int
    created_at: datetime
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class JobAcceptedResponse(BaseModel):
    job_id: str
    status: str = "QUEUED"
    message: str = "Job accepted for background execution"
