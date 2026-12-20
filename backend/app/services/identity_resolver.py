"""
Who wrote a commit?

A commit carries a name and an email, never a WIPit account. Names are unreliable ("Hassan-i230126" on GitHub,
"Hassan" in WIPit), so this resolver trusts, in order:

  1. a GitHub noreply email (`123+login@users.noreply.github.com`) -> the connected GitHub account `login`
  2. an email on file for a user: verified by GitHub, claimed by the user, or mapped by a PM
  3. an exact name/username alias a PM or the user added
  4. the user's own account email (only for people on the project: sign-up doesn't prove the address is theirs)
  5. the commit author's name, but only among the people on the project the repository belongs to, and only
     when exactly one of them matches (a wrong guess would give someone else's work to a person)

Anything else stays unmapped, and the PM resolves it from the review queue. Pure lookups, no writes, except
`backfill`, which credits earlier commits once an identity is learned.
"""
import logging
import re
from typing import Dict, Iterable, List, Optional, Set

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Commit, GitIdentity, GithubAccount, ProjectMember, ProjectRepository, User

logger = logging.getLogger("wipit.identity_resolver")

# GitHub noreply emails: 123456+username@users.noreply.github.com or username@users.noreply.github.com
NOREPLY_PATTERN = re.compile(r"^(?:\d+\+)?([a-zA-Z0-9_-]+)@users\.noreply\.github\.com$", re.IGNORECASE)


def noreply_login(email: Optional[str]) -> Optional[str]:
    m = NOREPLY_PATTERN.match((email or "").strip().lower())
    return m.group(1).lower() if m else None


def _norm_name(name: Optional[str]) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (name or "").lower()).strip()


class IdentityResolver:
    """Resolves commit author strings (email, name, or git username) to a registered WIPit User."""

    def __init__(self, db: Optional[Session] = None):
        self.db = db

    def resolve(self, author_email: Optional[str] = None, author_name: Optional[str] = None,
                email: Optional[str] = None, name: Optional[str] = None, db: Optional[Session] = None,
                repo_id: Optional[str] = None) -> Optional[str]:
        target_db = db or self.db
        if not target_db:
            raise ValueError("Database session required for IdentityResolver")
        return self.resolve_user_id(target_db, author_email=author_email or email,
                                    author_name=author_name or name, repo_id=repo_id)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def project_member_ids(db: Session, repo_id: Optional[str] = None, project_id: Optional[str] = None) -> Set[str]:
        """Users on the project(s) a repository (or project) belongs to; empty means 'no scope known'."""
        project_ids: Set[str] = set()
        if project_id:
            project_ids.add(project_id)
        if repo_id:
            project_ids |= {pid for (pid,) in db.query(ProjectRepository.project_id)
                            .filter(ProjectRepository.repo_id == repo_id).all()}
        if not project_ids:
            return set()
        return {uid for (uid,) in db.query(ProjectMember.user_id).filter(ProjectMember.project_id.in_(project_ids)).all()}

    @staticmethod
    def _by_identity(db: Session, kinds: Iterable[str], value: str) -> Optional[User]:
        row = db.query(GitIdentity).filter(GitIdentity.identity_type.in_(list(kinds)),
                                           GitIdentity.identity_value == value).first()
        return row.user if row and row.user else None

    # ------------------------------------------------------------------ resolution
    @staticmethod
    def resolve_user(db: Session, author_email: Optional[str] = None, author_name: Optional[str] = None,
                     email: Optional[str] = None, name: Optional[str] = None,
                     repo_id: Optional[str] = None, project_id: Optional[str] = None) -> Optional[User]:
        clean_email = (author_email or email or "").strip().lower()
        clean_name = (author_name or name or "").strip().lower()

        # 1. GitHub noreply address -> connected GitHub account, or a USERNAME alias
        login = noreply_login(clean_email)
        if login:
            account = db.query(GithubAccount).filter(GithubAccount.login == login).first()
            if account:
                user = db.get(User, account.user_id)
                if user:
                    return user
            # A username alias only counts for a noreply address when GitHub confirmed it: otherwise anyone could
            # claim "bob" as an alias and take the commits of the real @bob.
            row = db.query(GitIdentity).filter(GitIdentity.identity_type == "USERNAME", GitIdentity.identity_value == login,
                                               GitIdentity.source == "GITHUB_VERIFIED").first()
            if row and row.user:
                return row.user

        members = IdentityResolver.project_member_ids(db, repo_id=repo_id, project_id=project_id)

        # 2. An email on file. Only GitHub-verified ones are trusted everywhere. One a user typed in, or a PM
        #    mapped, is only trusted inside projects that person belongs to: nothing proves the address is theirs,
        #    so it must not take credit for commits in someone else's project.
        if clean_email:
            row = db.query(GitIdentity).filter(GitIdentity.identity_type == "EMAIL",
                                               GitIdentity.identity_value == clean_email).first()
            if row and row.user:
                if row.source == "GITHUB_VERIFIED" or not members or row.user_id in members:
                    return row.user

        # 3. Exact name / username alias. Aliases are weaker than emails, so with a known project they must
        #    belong to someone on it.
        if clean_name:
            user = IdentityResolver._by_identity(db, ["NAME", "USERNAME"], clean_name)
            if user and (not members or user.id in members):
                return user

        # 4. The account email itself. Anyone can sign up with any address, so unless GitHub confirmed it (step 2)
        #    this only counts for someone on the project the repository belongs to.
        if clean_email:
            user = db.query(User).filter(func.lower(User.email) == clean_email).first()
            if user and (not members or user.id in members):
                return user

        # 5. Same name as exactly one person on the project
        if clean_name and members:
            target = _norm_name(clean_name)
            if target:
                hits = [u for u in db.query(User).filter(User.id.in_(list(members))).all() if _norm_name(u.name) == target]
                if len(hits) == 1:
                    return hits[0]
        return None

    @classmethod
    def resolve_user_id(cls, db: Session, author_email: Optional[str] = None, author_name: Optional[str] = None,
                        repo_id: Optional[str] = None, project_id: Optional[str] = None) -> Optional[str]:
        user = cls.resolve_user(db, author_email=author_email, author_name=author_name,
                                repo_id=repo_id, project_id=project_id)
        return user.id if user else None

    # ------------------------------------------------------------------ suggestions (never applied automatically)
    @staticmethod
    def suggest(db: Session, author_name: Optional[str], author_email: Optional[str],
                project_id: str, limit: int = 3) -> List[Dict[str, str]]:
        """Teammates who might be this author, from similar names or the same email handle. For a PM to confirm."""
        members = list(IdentityResolver.project_member_ids(db, project_id=project_id))
        if not members:
            return []
        name_tokens = set(_norm_name(author_name).split())
        handle_tokens = set(re.split(r"[^a-z0-9]+", (author_email or "").split("@")[0].lower())) - {""}
        tokens = {t for t in name_tokens | handle_tokens if len(t) >= 3}
        scored = []
        for u in db.query(User).filter(User.id.in_(members)).all():
            candidate = set(_norm_name(u.name).split()) | set(re.split(r"[^a-z0-9]+", u.email.split("@")[0].lower()))
            candidate = {t for t in candidate if len(t) >= 3}
            overlap = len(tokens & candidate)
            if overlap:
                scored.append((overlap, u))
        scored.sort(key=lambda x: -x[0])
        return [{"user_id": u.id, "name": u.name, "email": u.email} for _, u in scored[:limit]]

    # ------------------------------------------------------------------ learning
    @staticmethod
    def add_identity(db: Session, user_id: str, kind: str, value: str, source: str, primary: bool = False) -> str:
        """Record an identity for a user. Returns 'added', 'exists' or 'conflict' (belongs to someone else)."""
        value = (value or "").strip().lower()
        if not value:
            return "conflict"
        row = db.query(GitIdentity).filter(GitIdentity.identity_type == kind, GitIdentity.identity_value == value).first()
        if row:
            if row.user_id != user_id:
                return "conflict"
            if source == "GITHUB_VERIFIED" and row.source != "GITHUB_VERIFIED":
                row.source = source  # upgrade: GitHub has now confirmed it
            return "exists"
        db.add(GitIdentity(user_id=user_id, identity_type=kind, identity_value=value, is_primary=primary, source=source))
        db.flush()
        return "added"

    @staticmethod
    def _user_repo_ids(db: Session, user_id: str) -> List[str]:
        return [rid for (rid,) in db.query(ProjectRepository.repo_id).join(
            ProjectMember, ProjectMember.project_id == ProjectRepository.project_id)
            .filter(ProjectMember.user_id == user_id).distinct().all()]

    @staticmethod
    def backfill(db: Session, user_id: str) -> int:
        """
        Credit earlier, unattributed commits to a user once we know which emails are theirs.
        GitHub-verified emails and the GitHub noreply address apply to every repository. Emails the user typed in
        or a PM mapped apply only to repositories of projects the user is on, the same rule the resolver uses.
        """
        rows = db.query(GitIdentity.identity_value, GitIdentity.source).filter(
            GitIdentity.user_id == user_id, GitIdentity.identity_type == "EMAIL").all()
        verified = {v for v, src in rows if src == "GITHUB_VERIFIED"}
        scoped = {v for v, src in rows if src != "GITHUB_VERIFIED"}
        updated = 0
        for email in verified:
            updated += (db.query(Commit).filter(Commit.author_user_id.is_(None), func.lower(Commit.author_email) == email)
                        .update({Commit.author_user_id: user_id}, synchronize_session=False))
        repo_ids = IdentityResolver._user_repo_ids(db, user_id) if scoped else []
        if repo_ids:
            for email in scoped:
                updated += (db.query(Commit).filter(Commit.author_user_id.is_(None), Commit.repo_id.in_(repo_ids),
                                                    func.lower(Commit.author_email) == email)
                            .update({Commit.author_user_id: user_id}, synchronize_session=False))
        account = db.get(GithubAccount, user_id)
        if account:
            # noreply addresses are `login@...` or `<digits>+login@...`. Compare exactly rather than with LIKE,
            # where "%bob@..." would also match "bigbob@..." (a different GitHub user).
            for commit in db.query(Commit).filter(Commit.author_user_id.is_(None),
                                                  func.lower(Commit.author_email).like("%@users.noreply.github.com")).all():
                if noreply_login(commit.author_email) == account.login:
                    commit.author_user_id = user_id
                    updated += 1
        if updated:
            logger.info("Credited %s earlier commit(s) to user %s", updated, user_id)
        return updated
