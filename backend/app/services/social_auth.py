"""Signing in with Google (through Supabase), using the same account rules as GitHub sign-in."""
import json
import uuid
from datetime import timedelta
from typing import Tuple

from sqlalchemy.orm import Session

from app.core.security import create_access_token, decode_access_token
from app.core.supabase_auth import SocialIdentity
from app.models import User

GOOGLE_LINK_PURPOSE = "google_link"


class SocialLinkError(Exception):
    """The Google account can't be used for this WIPit account; the message is shown to the user."""


class GooglePasswordRequired(SocialLinkError):
    """An account with this email exists and has a password: the person must prove it is theirs first."""

    def __init__(self, user: User, ident: SocialIdentity):
        super().__init__("An account with this email already exists. Enter its password to connect Google.")
        self.user, self.ident = user, ident


def make_link_token(user_id: str, ident: SocialIdentity) -> str:
    """Remember the Google account for ten minutes while the person proves they own the existing WIPit account."""
    return create_access_token({"purpose": GOOGLE_LINK_PURPOSE, "uid": user_id, "sub_google": ident.subject,
                                "email": ident.email}, expires_delta=timedelta(minutes=10))


def read_link_token(token: str):
    """(user_id, google_subject) from a Google link token, or None if it isn't one (or has expired)."""
    payload = decode_access_token(token or "")
    if not payload or payload.get("purpose") != GOOGLE_LINK_PURPOSE:
        return None
    return str(payload["uid"]), str(payload["sub_google"])


def link_google(db: Session, user: User, subject: str) -> None:
    """Tie a Google account to `user`. A Google account belongs to one WIPit user only."""
    other = db.query(User).filter(User.google_sub == subject, User.id != user.id).first()
    if other:
        raise SocialLinkError("That Google account is already connected to another WIPit user.")
    if user.google_sub and user.google_sub != subject:
        raise SocialLinkError("This WIPit account is connected to a different Google account.")
    user.google_sub = subject


def sign_in_or_create_google(db: Session, ident: SocialIdentity) -> Tuple[User, bool]:
    """
    Sign in with Google. Returns (user, created). Matches a connected account first, then an existing account with
    the same email (Google has verified it), otherwise creates one. Mirrors github_service.sign_in_or_create.
    """
    from app.services.collab_service import collab_service
    user = db.query(User).filter(User.google_sub == ident.subject).first()
    if user:
        if not user.is_active:
            raise SocialLinkError("This account is deactivated.")
        return user, False
    if not ident.email or not ident.email_verified:
        raise SocialLinkError("Google didn't confirm an email address for this account, so WIPit can't sign you in.")
    user = db.query(User).filter(User.email == ident.email).first()
    if user and not user.is_active:
        raise SocialLinkError("This account is deactivated.")
    if user and user.hashed_password and user.email_verified is False:
        # A sign-up that never confirmed this address: Google just proved who owns it, so the unconfirmed password
        # (possibly set by someone else) goes and the owner gets the account.
        user.hashed_password = None
        user.email_verified = True
    if user and user.hashed_password:
        # Someone may have signed up with this address and set a password before verification existed. Linking
        # Google into that account would leave them a way in, so the owner proves it with the password first.
        raise GooglePasswordRequired(user, ident)
    created = False
    if not user:
        user = User(id=str(uuid.uuid4()), email=ident.email, name=ident.name or ident.email.split("@")[0],
                    role="FULLSTACK", hashed_password=None, git_usernames=json.dumps([]), is_active=True,
                    onboarding_completed=False, email_verified=True)
        db.add(user)
        db.flush()
        created = True
    link_google(db, user, ident.subject)
    collab_service.claim_email_invitations(db, user, emails=[ident.email])
    return user, created
