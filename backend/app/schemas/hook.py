from typing import Optional
from pydantic import BaseModel, Field


class HookCommitPayload(BaseModel):
    commit_sha: str = Field(..., min_length=4, max_length=40)
    repo_path: str = Field(...)
    author_email: Optional[str] = None
    branch: Optional[str] = None

