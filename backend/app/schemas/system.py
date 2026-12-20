from typing import List, Optional, Dict, Any
from pydantic import BaseModel


class SystemReadinessResponse(BaseModel):
    ready: bool
    git_installed: bool
    git_version: Optional[str] = None
    ollama_connected: bool
    chat_model: str
    chat_model_present: bool
    embed_model: str
    embed_model_present: bool
    installed_models: List[str] = []
    database_revision: str
    issues: List[str] = []
