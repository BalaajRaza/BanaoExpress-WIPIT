import pytest
from datetime import timedelta
from fastapi import HTTPException
from sqlalchemy.orm import Session
from app.core.security import (
    hash_password,
    verify_password,
    create_access_token,
    decode_access_token,
)
from app.models.user import User
from app.schemas.auth import (
    SignupRequest,
    LoginRequest,
    SocialMockRequest,
    OnboardingRequest,
)
from app.api.auth import (
    signup,
    login,
    social_mock_login,
    get_me,
    complete_onboarding,
)


def test_crypto_security_unit():
    """Verify core security utilities: password hashing and PyJWT token lifecycle."""
    plain = "SecureP@ssw0rd2026!"
    hashed = hash_password(plain)

    assert hashed.startswith("$2b$") or hashed.startswith("$2a$") or hashed.startswith("pbkdf2:sha256:")
    assert hashed != plain
    assert verify_password(plain, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False
    assert verify_password("", hashed) is False
    assert verify_password(plain, None) is False

    # JWT generation & decoding
    claims = {"sub": "user-uuid-1234", "email": "test@example.com"}
    token = create_access_token(claims, expires_delta=timedelta(hours=1))
    assert isinstance(token, str)

    payload = decode_access_token(token)
    assert payload is not None
    assert payload["sub"] == "user-uuid-1234"
    assert payload["email"] == "test@example.com"
    assert "exp" in payload

    # Expired token decode returns None
    expired_token = create_access_token(claims, expires_delta=timedelta(seconds=-10))
    assert decode_access_token(expired_token) is None
    assert decode_access_token("invalid.jwt.token") is None


def test_signup_creates_user_and_token(db_session: Session):
    """Test manual email/password registration endpoint."""
    req = SignupRequest(
        email="engineer@wipit.dev",
        password="MySuperSecretPassword123!",
        name="Jane Engineer"
    )
    res = signup(req, db=db_session)
    assert res.access_token is not None
    assert res.token_type == "bearer"
    assert res.user.email == "engineer@wipit.dev"
    assert res.user.name == "Jane Engineer"
    assert res.user.role == "FULLSTACK"
    assert res.user.onboarding_completed is False
    assert res.user.company_name is None

    # Verify database persistence & password hashing
    db_user = db_session.query(User).filter(User.email == "engineer@wipit.dev").first()
    assert db_user is not None
    assert db_user.hashed_password is not None
    assert verify_password("MySuperSecretPassword123!", db_user.hashed_password) is True


def test_signup_duplicate_email_fails(db_session: Session):
    """Test that registering an existing email returns 400 Bad Request."""
    req = SignupRequest(
        email="duplicate@wipit.dev",
        password="ValidPassword123!"
    )
    signup(req, db=db_session)

    with pytest.raises(HTTPException) as exc_info:
        signup(req, db=db_session)
    assert exc_info.value.status_code == 400
    assert "already exists" in exc_info.value.detail


def test_login_success_and_failure(db_session: Session):
    """Test login with valid and invalid credentials."""
    signup_req = SignupRequest(
        email="authuser@wipit.dev",
        password="Password12345!",
        name="Auth User"
    )
    signup(signup_req, db=db_session)

    # Login with valid credentials
    login_req = LoginRequest(
        email="authuser@wipit.dev",
        password="Password12345!"
    )
    res = login(login_req, db=db_session)
    assert res.access_token is not None
    assert res.user.email == "authuser@wipit.dev"

    # Login with invalid password
    bad_req = LoginRequest(
        email="authuser@wipit.dev",
        password="WrongPassword!"
    )
    with pytest.raises(HTTPException) as exc_bad:
        login(bad_req, db=db_session)
    assert exc_bad.value.status_code == 401

    # Login with non-existent email
    missing_req = LoginRequest(
        email="nobody@wipit.dev",
        password="Password12345!"
    )
    with pytest.raises(HTTPException) as exc_missing:
        login(missing_req, db=db_session)
    assert exc_missing.value.status_code == 401


def test_social_mock_login_providers(db_session: Session):
    """Test mock social authentication for Google, Apple, and GitHub."""
    for provider in ["google", "apple", "github"]:
        req = SocialMockRequest(
            provider=provider,
            mock_email=f"{provider}.tester@example.com",
            mock_name=f"{provider.capitalize()} Tester"
        )
        res = social_mock_login(req=req, db=db_session)
        assert res.access_token is not None
        assert res.user.email == f"{provider}.tester@example.com"
        assert res.user.name == f"{provider.capitalize()} Tester"


def test_auth_me_endpoint(db_session: Session):
    """Verify get_me returns the profile of the authenticated user."""
    signup_req = SignupRequest(
        email="me_user@wipit.dev",
        password="PasswordMe123!",
        name="Me User"
    )
    signup(signup_req, db=db_session)
    db_user = db_session.query(User).filter(User.email == "me_user@wipit.dev").first()

    me_res = get_me(current_user=db_user)
    assert me_res.email == "me_user@wipit.dev"
    assert me_res.name == "Me User"


def test_onboarding_persistence_and_role_normalization(db_session: Session):
    """Test onboarding card persistence: Name, Company Name, and Role normalization."""
    # 1. Sign up new user
    signup_req = SignupRequest(
        email="onboarding_lead@wipit.dev",
        password="LeadPassword123!"
    )
    signup_res = signup(signup_req, db=db_session)
    user_id = signup_res.user.id
    db_user = db_session.query(User).filter(User.id == user_id).first()
    assert db_user.onboarding_completed is False

    # 2. Complete onboarding with friendly role "Frontend Eng"
    onboarding_req = OnboardingRequest(
        name="Sarah Connor",
        company_name="Cyberdyne Systems",
        role="Frontend Eng"
    )
    updated_user = complete_onboarding(
        req=onboarding_req,
        current_user=db_user,
        db=db_session
    )

    assert updated_user.name == "Sarah Connor"
    assert updated_user.company_name == "Cyberdyne Systems"
    assert updated_user.role == "FRONTEND"  # Normalized to valid DB role
    assert updated_user.onboarding_completed is True

    # 3. Direct DB session check
    db_user_refreshed = db_session.query(User).filter(User.id == user_id).first()
    assert db_user_refreshed.name == "Sarah Connor"
    assert db_user_refreshed.company_name == "Cyberdyne Systems"
    assert db_user_refreshed.role == "FRONTEND"
    assert db_user_refreshed.onboarding_completed is True
