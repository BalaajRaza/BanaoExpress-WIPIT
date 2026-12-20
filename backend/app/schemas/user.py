from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, Field, ConfigDict

from app.core.roles import ROLE_PATTERN


class UserBase(BaseModel):
    name: str = Field(..., max_length=255)
    email: str = Field(..., max_length=255)
    role: str = Field(..., pattern=ROLE_PATTERN)
    git_usernames: List[str] = Field(default_factory=list)


class UserCreate(UserBase):
    pass


class UserUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = Field(None, pattern=ROLE_PATTERN)
    git_usernames: Optional[List[str]] = None
    is_active: Optional[bool] = None


class UserResponse(UserBase):
    id: str
    is_active: bool
    created_at: datetime
    company_name: Optional[str] = None
    onboarding_completed: Optional[bool] = False
    github_login: Optional[str] = None
    github_avatar: Optional[str] = None
    identities: List["GitIdentityResponse"] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class GitIdentityCreate(BaseModel):
    identity_type: str = Field(..., pattern="^(EMAIL|USERNAME|NAME)$")
    identity_value: str = Field(..., max_length=255)
    is_primary: bool = False


class GitIdentityResponse(BaseModel):
    id: str
    user_id: str
    identity_type: str
    identity_value: str
    is_primary: bool
    source: Optional[str] = "AUTO"

    model_config = ConfigDict(from_attributes=True)


class UserMergeRequest(BaseModel):
    source_user_id: str
    target_user_id: str
