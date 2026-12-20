"""
Contributors of a project's repositories, and commits nobody has claimed yet.

Both lists answer "who is this person in WIPit?" with the same resolver the reconciler uses, and say *how* they
were matched, so a PM can tell a certain match (GitHub confirmed the email) from a guess.
"""
import os
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.git_ops import BOT_NAME, list_contributors
from app.services.collab_service import collab_service
from app.models import (Commit, GitIdentity, GithubAccount, IgnoredAuthor, Invitation, Project, ProjectMember,
                        ProjectRepository, Repository, User)
from app.services.identity_resolver import IdentityResolver, noreply_login


def _repos(db: Session, project_id: str) -> List[Repository]:
    return (db.query(Repository).join(ProjectRepository, ProjectRepository.repo_id == Repository.id)
            .filter(ProjectRepository.project_id == project_id).all())


def _how(db: Session, email: str, user: Optional[User]) -> str:
    """How certain the match is: github (GitHub confirmed it) / email (someone vouched for it) / name / none."""
    if not user:
        return "none"
    login = noreply_login(email)
    if login and db.query(GithubAccount).filter(GithubAccount.login == login, GithubAccount.user_id == user.id).first():
        return "github"
    row = db.query(GitIdentity).filter(GitIdentity.identity_type == "EMAIL", GitIdentity.identity_value == email,
                                       GitIdentity.user_id == user.id).first()
    if row:
        return "github" if row.source == "GITHUB_VERIFIED" else "email"
    return "name" if user.email.lower() != email else "email"


def _merge(paths: List[str]) -> Dict[str, Dict[str, Any]]:
    merged: Dict[str, Dict[str, Any]] = {}
    for path in paths:
        for c in list_contributors(path):
            cur = merged.get(c["email"])
            if cur:
                cur["commits"] += c["commits"]
                cur["last_commit_at"] = max(cur["last_commit_at"], c["last_commit_at"])
            else:
                merged[c["email"]] = dict(c)
    return merged


def contributors(db: Session, project_id: str) -> Dict[str, Any]:
    repos = [r for r in _repos(db, project_id) if r.local_path and os.path.isdir(r.local_path)]
    return {"has_repository": bool(repos), "contributors": build_rows(db, _merge([r.local_path for r in repos]), project_id)}


def contributors_for_path(db: Session, path: str) -> Dict[str, Any]:
    """Same list for a folder that isn't a project yet (the onboarding wizard)."""
    ok = bool(path) and os.path.isdir(path)
    return {"has_repository": ok, "contributors": build_rows(db, _merge([path]) if ok else {}, None)}


def build_rows(db: Session, merged: Dict[str, Dict[str, Any]], project_id: Optional[str]) -> List[Dict[str, Any]]:
    members: Set[str] = set()
    pending: Set[str] = set()
    ignored: Set[str] = set()
    if project_id:
        members = {uid for (uid,) in db.query(ProjectMember.user_id).filter(ProjectMember.project_id == project_id).all()}
        owner = db.query(Project.owner_id).filter(Project.id == project_id).first()
        if owner and owner[0]:
            members.add(owner[0])
        pending = {uid for (uid,) in db.query(Invitation.invitee_id).filter(Invitation.project_id == project_id,
                                                                             Invitation.status == "PENDING").all()}
        ignored = {e for (e,) in db.query(IgnoredAuthor.email).filter(IgnoredAuthor.project_id == project_id).all()}

    rows: Dict[str, Dict[str, Any]] = {}
    for email, c in merged.items():
        user = IdentityResolver.resolve_user(db, author_email=email, author_name=c["name"], project_id=project_id)
        if user and not collab_service.registered(user):
            # A record from before sign-up existed: it can't be invited, so treat the author as not on WIPit yet.
            user = None
        how = _how(db, email, user)
        key = f"user:{user.id}" if user else f"email:{email}"
        row = rows.get(key)
        if row:
            row["emails"].append(email)
            row["commits"] += c["commits"]
            row["last_commit_at"] = max(row["last_commit_at"], c["last_commit_at"])
            row["is_bot"] = row["is_bot"] and c["is_bot"]
            if c["commits"] > row["_top"]:
                row["name"], row["_top"] = c["name"], c["commits"]
            continue
        account = db.get(GithubAccount, user.id) if user else None
        rows[key] = {
            "key": key, "name": c["name"], "emails": [email], "other_names": c["other_names"], "commits": c["commits"],
            "last_commit_at": c["last_commit_at"], "is_bot": c["is_bot"], "_top": c["commits"],
            "github_login": account.login if account else noreply_login(email),
            "user": {"id": user.id, "name": user.name, "email": user.email} if user else None,
            "how": how, "already_member": bool(user and user.id in members),
            "invite_pending": bool(user and user.id in pending), "ignored": email in ignored,
            "suggestions": [] if (user or not project_id) else IdentityResolver.suggest(db, c["name"], email, project_id),
        }
    out = sorted(rows.values(), key=lambda r: (-r["commits"]))
    for r in out:
        r.pop("_top", None)
        if r["user"] is None:
            r["note"] = "Not on WIPit yet. Ask them to sign up and connect GitHub, then check again."
    return out


def unmapped_authors(db: Session, project_id: str) -> List[Dict[str, Any]]:
    repo_ids = [r.id for r in _repos(db, project_id)]
    if not repo_ids:
        return []
    ignored = {e for (e,) in db.query(IgnoredAuthor.email).filter(IgnoredAuthor.project_id == project_id).all()}
    rows = (db.query(func.lower(Commit.author_email), func.count(Commit.sha), func.max(Commit.committed_at))
            .filter(Commit.repo_id.in_(repo_ids), Commit.author_user_id.is_(None))
            .group_by(func.lower(Commit.author_email)).all())
    out = []
    for email, count, last in rows:
        if not email or email in ignored:
            continue
        latest = (db.query(Commit.author_name).filter(Commit.repo_id.in_(repo_ids), func.lower(Commit.author_email) == email)
                  .order_by(Commit.committed_at.desc()).first())
        name = latest[0] if latest else email
        out.append({"email": email, "name": name, "commits": count, "last_commit_at": last.isoformat() if last else None,
                    "is_bot": bool(BOT_NAME.search(name or "") or BOT_NAME.search(email.split("@")[0])),
                    "github_login": noreply_login(email),
                    "suggestions": IdentityResolver.suggest(db, name, email, project_id)})
    return sorted(out, key=lambda r: -r["commits"])


def reattribute_project(db: Session, project_id: str, limit: int = 5000) -> int:
    """Credit unattributed commits of this project's repositories to people we can now recognise."""
    repo_ids = [r.id for r in _repos(db, project_id)]
    if not repo_ids:
        return 0
    n = 0
    seen: Dict[tuple, Optional[str]] = {}
    for commit in db.query(Commit).filter(Commit.repo_id.in_(repo_ids), Commit.author_user_id.is_(None)).limit(limit).all():
        key = ((commit.author_email or "").lower(), (commit.author_name or "").lower())
        if key not in seen:
            seen[key] = IdentityResolver.resolve_user_id(db, author_email=key[0], author_name=key[1], project_id=project_id)
        if seen[key]:
            commit.author_user_id = seen[key]
            n += 1
    db.flush()
    return n
