"""
URL-tampering sweep: every API operation, called by someone who should not see the data.

Alice owns a project full of data (tasks, documents, requirements, plan, decisions, a repository and commits, an
onboarding draft, a team, an invitation, a notification...). Mallory has her own account but no part in Alice's
project. Bob is a plain member of it (read-only). Each of them calls every operation in the OpenAPI schema with
Alice's real ids in the path, the way someone editing a URL would.

Mallory must never get Alice's data back and must never change it. Bob must never change anything.
"""
import json
import re
import uuid
from datetime import datetime, timezone

import pytest

from app.main import app
from app.models import (AIDecision, Commit, Document, DocumentSection, Feature, GitIdentity, Invitation, Job,
                        Notification, OpenQuestion, PlanPhase, Project, ProjectDraft, ProjectMember, ProjectPlan,
                        ProjectRepository, Reconciliation, Repository, Requirement, Skill, Task, TaskProposal, Team,
                        TeamMember, UserDomain, UserSkill)

SECRET = "ALICE-SECRET-7f3c"   # in every name, title and text Alice owns: it must never reach Mallory

# Routes any signed-in user may call whatever ids are in them (they act on the caller's own things, or create new
# things that belong to the caller). Each is still checked for leaks; it is only allowed to answer 2xx.
SELF_SERVICE = {
    ("POST", "/api/v1/projects"),
    ("POST", "/api/v1/projects/drafts"),                         # a new draft of the caller's own
    ("POST", "/api/v1/notifications/{notification_id}/read"),    # only ever marks the caller's own (checked below)
    ("POST", "/api/v1/ai/providers/{name}/test"),                # a 20-token connectivity ping, no data
    ("POST", "/api/v1/drafts"),
    ("POST", "/api/v1/onboarding/drafts"),
    ("POST", "/api/v1/notifications/read-all"),
    ("POST", "/api/v1/events/ticket"),
    ("POST", "/api/v1/auth/onboarding"),
    ("PATCH", "/api/v1/auth/me"),
    ("POST", "/api/v1/auth/me/password"),
    ("DELETE", "/api/v1/auth/github"),
}


def _signup(client, name):
    res = client.post("/api/v1/auth/signup", json={"email": f"{name.lower()}@sweep.dev", "password": "pass1234", "name": name})
    assert res.status_code == 201, res.text
    body = res.json()
    install = client.get("/api/v1/session").json()["token"]   # the browser sends this on every call too
    return {"Authorization": f"Bearer {body['access_token']}", "X-WIPIT-Token": install}, body["user"]["id"]


def _seed(db, alice_id, bob_id):
    """Alice's project with one of everything an id in a URL can point at."""
    now = datetime.now(timezone.utc)
    s = SECRET
    pid = str(uuid.uuid4())
    db.add(Project(id=pid, name=f"{s} project", owner_id=alice_id))
    db.add(ProjectMember(project_id=pid, user_id=alice_id))
    db.add(ProjectMember(project_id=pid, user_id=bob_id))
    pm = Team(id=str(uuid.uuid4()), project_id=pid, name=f"{s} PM", role="PM")
    dev = Team(id=str(uuid.uuid4()), project_id=pid, name=f"{s} Backend", role="BACKEND")
    db.add_all([pm, dev])
    db.flush()
    db.add(TeamMember(team_id=pm.id, user_id=alice_id))
    db.add(TeamMember(team_id=dev.id, user_id=bob_id))

    repo = Repository(id=str(uuid.uuid4()), name=f"{s}-repo", local_path=f"/tmp/{s}-repo")
    db.add(repo)
    db.flush()
    db.add(ProjectRepository(project_id=pid, repo_id=repo.id))
    sha = "a" * 40
    db.add(Commit(sha=sha, repo_id=repo.id, author_name=f"{s} author", author_email="alice@sweep.dev",
                  message=f"{s} commit message", branch="main", committed_at=now))
    task = Task(id=str(uuid.uuid4()), title=f"{s} task", project_id=pid, assigned_to=alice_id)
    db.add(task)
    db.flush()
    rec = Reconciliation(id=str(uuid.uuid4()), task_id=task.id, commit_sha=sha, previous_status="TO_DO",
                         new_status="IN_REVIEW", confidence_score=0.9, reasoning=f"{s} reasoning")
    plan = ProjectPlan(id=str(uuid.uuid4()), project_id=pid)
    db.add_all([rec, plan])
    db.flush()
    phase = PlanPhase(id=str(uuid.uuid4()), plan_id=plan.id, project_id=pid, name=f"{s} phase")
    feature = Feature(id=str(uuid.uuid4()), plan_id=plan.id, project_id=pid, key="F-1", name=f"{s} feature")
    doc = Document(id=str(uuid.uuid4()), project_id=pid)
    for col, val in (("title", f"{s} document"), ("filename", f"{s}.md"), ("name", f"{s}.md")):
        if hasattr(Document, col):
            setattr(doc, col, val)
    db.add_all([phase, feature, doc])
    db.flush()
    section = DocumentSection(id=str(uuid.uuid4()), document_id=doc.id, ordinal=0, text=f"{s} section text")
    req = Requirement(id=str(uuid.uuid4()), project_id=pid, key="REQ-1", statement=f"{s} requirement")
    question = OpenQuestion(id=str(uuid.uuid4()), project_id=pid, text=f"{s} question")
    proposal = TaskProposal(id=str(uuid.uuid4()), project_id=pid, title=f"{s} proposal")
    decision = AIDecision(id=str(uuid.uuid4()), project_id=pid, kind="EXTRACTION")
    job = Job(id=str(uuid.uuid4()), project_id=pid, job_type="EXTRACT")
    draft = ProjectDraft(id=str(uuid.uuid4()), created_by=alice_id)
    if hasattr(ProjectDraft, "name"):
        draft.name = f"{s} draft"
    draft_job = Job(id=str(uuid.uuid4()), job_type="EXTRACT")
    if hasattr(Job, "payload"):
        draft_job.payload = json.dumps({"draft_id": draft.id})
    invitation = Invitation(id=str(uuid.uuid4()), project_id=pid, team_id=dev.id)
    for col, val in (("invited_user_id", bob_id), ("user_id", bob_id), ("invited_by", alice_id), ("status", "PENDING")):
        if hasattr(Invitation, col):
            setattr(invitation, col, val)
    note = Notification(id=str(uuid.uuid4()), user_id=alice_id, kind="INFO", title=f"{s} notification", project_id=pid)
    identity = GitIdentity(id=str(uuid.uuid4()), user_id=alice_id, identity_type="email", identity_value=f"{s}@sweep.dev")
    skill = Skill(id=str(uuid.uuid4()), name=f"{s}-skill")
    db.add_all([section, req, question, proposal, decision, job, draft, draft_job, invitation, note, identity, skill])
    db.flush()
    db.add(UserSkill(user_id=alice_id, skill_id=skill.id))
    db.add(UserDomain(user_id=alice_id, domain="payments"))
    db.commit()
    return {
        "project_id": pid, "draft_id": draft.id, "task_id": task.id, "phase_id": phase.id, "feature_id": feature.id,
        "proposal_id": proposal.id, "requirement_id": req.id, "question_id": question.id, "document_id": doc.id,
        "decision_id": decision.id, "job_id": job.id, "team_id": dev.id, "reconciliation_id": rec.id,
        "repo_id": repo.id, "sha": sha, "user_id": alice_id, "identity_id": identity.id, "skill_id": skill.id,
        "domain": "payments", "invitation_id": invitation.id, "notification_id": note.id, "section_id": section.id,
        "name": "gemini",
    }


def _operations():
    spec = app.openapi()
    for path, ops in spec["paths"].items():
        if not path.startswith("/api/v1/"):
            continue
        for method in ops:
            yield method.upper(), path


def _call(client, method, path, ids, auth):
    url = re.sub(r"{(\w+)}", lambda m: str(ids.get(m.group(1), "x")), path)
    kw = {"headers": auth}
    if method in ("POST", "PUT", "PATCH"):
        kw["json"] = {}
    return client.request(method, url, **kw)


EXEMPT = ("/api/v1/auth/", "/api/v1/hooks/")

# The only reads a plain member may make inside a project (mirrors api/authz.py MEMBER_READ), plus routes about
# the caller themselves. Everything else of the project's (documents, requirements, decisions, commits, code,
# reviews, settings, repositories...) is for the owner and the PM/PO team.
MEMBER_READS = {
    "/api/v1/projects/{project_id}", "/api/v1/projects/{project_id}/teams", "/api/v1/projects/{project_id}/my-progress",
    "/api/v1/projects/{project_id}/members", "/api/v1/planning", "/api/v1/tasks", "/api/v1/tasks/{task_id}",
}


def _member_may_not_read(path: str) -> bool:
    """A project-scoped read outside MEMBER_READS. Paths with no id in them are lists, checked for leaks instead."""
    return "{" in path and path not in MEMBER_READS and not path.startswith(
        ("/api/v1/users/", "/api/v1/notifications", "/api/v1/invitations", "/api/v1/me/", "/api/v1/ai/", "/api/v1/system/"))
OK_REFUSALS = {400, 401, 403, 404, 405, 409, 410, 422}


def _sweep(client, db_session, monkeypatch, who):
    monkeypatch.setenv("WIPIT_TEST_SECURITY", "1")
    monkeypatch.setenv("WIPIT_HOSTED", "1")   # as deployed: the judges use the hosted site
    a, alice_id = _signup(client, "Alice")
    b, bob_id = _signup(client, "Bob")
    m, _ = _signup(client, "Mallory")
    ids = _seed(db_session, alice_id, bob_id)
    caller = {"mallory": m, "bob": b}[who]

    problems = []
    ops = sorted(_operations(), key=lambda o: {"GET": 0, "POST": 1, "PUT": 1, "PATCH": 1, "DELETE": 2}.get(o[0], 3))
    for method, path in ops:
        if path.startswith(EXEMPT) and (method, path) not in SELF_SERVICE:
            continue
        if path.endswith("/events/stream"):
            continue   # a live stream never ends; covered by test_stream_tickets
        res = _call(client, method, path, ids, caller)
        text = res.text
        assert "X-WIPIT-Token" not in text, "the sweep must reach the real authorization checks"
        if who == "mallory" and SECRET in text:
            problems.append(f"LEAK {res.status_code} {method} {path}")
        elif who == "bob" and method == "GET" and res.status_code < 300 and _member_may_not_read(path):
            problems.append(f"MEMBER-READ {res.status_code} {method} {path}")
        elif who == "bob" and f"{SECRET} task" in text:
            problems.append(f"MEMBER-SEES-OTHERS-TASK {res.status_code} {method} {path}")
        elif res.status_code < 300 and method != "GET" and (method, path) not in SELF_SERVICE:
            problems.append(f"WRITE {res.status_code} {method} {path}")
        elif res.status_code >= 500:
            problems.append(f"ERROR {res.status_code} {method} {path}")
    return problems, ids, a


def _alice_data_intact(client, alice, ids):
    assert client.get(f"/api/v1/projects/{ids['project_id']}", headers=alice).status_code == 200
    mine = client.get("/api/v1/notifications", headers=alice).json()["items"]
    assert any(n["id"] == ids["notification_id"] and not n.get("read_at") for n in mine), "someone else read it"
    assert client.get(f"/api/v1/tasks/{ids['task_id']}", headers=alice).json()["title"] == f"{SECRET} task"


def test_outsider_cannot_read_or_change_anything_by_editing_urls(client, db_session, monkeypatch):
    problems, ids, alice = _sweep(client, db_session, monkeypatch, "mallory")
    assert not problems, "\n" + "\n".join(problems)
    _alice_data_intact(client, alice, ids)


def test_member_cannot_change_anything_by_editing_urls(client, db_session, monkeypatch):
    problems, ids, alice = _sweep(client, db_session, monkeypatch, "bob")
    assert not problems, "\n" + "\n".join(problems)
    _alice_data_intact(client, alice, ids)
