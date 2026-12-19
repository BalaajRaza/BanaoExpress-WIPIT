"""
Who may do what inside a project.

Everyone signs in as an ordinary user. Authority comes from the project:
  OWNER    created the project; full control; can't be removed from the PM/PO team by anyone else
  MANAGER  a member of the project's PM/PO team; full control
  MEMBER   in at least one other team; read-only: their own tasks and the project's progress
  None     no access

The signed-in user for the current request is kept in a context variable set by the API's authorization
dependency. When it is unset (tests that call routes directly, CLI scripts, background jobs) checks are skipped
and lists are not filtered, which preserves the single-operator behaviour those paths rely on.
"""
from contextvars import ContextVar
from typing import Iterable, List, Optional, Set

from sqlalchemy.orm import Session

OWNER, MANAGER, MEMBER = "OWNER", "MANAGER", "MEMBER"

_current_user_id: ContextVar[Optional[str]] = ContextVar("wipit_current_user_id", default=None)


def set_current_user(user_id: Optional[str]):
    return _current_user_id.set(user_id)


def reset_current_user(token) -> None:
    _current_user_id.reset(token)


def current_user_id() -> Optional[str]:
    return _current_user_id.get()


def project_access(db: Session, user_id: Optional[str], project_id: Optional[str]) -> Optional[str]:
    if not user_id or not project_id:
        return None
    from app.models import Project, ProjectMember, Team, TeamMember
    project = db.query(Project.owner_id).filter(Project.id == project_id).first()
    if not project:
        return None
    if project[0] == user_id:
        return OWNER
    in_pm_team = (db.query(TeamMember).join(Team, Team.id == TeamMember.team_id)
                  .filter(Team.project_id == project_id, Team.role == "PM", TeamMember.user_id == user_id).first())
    if in_pm_team:
        return MANAGER
    member = db.query(ProjectMember).filter(ProjectMember.project_id == project_id,
                                            ProjectMember.user_id == user_id).first()
    return MEMBER if member else None


def can_manage(access: Optional[str]) -> bool:
    return access in (OWNER, MANAGER)


def accessible_project_ids(db: Session, user_id: str, manage_only: bool = False) -> Set[str]:
    """Projects the user owns, manages, or (unless manage_only) is a member of."""
    from app.models import Project, ProjectMember, Team, TeamMember
    owned = {pid for (pid,) in db.query(Project.id).filter(Project.owner_id == user_id).all()}
    managed = {pid for (pid,) in db.query(Team.project_id).join(TeamMember, TeamMember.team_id == Team.id)
               .filter(Team.role == "PM", TeamMember.user_id == user_id).all()}
    out = owned | managed
    if not manage_only:
        out |= {pid for (pid,) in db.query(ProjectMember.project_id).filter(ProjectMember.user_id == user_id).all()}
    return out


def visible_filter(query, column, db: Session, manage_only: bool = True):
    """Restrict a query on a project_id column to the current user's projects (no-op without a user)."""
    uid = current_user_id()
    if not uid:
        return query
    ids: Iterable[str] = accessible_project_ids(db, uid, manage_only=manage_only)
    return query.filter(column.in_(list(ids) or ["__none__"]))


def managers_of(db: Session, project_id: str) -> List[str]:
    """User ids of the owner and the PM/PO team."""
    from app.models import Project, Team, TeamMember
    ids = {uid for (uid,) in db.query(TeamMember.user_id).join(Team, Team.id == TeamMember.team_id)
           .filter(Team.project_id == project_id, Team.role == "PM").all()}
    owner = db.query(Project.owner_id).filter(Project.id == project_id).first()
    if owner and owner[0]:
        ids.add(owner[0])
    return sorted(ids)
