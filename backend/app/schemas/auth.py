from typing import Optional
from pydantic import BaseModel, Field
from app.core.roles import ROLE_PATTERN
from app.schemas.user import UserResponse


class SignupRequest(BaseModel):
    email: str = Field(..., max_length=255, description="User email address")
    password: str = Field(..., min_length=4, max_length=128, description="Plaintext password")
    name: Optional[str] = Field(None, max_length=255, description="Full name or display name")
    turnstile_token: Optional[str] = Field(None, max_length=4096, description="Cloudflare Turnstile response token")


class VerifyEmailRequest(BaseModel):
    email: str = Field(..., max_length=255)
    code: str = Field(..., min_length=6, max_length=12)
    # The password typed on this device. It becomes the account's password only together with the code, so whoever
    # owns the inbox decides it (an earlier, unconfirmed sign-up by someone else can't leave theirs behind).
    password: str = Field(..., min_length=8, max_length=200)


class ResendCodeRequest(BaseModel):
    email: str = Field(..., max_length=255)


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=255, description="User email address")
    password: str = Field(..., min_length=1, description="Plaintext password")
    turnstile_token: Optional[str] = Field(None, max_length=4096)


class SocialMockRequest(BaseModel):
    provider: str = Field(..., description="OAuth provider: google, apple, or github")
    mock_email: Optional[str] = Field(None, description="Optional custom mock email")
    mock_name: Optional[str] = Field(None, description="Optional custom mock name")


class OnboardingRequest(BaseModel):
    name: Optional[str] = Field(None, max_length=255, description="User's preferred display name")
    company_name: Optional[str] = Field(None, max_length=255, description="Company or organization name")
    role: Optional[str] = Field(None, max_length=100, description="Selected job role")


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ProfileUpdateRequest(BaseModel):
    """Fields a signed-in user may change about themselves. Omitted fields are left unchanged."""
    name: Optional[str] = Field(None, max_length=255)
    company_name: Optional[str] = Field(None, max_length=255)
    role: Optional[str] = Field(None, pattern=ROLE_PATTERN)


class PasswordChangeRequest(BaseModel):
    current_password: Optional[str] = Field(None, max_length=128, description="Required when a password is already set")
    new_password: str = Field(..., min_length=4, max_length=128)


class GithubStartRequest(BaseModel):
    redirect_uri: str = Field(..., max_length=300, description="Where GitHub sends the person back (WIPit's own page)")
    connect: bool = Field(False, description="True when a signed-in user is connecting GitHub to their account")


class SupabaseStartRequest(BaseModel):
    provider: str = Field(..., pattern="^(github|google)$")
    redirect_uri: str = Field(..., max_length=300, description="WIPit's /auth/supabase/callback page")
    code_challenge: str = Field(..., min_length=43, max_length=128, description="base64url SHA-256 of the verifier")
    connect: bool = Field(False, description="True when a signed-in user is connecting the account to theirs")


class SupabaseCallbackRequest(BaseModel):
    provider: str = Field(..., pattern="^(github|google)$")
    code: str = Field(..., max_length=500)
    code_verifier: str = Field(..., min_length=43, max_length=128)
    redirect_uri: str = Field(..., max_length=300)
    connect: bool = False


class GithubLinkRequest(BaseModel):
    link_token: str = Field(..., max_length=4000)
    password: str = Field(..., min_length=1, max_length=128)


class GithubCallbackRequest(BaseModel):
    code: str = Field(..., max_length=200)
    state: str = Field(..., max_length=2000)
    redirect_uri: str = Field(..., max_length=300)
