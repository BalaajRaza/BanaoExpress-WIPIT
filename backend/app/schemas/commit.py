from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict


class CommitResponse(BaseModel):
    sha: str
    repo_id: str
    author_name: str
    author_email: str
    message: str
    branch: str
    committed_at: datetime
    diff_summary: Optional[str] = None
    technical_tags: List[str] = []
    scope: Optional[str] = None
    progress_indicator: Optional[str] = None
    processing_status: str
    error_message: Optional[str] = None
    processed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)
