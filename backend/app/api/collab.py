"""Teams, invitations, notifications, and the signed-in user's own tasks and progress."""
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.access import accessible_project_ids, current_user_id, project_access
from app.models import Feature, Invitation, Notification, PlanPhase, Project, ProjectPlan, Task, Team, User
from app.services.collab_service import CollabError, collab_service, iso

router = APIRouter(tags=["Teams & notifications"])


def _me(request: Request) -> str:
    uid = getattr(request.state, "user_id", None) or current_user_id()
    if not uid:
        raise HTTPException(status_code=401, detail="Sign in to continue.")
    return uid


def _fail(e: Exception):
    if isinstance(e, LookupError):
        raise HTTPException(status_code=404, detail=str(e))
    raise HTTPException(status_code=422, detail=str(e))


class TeamBody(BaseModel):
    name: Optional[str] = Field(None, max_length=120)
    role: str = "FULLSTACK"


class TeamPatch(BaseModel):
    name: Optional[str] = Field(None, max_length=120)


class InviteBody(BaseModel):
    """Invite someone with a WIPit account (user_id) or anyone by email (email)."""
    user_id: Optional[str] = None
    email: Optional[str] = Field(None, max_length=255)
    team_id: str
    message: Optional[str] = Field(None, max_length=500)


class RejectBody(BaseModel):
    preferred_team_id: Optional[str] = None
    note: Optional[str] = Field(None, max_length=500)


class AcceptBody(BaseModel):
    note: Optional[str] = Field(None, max_length=500)


# ----------------------------------------------------------------------------- teams

@router.get("/projects/{project_id}/teams")
def get_teams(project_id: str, request: Request, db: Session = Depends(get_db)):
    if not db.get(Project, project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return collab_service.teams_view(db, project_id, getattr(request.state, "user_id", None))


@router.post("/projects/{project_id}/teams")
def create_team(project_id: str, body: TeamBody, request: Request, db: Session = Depends(get_db)):
    try:
        collab_service.create_team(db, project_id, body.name or "", body.role)
    except (CollabError, LookupError) as e:
        _fail(e)
    return collab_service.teams_view(db, project_id, getattr(request.state, "user_id", None))


@router.patch("/teams/{team_id}")
def rename_team(team_id: str, body: TeamPatch, db: Session = Depends(get_db)):
    try:
        team = collab_service.update_team(db, team_id, body.name)
    except (CollabError, LookupError) as e:
        _fail(e)
    return {"id": team.id, "name": team.name, "role": team.role}


@router.delete("/teams/{team_id}", status_code=204)
def delete_team(team_id: str, db: Session = Depends(get_db)):
    try:
        collab_service.delete_team(db, team_id)
    except (CollabError, LookupError) as e:
        _fail(e)


@router.delete("/teams/{team_id}/members/{user_id}", status_code=204)
def remove_member(team_id: str, user_id: str, request: Request, db: Session = Depends(get_db)):
    try:
        collab_service.remove_member(db, team_id, user_id, getattr(request.state, "user_id", None))
    except (CollabError, LookupError) as e:
        _fail(e)


# ----------------------------------------------------------------------------- invitations

@router.get("/people/search")
def search_users(request: Request, q: str = Query("", max_length=100), db: Session = Depends(get_db)):
    """Registered users matching a name or email (for invites). Only id, name and email are returned."""
    me = getattr(request.state, "user_id", None)
    return [{"id": u.id, "name": u.name, "email": u.email} for u in collab_service.search_users(db, q, exclude=me)]


@router.get("/people/known")
def known_people(request: Request, db: Session = Depends(get_db)):
    """People you already work with (in any project you can open), with their roles in the projects you share,
    so a new project's team can be picked from them."""
    return collab_service.known_people(db, _me(request))


@router.post("/projects/{project_id}/invitations")
def invite(project_id: str, body: InviteBody, request: Request, db: Session = Depends(get_db)):
    me = getattr(request.state, "user_id", None)
    if not body.user_id and not body.email:
        raise HTTPException(status_code=400, detail="Pick a person or enter an email address.")
    try:
        if body.user_id:
            inv = collab_service.invite(db, project_id, body.team_id, body.user_id, me, body.message)
            return collab_service.invitation_dict(db, inv)
        out = collab_service.invite_email(db, project_id, body.team_id, body.email, me, body.message)
    except (CollabError, LookupError) as e:
        _fail(e)
    return {**collab_service.invitation_dict(db, out["invitation"]), "emailed": out["emailed"],
            "email_error": out["email_error"]}


@router.delete("/projects/{project_id}/invitations/{invitation_id}")
def cancel_invite(project_id: str, invitation_id: str, db: Session = Depends(get_db)):
    inv = db.get(Invitation, invitation_id)
    if not inv or inv.project_id != project_id:
        raise HTTPException(status_code=404, detail="Invitation not found")
    return collab_service.invitation_dict(db, collab_service.cancel(db, invitation_id))


@router.get("/invitations")
def my_invitations(request: Request, db: Session = Depends(get_db)):
    me = _me(request)
    rows = db.query(Invitation).filter(Invitation.invitee_id == me, Invitation.status == "PENDING").all()
    out = []
    for inv in rows:
        d = collab_service.invitation_dict(db, inv)
        project = db.get(Project, inv.project_id)
        d["project_name"] = project.name if project else ""
        d["teams"] = [{"id": t.id, "name": t.name, "role": t.role}
                      for t in db.query(Team).filter(Team.project_id == inv.project_id).all()]
        out.append(d)
    return out


@router.post("/invitations/{invitation_id}/accept")
def accept(invitation_id: str, request: Request, body: Optional[AcceptBody] = None, db: Session = Depends(get_db)):
    try:
        inv = collab_service.respond(db, invitation_id, _me(request), True, note=body.note if body else None)
    except (CollabError, LookupError) as e:
        _fail(e)
    return collab_service.invitation_dict(db, inv)


@router.post("/invitations/{invitation_id}/reject")
def reject(invitation_id: str, body: RejectBody, request: Request, db: Session = Depends(get_db)):
    try:
        inv = collab_service.respond(db, invitation_id, _me(request), False, body.preferred_team_id, body.note)
    except (CollabError, LookupError) as e:
        _fail(e)
    return collab_service.invitation_dict(db, inv)


# ----------------------------------------------------------------------------- notifications

def _notification(n: Notification, db: Session) -> Dict[str, Any]:
    data = dict(n.data or {})
    if n.kind == "INVITE" and data.get("invitation_id"):
        inv = db.get(Invitation, data["invitation_id"])
        data["invitation_status"] = inv.status if inv else "CANCELLED"
        if inv and inv.status == "PENDING":
            data["teams"] = [{"id": t.id, "name": t.name, "role": t.role}
                             for t in db.query(Team).filter(Team.project_id == inv.project_id).all()]
    return {"id": n.id, "kind": n.kind, "title": n.title, "body": n.body, "project_id": n.project_id, "data": data,
            "read": n.read_at is not None, "resolved": bool(n.resolved), "created_at": iso(n.created_at)}


@router.get("/notifications")
def list_notifications(request: Request, db: Session = Depends(get_db)):
    me = _me(request)
    rows = collab_service.list_notifications(db, me)
    unread = db.query(Notification).filter(Notification.user_id == me, Notification.read_at.is_(None)).count()
    return {"unread": unread, "items": [_notification(n, db) for n in rows]}


@router.get("/notifications/unread-count")
def unread_count(request: Request, db: Session = Depends(get_db)):
    me = _me(request)
    return {"unread": db.query(Notification).filter(Notification.user_id == me, Notification.read_at.is_(None)).count()}


@router.post("/notifications/read-all")
def read_all(request: Request, db: Session = Depends(get_db)):
    return {"updated": collab_service.mark_read(db, _me(request))}


@router.post("/notifications/{notification_id}/read")
def read_one(notification_id: str, request: Request, db: Session = Depends(get_db)):
    return {"updated": collab_service.mark_read(db, _me(request), notification_id)}


# ----------------------------------------------------------------------------- my work

@router.get("/me/tasks")
def my_tasks(request: Request, db: Session = Depends(get_db)):
    """Every task assigned to the signed-in user, in every project they belong to."""
    me = _me(request)
    project_ids = accessible_project_ids(db, me)
    if not project_ids:
        return {"projects": [], "tasks": []}
    projects = {p.id: p for p in db.query(Project).filter(Project.id.in_(project_ids)).all()}
    tasks = db.query(Task).filter(Task.assigned_to == me, Task.project_id.in_(project_ids)).all()
    phases = {p.id: p.name for p in db.query(PlanPhase).filter(PlanPhase.project_id.in_(project_ids)).all()}
    features = {f.id: f.name for f in db.query(Feature).filter(Feature.project_id.in_(project_ids)).all()}
    return {
        "projects": [{"id": p.id, "name": p.name, "key": p.key} for p in projects.values()],
        "tasks": [{
            "id": t.id, "key": t.key, "title": t.title, "status": t.status, "priority": t.priority,
            "project_id": t.project_id, "project_name": projects[t.project_id].name,
            "phase_name": phases.get(t.phase_id), "feature_name": features.get(t.feature_id),
            "estimate_days": t.estimate_days,
            "planned_start": t.planned_start.isoformat() if t.planned_start else None,
            "planned_end": t.planned_end.isoformat() if t.planned_end else None,
        } for t in tasks],
    }


@router.get("/projects/{project_id}/my-progress")
def my_progress(project_id: str, request: Request, db: Session = Depends(get_db)):
    """The project's overall and per-phase progress, plus the signed-in user's own numbers."""
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="Project not found")
    me = getattr(request.state, "user_id", None)
    today = date.today()
    tasks = db.query(Task).filter(Task.project_id == project_id).all()
    plan = db.query(ProjectPlan).filter(ProjectPlan.project_id == project_id).first()
    phases = db.query(PlanPhase).filter(PlanPhase.project_id == project_id).order_by(PlanPhase.ordinal).all()

    def counts(items: List[Task]) -> Dict[str, Any]:
        done = sum(1 for t in items if t.status == "DONE")
        return {"total": len(items), "done": done, "percent": round(100 * done / len(items)) if items else 0,
                "late": sum(1 for t in items if t.status != "DONE" and t.planned_end and t.planned_end < today)}

    mine = [t for t in tasks if me and t.assigned_to == me]
    open_mine = sorted([t for t in mine if t.status != "DONE" and t.planned_end],
                       key=lambda t: t.planned_end)
    week_end = today + timedelta(days=6 - today.weekday())
    return {
        "project": {"id": project.id, "name": project.name},
        "access": project_access(db, me, project_id) if me else "OWNER",
        "overall": counts(tasks),
        "finish": (plan.schedule or {}).get("finish") if plan else None,
        "deadline": plan.deadline.isoformat() if plan and plan.deadline else None,
        "phases": [{"id": p.id, "name": p.name,
                    "start": p.start_date.isoformat() if p.start_date else None,
                    "end": p.end_date.isoformat() if p.end_date else None,
                    "current": bool(p.start_date and p.end_date and p.start_date <= today <= p.end_date),
                    **counts([t for t in tasks if t.phase_id == p.id])} for p in phases],
        "mine": {
            **counts(mine),
            "today": sum(1 for t in mine if t.status != "DONE" and t.planned_start and t.planned_start <= today
                         and (t.planned_end or t.planned_start) >= today),
            "this_week": sum(1 for t in mine if t.status != "DONE" and t.planned_start
                             and t.planned_start <= week_end and (t.planned_end or t.planned_start) >= today),
            "next": [{"id": t.id, "title": t.title, "planned_end": t.planned_end.isoformat(), "status": t.status}
                     for t in open_mine[:5]],
        },
    }


# ----------------------------------------------------------------------------- contributors & commit authors

class BulkInviteItem(BaseModel):
    user_id: Optional[str] = None
    email: Optional[str] = Field(None, max_length=255)
    team_id: str


class BulkInviteBody(BaseModel):
    items: List[BulkInviteItem] = Field(..., min_length=1, max_length=100)
    message: Optional[str] = Field(None, max_length=500)


class MapAuthorBody(BaseModel):
    email: str = Field(..., max_length=255)
    user_id: str


class IgnoreAuthorBody(BaseModel):
    email: str = Field(..., max_length=255)


@router.get("/projects/{project_id}/contributors")
def project_contributors(project_id: str, db: Session = Depends(get_db)):
    """Everyone who has committed to the project's repositories, and who they are in WIPit."""
    from app.services import contributors_service
    if not db.get(Project, project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return contributors_service.contributors(db, project_id)


@router.post("/projects/{project_id}/invitations/bulk")
def invite_many(project_id: str, body: BulkInviteBody, request: Request, db: Session = Depends(get_db)):
    """Invite several people at once. Each result says whether it was sent or why not."""
    me = getattr(request.state, "user_id", None)
    results = []
    for item in body.items:
        try:
            if item.user_id:
                inv = collab_service.invite(db, project_id, item.team_id, item.user_id, me, body.message, commit=False)
                results.append({"user_id": item.user_id, "ok": True, "invitation_id": inv.id})
            elif item.email:
                out = collab_service.invite_email(db, project_id, item.team_id, item.email, me, body.message)
                results.append({"email": item.email, "ok": True, "invitation_id": out["invitation"].id,
                                "emailed": out["emailed"], "email_error": out["email_error"]})
            else:
                results.append({"ok": False, "error": "Pick a person or enter an email address."})
        except (CollabError, LookupError) as e:
            results.append({"user_id": item.user_id, "email": item.email, "ok": False, "error": str(e)})
    db.commit()
    return {"sent": sum(1 for r in results if r["ok"]), "results": results}


@router.get("/projects/{project_id}/unmapped-authors")
def unmapped_authors(project_id: str, db: Session = Depends(get_db)):
    """Commit authors WIPit couldn't connect to anyone, with likely teammates for a PM to confirm."""
    from app.services import contributors_service
    if not db.get(Project, project_id):
        raise HTTPException(status_code=404, detail="Project not found")
    return contributors_service.unmapped_authors(db, project_id)


@router.post("/projects/{project_id}/unmapped-authors/map")
def map_author(project_id: str, body: MapAuthorBody, db: Session = Depends(get_db)):
    """'This email is {teammate}': remember it and credit their earlier commits."""
    from app.models import ProjectMember
    from app.services import contributors_service
    from app.services.identity_resolver import IdentityResolver, noreply_login
    email = body.email.strip().lower()
    if not db.query(ProjectMember).filter(ProjectMember.project_id == project_id, ProjectMember.user_id == body.user_id).first():
        raise HTTPException(status_code=422, detail="Pick someone who is on this project.")
    if noreply_login(email):
        raise HTTPException(status_code=422, detail="That is a GitHub private address. The person links it by connecting GitHub.")
    # Only addresses that really appear as unattributed authors in this project can be mapped here, so a PM
    # can't use this to claim an arbitrary person's email.
    if email not in {a["email"] for a in contributors_service.unmapped_authors(db, project_id)}:
        raise HTTPException(status_code=422, detail="That address hasn't committed to this project's repositories.")
    result = IdentityResolver.add_identity(db, body.user_id, "EMAIL", email, "PM_MAPPED")
    if result == "conflict":
        raise HTTPException(status_code=409, detail="That email already belongs to someone else.")
    credited = contributors_service.reattribute_project(db, project_id)
    db.commit()
    return {"mapped": True, "commits_credited": credited}


@router.post("/projects/{project_id}/unmapped-authors/ignore")
def ignore_author(project_id: str, body: IgnoreAuthorBody, db: Session = Depends(get_db)):
    from app.models import IgnoredAuthor
    email = body.email.strip().lower()
    if not db.get(IgnoredAuthor, (project_id, email)):
        db.add(IgnoredAuthor(project_id=project_id, email=email))
        db.commit()
    return {"ignored": True}


@router.delete("/projects/{project_id}/unmapped-authors/ignore")
def unignore_author(project_id: str, email: str = Query(..., max_length=255), db: Session = Depends(get_db)):
    from app.models import IgnoredAuthor
    row = db.get(IgnoredAuthor, (project_id, email.strip().lower()))
    if row:
        db.delete(row)
        db.commit()
    return {"ignored": False}


class PathBody(BaseModel):
    local_path: str = Field(..., max_length=1024)


@router.post("/repositories/contributors")
def contributors_of_folder(body: PathBody, db: Session = Depends(get_db)):
    """Contributors of a local Git folder that isn't a project yet (used while creating one)."""
    from pathlib import Path
    from app.core.git_ops import GitOpsError, get_repo_root
    from app.services import contributors_service
    from app.core.access import current_user_id, project_access
    from app.models import ProjectRepository, Repository
    try:
        root = get_repo_root(str(Path(body.local_path).expanduser().resolve()))
    except (GitOpsError, OSError):
        raise HTTPException(status_code=422, detail="That folder isn't a Git repository.")
    # A repository already linked to projects is only readable by people who manage one of them.
    me = current_user_id()
    linked = [pid for (pid,) in db.query(ProjectRepository.project_id).join(
        Repository, Repository.id == ProjectRepository.repo_id).filter(Repository.local_path == root).all()]
    if me and linked and not any(project_access(db, me, pid) in ("OWNER", "MANAGER") for pid in linked):
        raise HTTPException(status_code=404, detail="That folder isn't a Git repository.")
    return contributors_service.contributors_for_path(db, root)
