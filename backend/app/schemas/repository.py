from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field, ConfigDict


class RepositoryBase(BaseModel):
    name: str = Field(..., max_length=255)
    local_path: str = Field(..., max_length=1024)
    default_branch: str = Field(default="main", max_length=100)


class RepositoryCreate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    local_path: Optional[str] = Field(None, max_length=1024)
    default_branch: str = Field(default="main", max_length=100)
    remote_url: Optional[str] = None
    # Read-only token for a private repository. Stored encrypted, never returned.
    access_token: Optional[str] = Field(None, max_length=500)
    # Explicit consent to run `git init` when local_path is a plain folder (D7). Never implied.
    init_if_missing: bool = False


class RepositoryUpdate(BaseModel):
    name: Optional[str] = None
    default_branch: Optional[str] = None
    is_active: Optional[bool] = None


class RepositoryResponse(RepositoryBase):
    id: str
    has_access_token: bool = False
    last_processed_sha: Optional[str] = None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RepositoryAuthor(BaseModel):
    name: str
    email: str


class RepositoryValidateRequest(BaseModel):
    path_or_url: str = Field(..., min_length=1)
    # For a private repository: a read-only access token. Used for this check only, not stored.
    access_token: Optional[str] = Field(None, max_length=500)


class RepositoryValidateResponse(BaseModel):
    valid: bool
    state: str = "OK"  # OK | EMPTY | NOT_A_REPO | NOT_FOUND | CLONE_FAILED | REMOTE_UNREACHABLE | AUTH_REQUIRED
    is_remote: bool = False
    resolved_path: Optional[str] = None
    name: Optional[str] = None
    default_branch: Optional[str] = "main"
    branches: List[str] = []
    commit_count: int = 0
    authors: List[RepositoryAuthor] = []
    detected_stack: List[str] = []
    detected_archetype: Optional[str] = None
    message: Optional[str] = None
    # Set when the URL had a token in it (https://<token>@host/...): the URL without it. The token was used for
    # the check; the client should keep it in the token field, not in the URL.
    clean_url: Optional[str] = None


class DirectoryItem(BaseModel):
    name: str
    path: str
    is_git_repo: bool = False


class QuickAccessItem(BaseModel):
    name: str
    path: str


class FileSystemBrowseResponse(BaseModel):
    current_path: str
    parent_path: Optional[str] = None
    quick_access: List[QuickAccessItem] = Field(default_factory=list)
    drives: List[str] = Field(default_factory=list)
    directories: List[DirectoryItem] = Field(default_factory=list)


class NativeBrowseResponse(BaseModel):
    selected_path: Optional[str] = None

