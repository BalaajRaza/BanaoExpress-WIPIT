"""
Per-project authorization for every API route (attached to the API router as a dependency).

1. Identify the signed-in user from the Bearer token (the SSE stream, which can't send headers, uses a one-time
   ticket instead: core/stream_tickets.py).
2. Work out which project (or onboarding draft) the request touches: from path parameters, query parameters,
   or the JSON body, resolving resource ids (task, feature, document, ...) to their project.
3. Apply the policy:
     - owners and PM/PO team members (managers) may do anything in the project;
     - other members may only read a short list of routes (their tasks, the project's progress and teams);
     - drafts belong to the user who started them;
     - routes that touch no project are allowed, and their lists are filtered to the user's projects.

In test mode without an Authorization header the checks are skipped, like the installation-token middleware.
"""
import json
import os
from typing import Any, Dict, Optional, Set, Tuple

from fastapi import Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.core.access import MEMBER, can_manage, project_access, set_current_user
from app.core import stream_tickets
from app.core.security import decode_access_token
from app.database import get_db

PREFIX = "/api/v1"

# No signed-in user needed (git hooks run from the command line; auth creates the session).
EXEMPT_PREFIXES = (f"{PREFIX}/auth/", f"{PREFIX}/hooks/")
EXEMPT_ROUTES = {f"{PREFIX}/health", f"{PREFIX}/session", f"{PREFIX}/contact"}

# Read-only routes a plain team member may use inside a project.
MEMBER_READ = {
    f"{PREFIX}/projects/{{project_id}}",
    f"{PREFIX}/projects/{{project_id}}/teams",
    f"{PREFIX}/projects/{{project_id}}/my-progress",
    f"{PREFIX}/projects/{{project_id}}/members",
    f"{PREFIX}/planning",
    f"{PREFIX}/tasks",
    f"{PREFIX}/tasks/{{task_id}}",
}

# Routes about the caller themselves, or that create something new: any signed-in user.
USER_ROUTES_PREFIXES = (
    f"{PREFIX}/notifications", f"{PREFIX}/invitations", f"{PREFIX}/me/", f"{PREFIX}/people/search", f"{PREFIX}/people/known",
    f"{PREFIX}/ai/providers", f"{PREFIX}/system/", f"{PREFIX}/settings", f"{PREFIX}/repositories/fs",
    f"{PREFIX}/repositories/validate", f"{PREFIX}/repositories/contributors", f"{PREFIX}/events/stream",
    f"{PREFIX}/events/ticket",
)


FORM_TYPES = {"multipart/form-data", "application/x-www-form-urlencoded"}


def _media_type(request: Request) -> str:
    """The request's media type, parsed the way the stdlib does (parameters stripped, case folded)."""
    from email.message import Message
    msg = Message()
    msg["content-type"] = request.headers.get("content-type") or ""
    return msg.get_content_type()


def _testing_bypass() -> bool:
    return os.environ.get("WIPIT_TESTING") == "1" and os.environ.get("WIPIT_TEST_SECURITY") != "1"


def _token(request: Request) -> Optional[str]:
    header = request.headers.get("authorization") or ""
    parts = header.strip().split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    # Never from the URL: query strings end up in access logs (the stream uses a one-time ticket instead).
    return None


def _scope_of(db, model, ident) -> Tuple[Optional[str], Optional[str]]:
    row = db.get(model, ident) if ident else None
    if row is None:
        return None, None
    return getattr(row, "project_id", None), getattr(row, "draft_id", None)


def _resolve(db, params: Dict[str, Any]) -> Tuple[Set[str], Set[str]]:
    """Project ids and draft ids a request touches."""
    from app.models import (AIDecision, Commit, Document, Feature, Job, OpenQuestion, PlanPhase, ProjectRepository,
                            Reconciliation, Requirement, Task, TaskProposal, Team)
    projects: Set[str] = set()
    drafts: Set[str] = set()

    def add(pair):
        p, d = pair
        if p:
            projects.add(p)
        elif d:
            drafts.add(d)

    if params.get("project_id"):
        projects.add(str(params["project_id"]))
    projects.update(params.get("__projects") or [])
    if params.get("draft_id"):
        drafts.add(str(params["draft_id"]))
    lookups = {
        "task_id": Task, "phase_id": PlanPhase, "feature_id": Feature, "proposal_id": TaskProposal,
        "requirement_id": Requirement, "question_id": OpenQuestion, "document_id": Document,
        "decision_id": AIDecision, "job_id": Job, "team_id": Team,
    }
    for name, model in lookups.items():
        if params.get(name):
            add(_scope_of(db, model, params[name]))
    if params.get("job_id"):
        # Jobs started from an onboarding draft carry no project column: their scope is in the payload. A job whose
        # scope can't be determined at all is refused rather than left open.
        job = db.get(Job, params["job_id"])
        if job is not None and not job.project_id:
            payload = job.payload_data if isinstance(getattr(job, "payload_data", None), dict) else {}
            if payload.get("project_id"):
                projects.add(str(payload["project_id"]))
            elif payload.get("draft_id"):
                drafts.add(str(payload["draft_id"]))
            else:
                projects.add("__unscoped_job__")   # no such project: the check below answers 404
    if params.get("reconciliation_id"):
        rec = db.get(Reconciliation, params["reconciliation_id"])
        if rec is not None:
            add(_scope_of(db, Task, rec.task_id))
    # A repository id always resolves to its projects, unless the route is project-scoped in its *path*
    # (/projects/{project_id}/repositories/{repo_id} only touches that project's link). A project_id sent
    # in the query or body never replaces this check.
    if params.get("repo_id") and not params.get("__path_project"):
        linked = {pid for (pid,) in db.query(ProjectRepository.project_id)
                  .filter(ProjectRepository.repo_id == params["repo_id"]).all()}
        projects.update(linked)
    if params.get("sha"):
        commit = db.query(Commit).filter(Commit.sha == params["sha"]).first()
        if commit is not None:
            projects.update(pid for (pid,) in db.query(ProjectRepository.project_id)
                            .filter(ProjectRepository.repo_id == commit.repo_id).all())
    return projects, drafts


def _check_users_route(db, request: Request, template: str, me: str) -> None:
    """
    People are added to projects by invitation only, so creating, merging or deleting user records is closed.
    Profiles: anyone you share a project with can be read; only you, or a PM/PO of a project you're in,
    can change yours.
    """
    from app.core.access import accessible_project_ids
    from app.models import ProjectMember
    if template in (f"{PREFIX}/users", f"{PREFIX}/users/batch", f"{PREFIX}/users/merge") and request.method != "GET":
        raise HTTPException(status_code=403, detail="People join projects by invitation. Use Team → Invite.")
    target = (request.path_params or {}).get("user_id")
    if not target or target == me:
        if request.method == "DELETE" and target == me:
            raise HTTPException(status_code=403, detail="You can't delete your own account here.")
        return
    if request.method == "DELETE" and template == f"{PREFIX}/users/{{user_id}}":
        raise HTTPException(status_code=403, detail="Remove people from a project's team instead.")
    theirs = {pid for (pid,) in db.query(ProjectMember.project_id).filter(ProjectMember.user_id == target).all()}
    shared = theirs & accessible_project_ids(db, me)
    if not shared:
        raise HTTPException(status_code=404, detail="User not found")
    if request.method != "GET" and not (theirs & accessible_project_ids(db, me, manage_only=True)):
        raise HTTPException(status_code=403, detail="Only a PM/PO of a project they're in can change their profile.")


STREAM_ROUTE = f"{PREFIX}/events/stream"


async def authorize(request: Request, db: Session = Depends(get_db)) -> None:
    """Runs on the event loop, so every database lookup goes to a worker thread: a blocking query here would
    stall every other request (live streams included) for as long as the database takes to answer."""
    route = request.scope.get("route")
    template = getattr(route, "path", None) or request.url.path
    if not template.startswith(PREFIX):  # routes of included routers report their path without the API prefix
        template = PREFIX + template
    if template in EXEMPT_ROUTES or template.startswith(EXEMPT_PREFIXES):
        return

    if template == STREAM_ROUTE:
        # The live stream is opened with a one-time ticket (core/stream_tickets.py), never with the sign-in
        # token: a URL is written to access logs, and a token there would let anyone reading them sign in.
        ticket = request.query_params.get("ticket")
        if not ticket and not _token(request) and _testing_bypass():
            return
        user_id = stream_tickets.redeem(ticket) if ticket else None
        if not user_id:
            raise HTTPException(status_code=401, detail="Sign in to continue.")
    else:
        token = _token(request)
        if not token:
            if _testing_bypass():
                return
            raise HTTPException(status_code=401, detail="Sign in to continue.")
        payload = decode_access_token(token)
        user_id = str(payload.get("sub")) if payload and payload.get("sub") else None
        if not user_id:
            raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.")

    await run_in_threadpool(_check_user, db, user_id)
    # Set here, in the request's own context, so the route (and its worker thread) sees the signed-in user.
    set_current_user(user_id)
    request.state.user_id = user_id

    if template.startswith(USER_ROUTES_PREFIXES):
        if template == STREAM_ROUTE:
            # A live stream stays open for as long as the tab does. Give the connection back to the pool now,
            # or every open tab holds one and the pool runs dry (every other request then waits 30 s).
            await run_in_threadpool(db.close)
        return
    if template.startswith(f"{PREFIX}/users"):
        await run_in_threadpool(_check_users_route, db, request, template, user_id)
        return

    params: Dict[str, Any] = dict(request.query_params)
    params.update(request.path_params or {})
    params["__path_project"] = bool((request.path_params or {}).get("project_id"))
    # Every project or draft named anywhere in the request is checked: path, query, body or form.
    extra_projects: Set[str] = set()
    extra_drafts: Set[str] = set()
    media_type = _media_type(request)
    is_form = media_type in FORM_TYPES
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and is_form:
        form = await request.form()  # cached by Starlette; the route reads the same parsed form
        if form.get("project_id"):
            extra_projects.add(str(form.get("project_id")))
        if form.get("draft_id"):
            extra_drafts.add(str(form.get("draft_id")))
    elif request.method in ("POST", "PUT", "PATCH", "DELETE"):
        # Anything that isn't a real form is read as JSON whatever its Content-Type claims (FastAPI does the
        # same), and a body that is neither is refused rather than waved through unchecked.
        raw = await request.body()
        body = None
        if raw:
            try:
                body = json.loads(raw)
            except ValueError:
                raise HTTPException(status_code=400, detail="The request body must be JSON or a form.")
        items = body if isinstance(body, list) else [body] if isinstance(body, dict) else []
        for item in items:
            if isinstance(item, dict):
                if item.get("project_id"):
                    extra_projects.add(str(item["project_id"]))
                if item.get("draft_id"):
                    extra_drafts.add(str(item["draft_id"]))
    params["__projects"] = sorted(extra_projects)

    await run_in_threadpool(_check_projects, db, template, request.method, user_id, params, extra_drafts)


def _check_user(db: Session, user_id: str) -> None:
    from app.models import User
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Your session has expired. Sign in again.")


def _check_projects(db: Session, template: str, method: str, user_id: str, params: Dict[str, Any],
                    extra_drafts: Set[str]) -> None:
    from app.models import ProjectDraft
    projects, drafts = _resolve(db, params)
    drafts |= extra_drafts

    for draft_id in drafts:
        draft = db.get(ProjectDraft, draft_id)
        if draft is not None and draft.created_by and draft.created_by != user_id:
            raise HTTPException(status_code=404, detail="Draft not found")

    reading = method == "GET"
    for project_id in projects:
        access = project_access(db, user_id, project_id)
        if access is None:
            raise HTTPException(status_code=404, detail="Project not found")
        if can_manage(access):
            continue
        if not (reading and template in MEMBER_READ):
            raise HTTPException(status_code=403,
                                detail="Only the project's PM/PO team can do this.")
        if template == f"{PREFIX}/tasks/{{task_id}}" and access == MEMBER:
            from app.models import Task
            task = db.get(Task, params.get("task_id"))
            if task is not None and task.assigned_to != user_id:
                raise HTTPException(status_code=403, detail="You can only open tasks assigned to you.")
