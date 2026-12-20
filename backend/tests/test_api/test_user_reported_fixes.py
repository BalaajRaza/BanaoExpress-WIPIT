"""Regressions for issues found in manual testing (classification of real PRDs, LaTeX in output, resuming jobs)."""
import pytest

from app.core.ingestion.classify import HeuristicVerdict, ModelClassification, combine
from app.core.text_cleanup import plain_text
from app.models import AIDecision, Job, ProjectDraft
from app.services.document_service import document_service
from tests.test_api.test_wp3_ingestion import SAMPLE_PRD, StubRouter


# ----------------------------------------------------------------------------- LaTeX / Markdown cleanup

@pytest.mark.parametrize("raw,clean", [
    (r"invariant $\sum \text{Debits} - \sum \text{Credits} = 0$ across entries",
     "invariant Σ Debits - Σ Credits = 0 across entries"),
    ("invariant $\text{Debits} = \text{Credits}$ holds", "invariant Debits = Credits holds"),   # JSON-damaged \t
    (r"latency $< 45\text{ms}$ with **strict** rejection", "latency < 45ms with strict rejection"),
    (r"ratio $\frac{a}{b} \leq 0.5$", "ratio a/b ≤ 0.5"),
    (r"\(x^2 \cdot y\)", "x² · y"),
    ("costs $5 and $10 per seat", "costs $5 and $10 per seat"),                                   # money, not math
    (r"files under C:\Users\dev stay", r"files under C:\Users\dev stay"),                        # unknown commands kept
    ("plain `code` text", "plain `code` text"),
], ids=["sum", "escape-damage", "units-bold", "frac", "inline-parens", "money", "windows-path", "plain"])
def test_plain_text(raw, clean):
    assert plain_text(raw) == clean


def test_plain_text_handles_empty():
    assert plain_text("") == "" and plain_text(None) is None


# ----------------------------------------------------------------------------- classification

def _heur(cls):
    return HeuristicVerdict(cls, "requirements" if cls == "REQUIREMENTS" else "other", 9.1, {}, [])


@pytest.mark.parametrize("model_cls,category,status,agreement", [
    ("NOT_A_SPEC", "other", "ACCEPTED", "rules_decided"),         # small model calls a technical PRD "other"
    ("NOT_A_SPEC", "code", "ACCEPTED", "rules_decided"),
    ("PARTIAL", "meeting_notes", "ACCEPTED", "rules_decided"),
    ("NOT_A_SPEC", "invoice", "NEEDS_CONFIRMATION", "disagree"),  # a named non-spec kind still asks the PM
    ("NOT_A_SPEC", "marketing", "NEEDS_CONFIRMATION", "disagree"),
])
def test_strong_rules_beat_a_vague_model_verdict(model_cls, category, status, agreement):
    verdict = combine(_heur("REQUIREMENTS"), ModelClassification(classification=model_cls, category=category))
    assert verdict["status"] == status and verdict["agreement"] == agreement


def test_unknown_rules_still_ask_when_the_model_says_not_a_spec():
    verdict = combine(_heur("UNKNOWN"), ModelClassification(classification="NOT_A_SPEC", category="other"))
    assert verdict["status"] == "NEEDS_CONFIRMATION"


@pytest.fixture
def draft(db_session):
    d = ProjectDraft(current_step=4, data="{}")
    db_session.add(d)
    db_session.commit()
    return d


def test_sample_prd_is_accepted_even_when_the_model_says_other(db_session, draft):
    doc, rejection, _ = document_service.ingest(db_session, draft_id=draft.id, data=SAMPLE_PRD, filename="sample_prd.md")
    assert rejection is None
    doc = document_service.classify(
        db_session, doc.id, router=StubRouter(ModelClassification(classification="NOT_A_SPEC", category="other")))
    assert doc.status == "ACCEPTED" and doc.classification == "REQUIREMENTS"
    decision = db_session.get(AIDecision, doc.decision_id)
    assert decision.output["agreement"] == "rules_decided"
    note = next(s for s in decision.signals if s["name"] == "model_classification")
    assert "rules decided" in note["explanation"]


# ----------------------------------------------------------------------------- resuming long jobs

def test_status_reports_running_job_and_extract_is_not_started_twice(client, draft):
    status = client.get("/api/v1/understanding/status", params={"draft_id": draft.id}).json()
    assert status["active_jobs"] == {"extract": None, "decompose": None}

    first = client.post("/api/v1/requirements/extract", json={"draft_id": draft.id}).json()
    assert first["status"] == "ACCEPTED"
    again = client.post("/api/v1/requirements/extract", json={"draft_id": draft.id}).json()
    assert again == {"status": "ALREADY_RUNNING", "job_id": first["job_id"]}

    status = client.get("/api/v1/understanding/status", params={"draft_id": draft.id}).json()
    assert status["active_jobs"]["extract"] == first["job_id"]   # the UI re-attaches to this job


def test_running_job_for_another_scope_is_not_reused(client, db_session, draft):
    other = ProjectDraft(current_step=4, data="{}")
    db_session.add(other)
    db_session.commit()
    a = client.post("/api/v1/requirements/extract", json={"draft_id": draft.id}).json()
    b = client.post("/api/v1/requirements/extract", json={"draft_id": other.id}).json()
    assert a["job_id"] != b["job_id"] and b["status"] == "ACCEPTED"
    assert db_session.query(Job).filter(Job.job_type == "EXTRACT_REQUIREMENTS").count() == 2


# ----------------------------------------------------------------------------- project deletion

def test_deleting_a_project_with_planned_work_removes_it_and_cancels_queued_jobs(client, db_session):
    import json
    from app.models import Document, Project, Requirement, Task
    from app.services.understanding_service import understanding_service
    from app.models import TaskProposal

    project = Project(name="Pay Hub", settings_json="{}")
    db_session.add(project)
    db_session.commit()
    db_session.add(Requirement(project_id=project.id, key="R-1", statement="Reset password", status="CONFIRMED",
                               verification="VERIFIED", quote="q"))
    db_session.add(TaskProposal(project_id=project.id, title="API", requirement_keys=["R-1"],
                                acceptance_criteria=["a", "b"], ordinal=0))
    db_session.commit()
    task_ids = understanding_service.commit_backlog(db_session, project.id)
    doc, _, _ = document_service.ingest(db_session, project_id=project.id, data=SAMPLE_PRD, filename="prd.md")
    queued = Job(job_type="EXTRACT_REQUIREMENTS", status="QUEUED", project_id=project.id,
                 payload=json.dumps({"project_id": project.id}))
    db_session.add(queued)
    db_session.commit()
    pid, job_id = project.id, queued.id

    res = client.delete(f"/api/v1/projects/{pid}")
    assert res.status_code == 204
    db_session.expire_all()
    assert db_session.get(Project, pid) is None
    assert db_session.query(Task).filter(Task.id.in_(task_ids)).count() == 0
    assert db_session.query(Document).filter(Document.project_id == pid).count() == 0
    job = db_session.get(Job, job_id)
    assert job.status == "FAILED" and job.error == "Project was deleted"
    assert client.delete(f"/api/v1/projects/{pid}").status_code == 404


# ----------------------------------------------------------------------------- shutdown

def test_event_bus_close_ends_open_streams():
    import asyncio
    from app.services.event_bus import EventBus

    async def run():
        bus = EventBus()
        received = []

        async def consume():
            async for msg in bus.subscribe():
                received.append(msg)

        task = asyncio.create_task(consume())
        await asyncio.sleep(0.05)
        bus.close()
        await asyncio.wait_for(task, timeout=2)   # used to wait forever (Ctrl+C hung on open streams)
        return received

    assert asyncio.run(run())[0].startswith("event: connected")


# ----------------------------------------------------------------------------- structured PRDs without an AI model

STRUCTURED_PRD = """# TaskFlow PRD

## 4. Detailed Functional Requirements

#### Task 1.1: Implement User Authentication and JWT Token Lifecycle
* **Target Role:** BACKEND
* **Priority:** CRITICAL
* **Description:** Implement robust authentication endpoints (/api/v1/auth/signup, /api/v1/auth/login) issuing signed HS256 JWT tokens.
* **Acceptance Criteria:**
  - Securely hash passwords using bcrypt or salted PBKDF2 before database persistence.
  - Return access token with subject claim (user_id) and expiration timestamp.
  - Reject expired or tampered JWT tokens with HTTP 401 Unauthorized.

#### Task 2.2: Implement Git Hook Auto-Installer
* **Target Role:** DEVOPS
* **Priority:** MEDIUM
* **Description:** Provide automated CLI command to install post-commit hooks into tracked local Git repositories.
* **Acceptance Criteria:**
  - Write executable post-commit script in target .git/hooks/ directory.
  - Safely preserve existing hooks by chaining or backing up pre-existing scripts.

## 5. Non-Functional Requirements
* **Performance:** Commit ingestion and semantic reconciliation completed within <1.5s per commit.
* **Security:** No plain-text credentials stored; tokens strictly validated on protected endpoints.
"""


class _NoModel:
    """A router where every provider fails, as when cloud is not allowed and the local model times out."""
    def generate_json(self, task, **kwargs):
        from app.core.ai.types import AIUnavailable
        raise AIUnavailable(task, [{"provider": "gemini", "outcome": "skipped: project has not consented to cloud use"},
                                   {"provider": "local", "outcome": "unavailable (Ollama generation timed out after 120.0s)"}])


def test_structured_prd_without_a_model_gives_verified_requirements_and_real_tasks(db_session):
    from app.models import Project, Requirement, TaskProposal
    from app.services.understanding_service import Scope, understanding_service
    project = Project(name="Task Flow", settings_json="{}")
    db_session.add(project)
    db_session.commit()
    doc, rejection, _ = document_service.ingest(db_session, project_id=project.id, text=STRUCTURED_PRD)
    assert rejection is None
    doc.status = "ACCEPTED"
    db_session.commit()
    scope = Scope(project_id=project.id)

    summary = understanding_service.extract_requirements(db_session, scope, router=_NoModel())
    assert summary["engine"] == "HEURISTIC"
    assert any("not allowed for this project" in r for r in summary["fallback_reasons"])
    assert any("too slow" in r for r in summary["fallback_reasons"])
    reqs = db_session.query(Requirement).filter(Requirement.project_id == project.id).all()
    assert len(reqs) == 4                                             # 2 tasks + 2 non-functional items
    assert all(r.verification == "VERIFIED" for r in reqs)            # verbatim from the document
    assert {r.kind for r in reqs} == {"FUNCTIONAL", "NON_FUNCTIONAL"}

    understanding_service.confirm_verified(db_session, scope)
    understanding_service.decompose(db_session, scope, router=_NoModel())
    proposals = {p.title: p for p in db_session.query(TaskProposal).filter(TaskProposal.project_id == project.id)}
    auth = proposals["Implement User Authentication and JWT Token Lifecycle"]
    assert (auth.priority, auth.target_role) == ("CRITICAL", "BACKEND")
    assert auth.acceptance_criteria[0] == "Securely hash passwords using bcrypt or salted PBKDF2 before database persistence."
    assert len(auth.acceptance_criteria) == 3
    hooks = proposals["Implement Git Hook Auto-Installer"]
    assert (hooks.priority, hooks.target_role) == ("MEDIUM", "DEVOPS")
    assert not any("*" in c for p in proposals.values() for c in p.acceptance_criteria)


def test_quotes_verify_against_headings_and_ignore_markdown():
    from app.core.understanding.quotes import verify_quote
    source = "Task 1.1: Implement User Authentication and JWT Token Lifecycle\n* **Description:** Issue signed tokens."
    assert verify_quote("Implement user authentication and JWT token lifecycle.", source).verification == "VERIFIED"
    assert verify_quote("Description: Issue signed tokens", source).verification == "VERIFIED"
    assert verify_quote("Store passwords in plain text for speed", source).verification == "UNVERIFIED"


def test_status_says_which_model_reads_documents(client, db_session):
    from app.models import Project
    project = Project(name="Consent", settings_json="{}")
    db_session.add(project)
    db_session.commit()
    ai = client.get("/api/v1/understanding/status", params={"project_id": project.id}).json()["ai"]
    assert ai["cloud_documents_allowed"] is False
    assert set(ai) == {"cloud_provider", "local_provider", "cloud_documents_allowed"}


# ----------------------------------------------------------------------------- team added after planning

def test_owners_can_be_suggested_after_the_team_is_added_without_replanning(client, db_session):
    from app.models import AIDecision, Project, TaskProposal
    project = Project(name="No Team Yet", settings_json="{}")
    db_session.add(project)
    db_session.commit()
    pid = project.id
    for i, (title, role) in enumerate([("Build login API", "BACKEND"), ("Build sign-in page", "FRONTEND"),
                                       ("Set up deploy pipeline", "DEVOPS")]):
        db_session.add(TaskProposal(project_id=pid, title=title, target_role=role, requirement_keys=["R-1"],
                                    acceptance_criteria=["a", "b"], ordinal=i))
    db_session.commit()

    # Nobody on the team: nothing to suggest, and nothing is lost.
    assert client.get("/api/v1/backlog/members", params={"project_id": pid}).json() == []
    res = client.post("/api/v1/backlog/proposals/suggest-owners", json={"project_id": pid}).json()
    assert res == {"updated": 0, "kept": 0, "unassigned": 3, "members": 0}

    # The PM picks an owner by hand for one task before adding the rest of the team.
    pam = client.post(f"/api/v1/projects/{pid}/members", json={"email": "pam@acme.com", "name": "Pam", "project_role": "DEVOPS"})
    assert pam.status_code in (200, 201), pam.text
    pam_ref = next(m["ref"] for m in client.get("/api/v1/backlog/members", params={"project_id": pid}).json())
    deploy = db_session.query(TaskProposal).filter_by(project_id=pid, title="Set up deploy pipeline").one()
    assert client.patch(f"/api/v1/backlog/proposals/{deploy.id}",
                        json={"assignee_ref": pam_ref, "assignee_name": "Pam"}).status_code == 200

    for email, name, role in [("ali@acme.com", "Ali", "BACKEND"), ("sara@acme.com", "Sara", "FRONTEND")]:
        client.post(f"/api/v1/projects/{pid}/members", json={"email": email, "name": name, "project_role": role})
    members = client.get("/api/v1/backlog/members", params={"project_id": pid}).json()
    assert {m["name"] for m in members} == {"Pam", "Ali", "Sara"}

    res = client.post("/api/v1/backlog/proposals/suggest-owners", json={"project_id": pid}).json()
    assert res["updated"] == 2 and res["kept"] == 1 and res["members"] == 3
    db_session.expire_all()
    owners = {p.title: p.assignee_name for p in db_session.query(TaskProposal).filter_by(project_id=pid)}
    assert owners == {"Build login API": "Ali", "Build sign-in page": "Sara", "Set up deploy pipeline": "Pam"}
    # The plan itself is untouched, and each new suggestion is explained.
    login = db_session.query(TaskProposal).filter_by(project_id=pid, title="Build login API").one()
    assert login.acceptance_criteria == ["a", "b"] and login.requirement_keys == ["R-1"]
    assert db_session.get(AIDecision, login.assignment_decision_id).kind == "ASSIGNMENT"

    # Running it again replaces only untouched suggestions (no duplicates, nothing a person chose).
    again = client.post("/api/v1/backlog/proposals/suggest-owners", json={"project_id": pid}).json()
    assert again["kept"] == 1 and again["updated"] == 2


# ----------------------------------------------------------------------------- one role list everywhere

def test_team_list_survives_qa_design_and_free_text_roles(client, db_session):
    from app.models import User
    db_session.add_all([User(name="Balaaj", email="qa@acme.com", role="QA"),
                        User(name="Dina", email="design@acme.com", role="DESIGN"),
                        User(name="Old Row", email="old@acme.com", role="Senior QA Engineer")])
    db_session.commit()
    res = client.get("/api/v1/users")
    assert res.status_code == 200, res.text          # used to be a 500, which emptied the Team page
    roles = {u["email"]: u["role"] for u in res.json()}
    assert roles["qa@acme.com"] == "QA" and roles["design@acme.com"] == "DESIGN"
    assert roles["old@acme.com"] == "QA"              # free text is mapped, never fails the listing

    created = client.post("/api/v1/users", json={"name": "Tess", "email": "tess@acme.com", "role": "QA"})
    assert created.status_code in (200, 201), created.text


def test_normalize_role():
    from app.core.roles import normalize_role
    assert [normalize_role(r) for r in ["backend engineer", "SRE", "Product Manager", "ux designer", None, "???"]] == \
        ["BACKEND", "DEVOPS", "PM", "DESIGN", "FULLSTACK", "FULLSTACK"]
