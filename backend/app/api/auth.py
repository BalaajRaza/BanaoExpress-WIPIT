import logging
import os
import re
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.config import is_hosted
from app.core import mailer, turnstile
from app.services import email_verification
from app.services.collab_service import collab_service

from app.api.deps import get_current_user, get_db
from app.api.users import to_user_response
from app.core.roles import normalize_role
from app.core.security import create_access_token, hash_password, verify_password
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    LoginRequest,
    OnboardingRequest,
    PasswordChangeRequest,
    ProfileUpdateRequest,
    SignupRequest,
    SocialMockRequest,
    GithubStartRequest,
    GithubCallbackRequest,
    GithubLinkRequest,
    ResendCodeRequest,
    SupabaseCallbackRequest,
    SupabaseStartRequest,
    VerifyEmailRequest,
)
from app.schemas.user import UserResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = logging.getLogger("wipit.auth")


EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _session(user: User) -> AuthResponse:
    token = create_access_token(data={"sub": user.id, "email": user.email})
    return AuthResponse(access_token=token, token_type="bearer", user=to_user_response(user))


def _client_ip(request: Request) -> Optional[str]:
    # Behind Cloudflare/Render the visitor's address arrives in a header; uvicorn's --proxy-headers sets client.
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else None)


def _send_code_quietly(db: Session, user: User) -> dict:
    """Email a code. A cooldown means one is already on its way, which is fine. Returns what to tell the browser."""
    sent = True
    try:
        email_verification.send_code(db, user)
    except email_verification.VerificationError:
        pass
    except mailer.EmailError as e:
        sent = False
        logger.warning("Verification email failed: %s", e)
    return {
        "verification_required": True, "email": user.email, "code_sent": sent,
        "message": (f"We sent a 6-digit code to {user.email}." if sent else
                    "We couldn't send the code just now. Use 'Send a new code' in a minute."),
    }


@router.post("/signup", status_code=status.HTTP_201_CREATED,
             responses={202: {"description": "Account created; confirm the email with the code that was sent"}})
def signup(req: SignupRequest, db: Session = Depends(get_db), request: Request = None):
    """Register with email and password. With email set up on the server, the account must confirm its email with
    a one-time code before it gets a session (202 + verification_required); otherwise it signs in at once (201)."""
    problem = turnstile.verify(req.turnstile_token, _client_ip(request) if request is not None else None)
    if problem:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail={"code": "HUMAN_CHECK_FAILED", "message": problem})

    normalized_email = req.email.lower().strip()
    if not EMAIL_REGEX.match(normalized_email):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A valid email address is required."
        )

    if not req.password or len(req.password.strip()) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Use at least 8 characters for your password."
        )

    name = req.name.strip() if req.name and req.name.strip() else normalized_email.split("@")[0].replace(".", " ").title()
    existing_user = db.query(User).filter(User.email == normalized_email).first()
    if existing_user and existing_user.email_verified is False:
        # Signed up before but never entered the code: send a fresh one (older codes stop working). Nothing about
        # the account changes here; the password typed now is set by /verify-email together with the code, so a
        # stranger repeating this sign-up can't change the password of an account they can't confirm.
        return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=_send_code_quietly(db, existing_user))
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="An account with this email already exists. Sign in instead."
        )

    must_verify = email_verification.required()
    new_user = User(
        id=str(uuid.uuid4()),
        email=normalized_email,
        name=name,
        role="FULLSTACK",
        hashed_password=hash_password(req.password),
        company_name=None,
        onboarding_completed=False,
        git_usernames="[]",
        is_active=True,
        email_verified=not must_verify,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    if must_verify:
        return JSONResponse(status_code=status.HTTP_202_ACCEPTED, content=_send_code_quietly(db, new_user))
    # No code was asked for, so nothing proves this address is theirs: invitations sent to it are not handed over.
    # The PM can find this account and invite it directly instead.
    return _session(new_user)


@router.post("/verify-email", response_model=AuthResponse)
def verify_email(req: VerifyEmailRequest, db: Session = Depends(get_db)):
    """Confirm a new account's email with the code that was sent, and sign in."""
    user = db.query(User).filter(User.email == req.email.lower().strip()).first()
    if not user or not user.is_active:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail={"code": "INVALID_CODE", "message": "That code isn't right."})
    if user.email_verified:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail={"code": "ALREADY_VERIFIED", "message": "This email is already confirmed. Sign in."})
    try:
        email_verification.verify(db, user, req.code)
    except email_verification.VerificationError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail={"code": e.code, "message": str(e)})
    # The code proved this person owns the inbox: their password is the one that counts.
    user.hashed_password = hash_password(req.password)
    db.commit()
    collab_service.claim_email_invitations(db, user)
    return _session(user)


@router.post("/resend-code")
def resend_code(req: ResendCodeRequest, db: Session = Depends(get_db)):
    """Send a new code. The answer is the same whether or not the address has an account waiting for one."""
    user = db.query(User).filter(User.email == req.email.lower().strip()).first()
    if user and user.is_active and user.email_verified is False:
        try:
            email_verification.send_code(db, user)
        except email_verification.VerificationError as e:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                                detail={"code": e.code, "message": str(e), "retry_after": e.retry_after})
        except mailer.EmailError as e:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                                detail={"code": "EMAIL_FAILED", "message": str(e)})
    return {"sent": True, "message": f"If {req.email.strip()} is waiting for a code, a new one is on its way."}


@router.post("/login", response_model=AuthResponse)
def login(req: LoginRequest, db: Session = Depends(get_db), request: Request = None):
    """Authenticate an existing user with email and password. With Turnstile set up, the human check comes first,
    so bots can't guess passwords."""
    problem = turnstile.verify(req.turnstile_token, _client_ip(request) if request is not None else None)
    if problem:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail={"code": "HUMAN_CHECK_FAILED", "message": problem})
    normalized_email = req.email.lower().strip()
    if not normalized_email or not req.password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email and password are required."
        )

    user = db.query(User).filter(User.email == normalized_email).first()

    if not user or not user.hashed_password or not verify_password(req.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            headers={"WWW-Authenticate": "Bearer"}
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is deactivated."
        )

    if user.email_verified is False:
        if not email_verification.required():
            user.email_verified = True  # email was switched off on this server after they signed up
            db.commit()
        else:
            body = _send_code_quietly(db, user)
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                detail={**body, "code": "EMAIL_NOT_VERIFIED",
                                        "message": "Confirm your email first. " + body["message"]})

    return _session(user)


def mock_auth_allowed() -> bool:
    """The Google/Apple buttons are stand-ins that sign in as any email you type. Off unless explicitly enabled."""
    return os.environ.get("WIPIT_ALLOW_MOCK_AUTH") == "1" or os.environ.get("WIPIT_TESTING") == "1"


@router.get("/providers")
def auth_providers():
    """Which sign-in options this installation offers."""
    from app.core import github, supabase_auth
    return {"github": github.is_configured(), "mock": mock_auth_allowed(),
            # GitHub / Google through Supabase Auth, as switched on in the Supabase project
            "supabase": supabase_auth.enabled_providers(),
            "turnstile_site_key": turnstile.site_key() if turnstile.enabled() else None,
            "email_verification": email_verification.required(), "hosted": is_hosted()}


@router.api_route("/social-mock", methods=["GET", "POST"], response_model=AuthResponse)
def social_mock_login(
    req: Optional[SocialMockRequest] = None,
    provider: Optional[str] = None,
    mock_email: Optional[str] = None,
    mock_name: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Simulated/mock social authentication flow for Google, Apple, and GitHub.
    Accepts both POST (JSON body) and GET (query parameters) to support direct redirects.
    """
    if not mock_auth_allowed():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    prov = (req.provider if req else provider) or "google"
    prov = prov.lower().strip()
    if prov not in ("google", "apple", "github"):
        prov = "google"

    default_email = f"{prov}.user@wipit.dev"
    email_val = (req.mock_email if req else mock_email) or default_email
    email_val = email_val.lower().strip()

    default_name = f"{prov.capitalize()} User"
    name_val = (req.mock_name if req else mock_name) or default_name

    user = db.query(User).filter(User.email == email_val).first()
    if not user:
        user = User(
            id=str(uuid.uuid4()),
            email=email_val,
            name=name_val,
            role="FULLSTACK",
            hashed_password=None,  # Social logins don't require local password
            company_name=None,
            onboarding_completed=False,
            git_usernames="[]",
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    token = create_access_token(data={"sub": user.id, "email": user.email, "provider": prov})
    return AuthResponse(
        access_token=token,
        token_type="bearer",
        user=to_user_response(user)
    )


def _optional_user(request: Request, db: Session) -> Optional[User]:
    """The signed-in user, if any (these routes are open so a signed-out visitor can start GitHub sign-in)."""
    from app.core.security import decode_access_token
    header = (request.headers.get("authorization") or "").split()
    payload = decode_access_token(header[1]) if len(header) == 2 and header[0].lower() == "bearer" else None
    user = db.get(User, str(payload["sub"])) if payload and payload.get("sub") else None
    return user if user and user.is_active else None


@router.post("/github/start")
def github_start(req: GithubStartRequest, request: Request, db: Session = Depends(get_db)):
    from app.core import github
    if not github.redirect_uri_ok(req.redirect_uri):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That return address isn't allowed.")
    user = _optional_user(request, db) if req.connect else None
    if req.connect and not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to connect GitHub.")
    try:
        state = github.make_state(user.id if user else None)
        return {"url": github.authorize_url(state, req.redirect_uri), "state": state}
    except github.GithubError as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))


@router.post("/github/callback")
def github_callback(req: GithubCallbackRequest, request: Request, db: Session = Depends(get_db)):
    """Finish GitHub sign-in: link it to the signed-in user, or sign in / create an account."""
    from app.core import github
    from app.services import github_service
    if not github.redirect_uri_ok(req.redirect_uri):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That return address isn't allowed.")
    try:
        state = github.read_state(req.state)
        profile = github.fetch_profile(req.code, req.redirect_uri)
        if not profile.login or profile.github_id in ("", "None"):
            raise github.GithubError("GitHub didn't return an account.")
        if state.get("uid"):  # linking: only the same signed-in user may finish it
            user = _optional_user(request, db)
            if not user or user.id != state["uid"]:
                raise github.GithubError("Sign in as the same person who started this, then try again.")
            summary = github_service.link(db, user, profile)
            created = False
        else:
            user, created = github_service.sign_in_or_create(db, profile)
            summary = {"login": profile.login}
            db.commit()
    except github.GithubError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except github_service.PasswordRequired as e:
        db.rollback()
        # Not a dead end: the person can prove the account is theirs by entering its password (see /github/link).
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "code": "PASSWORD_REQUIRED", "message": str(e), "email": e.user.email,
            "link_token": github.make_link_token(e.user.id, e.profile)})
    except github_service.GithubLinkError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    db.refresh(user)
    token = create_access_token(data={"sub": user.id, "email": user.email, "provider": "github"})
    return {"access_token": token, "token_type": "bearer", "user": to_user_response(user).model_dump(mode="json"),
            "created": created, "summary": summary}


@router.post("/github/link")
def github_link_with_password(req: GithubLinkRequest, db: Session = Depends(get_db)):
    """Connect GitHub to an existing password account after the owner proves it with the password."""
    from app.core import github
    from app.services import github_service, social_auth
    google = social_auth.read_link_token(req.link_token)   # the same page finishes Google sign-in too
    if google:
        user = db.get(User, google[0])
        if not user or not user.is_active or not user.hashed_password or not verify_password(req.password, user.hashed_password):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="That password isn't right.")
        try:
            social_auth.link_google(db, user, google[1])
            db.commit()
        except social_auth.SocialLinkError as e:
            db.rollback()
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
        db.refresh(user)
        token = create_access_token(data={"sub": user.id, "email": user.email, "provider": "google"})
        return {"access_token": token, "token_type": "bearer", "user": to_user_response(user).model_dump(mode="json"),
                "created": False, "summary": {"provider": "google"}}
    try:
        user_id, profile = github.read_link_token(req.link_token)
    except github.GithubError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    user = db.get(User, user_id)
    if not user or not user.is_active or not user.hashed_password or not verify_password(req.password, user.hashed_password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="That password isn't right.")
    try:
        summary = github_service.link(db, user, profile)
    except github_service.GithubLinkError as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    db.refresh(user)
    token = create_access_token(data={"sub": user.id, "email": user.email, "provider": "github"})
    return {"access_token": token, "token_type": "bearer", "user": to_user_response(user).model_dump(mode="json"),
            "created": False, "summary": summary}


@router.post("/supabase/start")
def supabase_start(req: SupabaseStartRequest, request: Request, db: Session = Depends(get_db)):
    """Where to send the browser to sign in with GitHub or Google through Supabase (PKCE; see core/supabase_auth)."""
    from app.core import supabase_auth
    if not supabase_auth.redirect_ok(req.redirect_uri):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That return address isn't allowed.")
    if req.connect and not _optional_user(request, db):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to connect an account.")
    try:
        return {"url": supabase_auth.authorize_url(req.provider, req.redirect_uri, req.code_challenge)}
    except supabase_auth.SupabaseAuthError as e:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(e))


@router.post("/supabase/callback")
def supabase_callback(req: SupabaseCallbackRequest, request: Request, db: Session = Depends(get_db)):
    """Finish GitHub / Google sign-in through Supabase: connect it to the signed-in user, or sign in / sign up.
    The code only works together with the verifier the starting browser kept, so it can't be replayed elsewhere."""
    from app.core import github, supabase_auth
    from app.services import github_service, social_auth
    if not supabase_auth.redirect_ok(req.redirect_uri):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="That return address isn't allowed.")
    current = _optional_user(request, db) if req.connect else None
    if req.connect and not current:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in again, then connect the account.")
    try:
        sb_user = supabase_auth.exchange_code(req.code, req.code_verifier)
        ident = supabase_auth.identity_from_user(sb_user, req.provider)
        created = False
        if req.provider == "github":
            profile = supabase_auth.to_github_profile(ident)
            if current:
                summary = github_service.link(db, current, profile)
                user = current
            else:
                user, created = github_service.sign_in_or_create(db, profile)
                summary = {"login": profile.login}
                db.commit()
        else:
            if current:
                social_auth.link_google(db, current, ident.subject)
                user = current
            else:
                user, created = social_auth.sign_in_or_create_google(db, ident)
            summary = {"email": ident.email}
            db.commit()
        summary["provider"] = req.provider
    except supabase_auth.SupabaseAuthError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e))
    except github_service.PasswordRequired as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "code": "PASSWORD_REQUIRED", "message": str(e), "email": e.user.email, "provider": "github",
            "link_token": github.make_link_token(e.user.id, e.profile)})
    except social_auth.GooglePasswordRequired as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={
            "code": "PASSWORD_REQUIRED", "message": str(e), "email": e.user.email, "provider": "google",
            "link_token": social_auth.make_link_token(e.user.id, e.ident)})
    except (github_service.GithubLinkError, social_auth.SocialLinkError) as e:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
    db.refresh(user)
    token = create_access_token(data={"sub": user.id, "email": user.email, "provider": req.provider})
    return {"access_token": token, "token_type": "bearer", "user": to_user_response(user).model_dump(mode="json"),
            "created": created, "summary": summary}


@router.delete("/github", status_code=status.HTTP_204_NO_CONTENT)
def github_disconnect(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import github_service
    github_service.disconnect(db, current_user)


@router.get("/github/lookup")
def github_lookup(current_user: User = Depends(get_current_user)):
    """
    Is there a GitHub account that uses the email you signed in with? Only ever looks up your own sign-in email, so
    it can't be used to probe other people's addresses. A match is a suggestion: connecting still goes through
    GitHub sign-in, which is what proves the account is yours.
    """
    from app.core import github as gh
    from app.services.identity_resolver import noreply_login
    email = (current_user.email or "").strip().lower()
    if getattr(current_user, "github_account", None):
        return {"status": "connected", "email": email, "account": None}
    if noreply_login(email) or email.endswith("@users.noreply.github.com"):
        return {"status": "not_found", "email": email, "account": None}
    try:
        account = gh.find_account_by_email(email)
    except gh.GithubError as e:
        return {"status": "unavailable", "email": email, "account": None, "detail": str(e)}
    return {"status": "found" if account else "not_found", "email": email, "account": account}


@router.api_route("/google", methods=["GET", "POST"], response_model=AuthResponse)
def social_google(db: Session = Depends(get_db)):
    """Direct provider shortcut for Google social login."""
    return social_mock_login(provider="google", db=db)


@router.api_route("/apple", methods=["GET", "POST"], response_model=AuthResponse)
def social_apple(db: Session = Depends(get_db)):
    """Direct provider shortcut for Apple social login."""
    return social_mock_login(provider="apple", db=db)


@router.get("/login")
def login_info():
    """Informational handler for GET requests to /login."""
    return {"message": "Please send a POST request with JSON payload {'email': '...', 'password': '...'} to authenticate."}


@router.get("/signup")
def signup_info():
    """Informational handler for GET requests to /signup."""
    return {"message": "Please send a POST request with JSON payload {'email': '...', 'password': '...'} to register."}


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    """Retrieve profile of the currently authenticated user."""
    return to_user_response(current_user)


@router.post("/onboarding", response_model=UserResponse)
def complete_onboarding(
    req: OnboardingRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Persist user onboarding answers (name, company name, role) and mark onboarding complete."""
    if req.name is not None and req.name.strip():
        current_user.name = req.name.strip()
    if req.company_name is not None and req.company_name.strip():
        current_user.company_name = req.company_name.strip()
    if req.role is not None and req.role.strip():
        current_user.role = normalize_role(req.role)

    current_user.onboarding_completed = True
    db.commit()
    db.refresh(current_user)

    return to_user_response(current_user)


@router.patch("/me", response_model=UserResponse)
def update_me(req: ProfileUpdateRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Change your own display name, company or role."""
    if req.name is not None:
        name = req.name.strip()
        if not name:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Name cannot be empty.")
        current_user.name = name
    if req.company_name is not None:
        current_user.company_name = req.company_name.strip() or None
    if req.role is not None:
        current_user.role = req.role
    db.commit()
    db.refresh(current_user)
    return to_user_response(current_user)


@router.post("/me/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(req: PasswordChangeRequest, current_user: User = Depends(get_current_user),
                    db: Session = Depends(get_db)):
    """Change your password. Accounts created through a social sign-in can set one without a current password."""
    if current_user.hashed_password and not verify_password(req.current_password or "", current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect.")
    if len(req.new_password.strip()) < 4:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                            detail="Password must be at least 4 characters long.")
    current_user.hashed_password = hash_password(req.new_password)
    db.commit()
    return None
