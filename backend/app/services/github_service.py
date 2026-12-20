"""Connecting a GitHub account to a WIPit user, and signing in with GitHub."""
import json
import uuid
from typing import Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.core.github import GithubProfile
from app.models import GithubAccount, User
from app.services.identity_resolver import IdentityResolver


class GithubLinkError(Exception):
    """The GitHub account can't be linked; the message is shown to the user."""


class PasswordRequired(GithubLinkError):
    """An account with this email exists and has a password: the person must prove it is theirs first."""

    def __init__(self, user: User, profile: GithubProfile):
        super().__init__("An account with this email already exists. Enter its password to connect your GitHub.")
        self.user, self.profile = user, profile


def link(db: Session, user: User, profile: GithubProfile) -> Dict[str, object]:
    """
    Tie `profile` to `user`. Its login becomes a trusted username and every verified email a trusted commit email,
    then earlier commits made with those addresses are credited. A GitHub account can belong to one user only.
    """
    existing = db.query(GithubAccount).filter(GithubAccount.github_id == profile.github_id).first()
    if existing and existing.user_id != user.id:
        other = db.get(User, existing.user_id)
        raise GithubLinkError(f"That GitHub account (@{profile.login}) is already connected to {other.name if other else 'another user'}.")
    mine = db.get(GithubAccount, user.id)
    if mine and mine.github_id != profile.github_id:
        raise GithubLinkError(f"You're connected as @{mine.login}. Disconnect that account first to connect @{profile.login}.")
    if not mine:
        # A renamed account keeps its id; free the old login so the unique constraint holds
        db.query(GithubAccount).filter(GithubAccount.login == profile.login,
                                       GithubAccount.github_id != profile.github_id).delete(synchronize_session=False)
        mine = GithubAccount(user_id=user.id, github_id=profile.github_id, login=profile.login)
        db.add(mine)
    mine.login, mine.name, mine.avatar_url = profile.login, profile.name, profile.avatar_url

    added, skipped = [], []
    IdentityResolver.add_identity(db, user.id, "USERNAME", profile.login, "GITHUB_VERIFIED")
    for email in profile.verified_emails:
        result = IdentityResolver.add_identity(db, user.id, "EMAIL", email, "GITHUB_VERIFIED")
        (skipped if result == "conflict" else added).append(email)
    credited = IdentityResolver.backfill(db, user.id)
    db.commit()
    return {"login": profile.login, "emails_added": added, "emails_taken": skipped, "commits_credited": credited}


def sign_in_or_create(db: Session, profile: GithubProfile) -> Tuple[User, bool]:
    """
    Sign in with GitHub. Returns (user, created). Matches, in order: a connected account, an existing WIPit
    account with one of the person's GitHub-verified emails (GitHub has proven they own it), otherwise a new account.
    """
    account = db.query(GithubAccount).filter(GithubAccount.github_id == profile.github_id).first()
    if account:
        user = db.get(User, account.user_id)
        if user and user.is_active:
            link(db, user, profile)   # refresh login/avatar and pick up new verified emails
            return user, False
    user = None
    for email in profile.verified_emails:
        user = db.query(User).filter(User.email == email).first()
        if user:
            break
    if user and user.hashed_password and user.email_verified is False:
        # A sign-up that never confirmed this address: GitHub just proved who owns it, so the unconfirmed password
        # (possibly set by someone else) goes and the owner gets the account.
        user.hashed_password = None
        user.email_verified = True
    if user and user.hashed_password:
        # Anyone can sign up with an address they don't own and set a password. Linking GitHub into that account
        # would hand the real owner an account someone else can still sign into, so they must prove it first.
        raise PasswordRequired(user, profile)
    created = False
    if not user:
        email = profile.primary_email or f"{profile.login}@users.noreply.github.com"
        user = User(id=str(uuid.uuid4()), email=email, name=profile.name or profile.login, role="FULLSTACK",
                    hashed_password=None, git_usernames=json.dumps([profile.login]), is_active=True,
                    onboarding_completed=False)
        db.add(user)
        db.flush()
        created = True
    if not user.is_active:
        raise GithubLinkError("This account is deactivated.")
    link(db, user, profile)
    from app.services.collab_service import collab_service
    collab_service.claim_email_invitations(db, user, emails=list(profile.verified_emails))
    return user, created


def disconnect(db: Session, user: User) -> int:
    """Remove the GitHub link and the identities it vouched for. Commits already credited stay credited."""
    from app.models import GitIdentity
    removed = db.query(GitIdentity).filter(GitIdentity.user_id == user.id, GitIdentity.source == "GITHUB_VERIFIED",
                                           GitIdentity.identity_value != user.email.lower()).delete(synchronize_session=False)
    db.query(GithubAccount).filter(GithubAccount.user_id == user.id).delete(synchronize_session=False)
    db.commit()
    return removed
