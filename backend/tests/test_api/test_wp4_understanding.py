"""WP4 + WP6 v1 (improve02 §6, §7, §11.2, §11.4): two-pass understanding, coverage gates, assignment."""
import json
import subprocess
from pathlib import Path
from typing import Dict, List

import pytest

from app.core.ai.types import AIUnavailable, LLMResult
from app.core.assignment import Member, TaskSpec, assign_batch, compute_path_ownership
from app.core.understanding.contracts import (
    DecompositionOutput,
    ExtractedQuestion,
    ExtractedRequirement,
    ExtractionOutput,
    ProposedTask,
)
from app.core.understanding.validation import validate_tasks
from app.models import (
    AIDecision,
    Document,
    OpenQuestion,
    Project,
    ProjectDraft,
    Requirement,
    RequirementTaskLink,
    Task,
    TaskProposal,
)
from app.services.document_service import document_service
from app.services.understanding_service import Scope, understanding_service

SAMPLE_PRD = (Path(__file__).resolve().parents[3] / "docs" / "sample_prd.md").read_text(encoding="utf-8")

SPEC = """# Payments Platform

## Authentication
Users must be able to reset their password via an emailed link that expires after 30 minutes.
The system shall lock an account after five failed login attempts.

## Payments
The API must accept payment requests with an idempotency key so duplicate requests are never charged twice.
Refunds should be processed within one business day of approval by an administrator.
Customers can download a PDF receipt for every completed payment from their account page.
Finance staff need a daily settlement report that lists every payment, refund and failed transaction.
"""


class ScriptedRouter:
    """Returns queued outputs per task; raises AIUnavailable when the queue for a task is empty or None."""

    def __init__(self, script: Dict[str, List]):
        self.script = {k: list(v) for k, v in script.items()}
        self.prompts: Dict[str, List[str]] = {}

    def generate_json(self, task, *, user, **kwargs):
        self.prompts.setdefault(task, []).append(user)
        queue = self.script.get(task) or []
        item = queue.pop(0) if queue else None
        if item is None:
            raise AIUnavailable(task, [{"provider": "local", "outcome": "unavailable"}])
        return LLMResult(data=item, raw_text="{}", provider="local", provider_type="ollama", model="qwen",
                         latency_ms=3, repaired=False, data_egress=False)


@pytest.fixture
def draft(db_session):
    d = ProjectDraft(current_step=4, data=json.dumps({
        "basics": {"name": "Payments", "archetype": "FINTECH"},
        "roster": [
            {"name": "Ali", "email": "ali@acme.com", "role": "BACKEND"},
            {"name": "Sara", "email": "sara@acme.com", "role": "FRONTEND"},
            {"name": "Pam", "email": "pam@acme.com", "role": "PM"},
        ],
    }))
    db_session.add(d)
    db_session.commit()
    return d


def _accepted_doc(db, draft, text=SPEC):
    doc, rejection, _ = document_service.ingest(db, draft_id=draft.id, text=text)
    assert rejection is None
    doc.status = "ACCEPTED"
    db.commit()
    return doc


def _section_ids(db, doc):
    return {s.heading: f"sec_{s.id[:8]}" for s in db.query(Document).get(doc.id).sections}


# ----------------------------------------------------------------------------- Pass A

def test_pass_a_verifies_quotes_retries_once_and_keeps_unverified_separate(db_session, draft):
    doc = _accepted_doc(db_session, draft)
    sec = _section_ids(db_session, doc)
    invented = ExtractedRequirement(statement="Users can export all data as XML.", module="Payments",
                                    quote="Users can export all their data as XML every night", section_id=sec["Payments"])
    first = ExtractionOutput(
        requirements=[
            ExtractedRequirement(statement="Password reset via emailed link expiring after 30 minutes.",
                                 module="Authentication", priority_hint="MUST", section_id=sec["Authentication"],
                                 quote="Users must be able to reset their password via an emailed link that expires after 30 minutes."),
            ExtractedRequirement(statement="Lock account after five failed logins.", module="Authentication",
                                 section_id=sec["Authentication"],
                                 quote="The system shall lock an account after 5 failed login attempts"),   # fuzzy
            invented,
        ],
        open_questions=[ExtractedQuestion(text="Which email provider sends reset links?", severity="BLOCKING",
                                          section_id=sec["Authentication"])],
    )
    retry = ExtractionOutput(requirements=[invented])   # the model insists: still not in the document
    router = ScriptedRouter({"req_extract": [first, retry]})

    summary = understanding_service.extract_requirements(db_session, Scope(draft_id=draft.id), router=router)
    assert summary == {**summary, "requirements": 3, "verified": 1, "verified_fuzzy": 1, "unverified": 1,
                       "open_questions": 1, "engine": "LLM"}
    assert len(router.prompts["req_extract"]) == 2 and "not found verbatim" in router.prompts["req_extract"][1]
    assert "<doc-" in router.prompts["req_extract"][0]                       # untrusted-data wrapping

    reqs = {r.verification: r for r in db_session.query(Requirement).filter(Requirement.draft_id == draft.id)}
    decision = db_session.get(AIDecision, reqs["VERIFIED"].decision_id)
    assert decision.kind == "REQUIREMENT_EXTRACTION" and decision.sources[0]["verification"] == "VERIFIED"
    assert decision.prompt_id == "req_extract"

    confirmed = understanding_service.confirm_verified(db_session, Scope(draft_id=draft.id))
    assert confirmed == 2
    db_session.expire_all()
    assert db_session.get(Requirement, reqs["UNVERIFIED"].id).status == "PROPOSED"   # never auto-included


def test_pass_a_fallback_extracts_real_sentences_only(db_session, draft):
    _accepted_doc(db_session, draft, SAMPLE_PRD)
    summary = understanding_service.extract_requirements(db_session, Scope(draft_id=draft.id), router=ScriptedRouter({}))
    assert summary["engine"] == "HEURISTIC" and summary["requirements"] > 3
    assert summary["unverified"] == 0                                       # verbatim by construction
    req = db_session.query(Requirement).filter(Requirement.draft_id == draft.id).first()
    assert db_session.get(AIDecision, req.decision_id).engine == "HEURISTIC"


def test_duplicates_are_merged_and_can_be_unmerged(db_session, draft):
    doc = _accepted_doc(db_session, draft)
    sec = _section_ids(db_session, doc)
    quote = "Users must be able to reset their password via an emailed link that expires after 30 minutes."
    out = ExtractionOutput(requirements=[
        ExtractedRequirement(statement="Users can reset their password via an emailed link", module="Auth",
                             quote=quote, section_id=sec["Authentication"]),
        ExtractedRequirement(statement="Users can reset their password via emailed link", module="Auth",
                             quote="reset their password via an emailed link that expires after 30 minutes",
                             section_id=sec["Authentication"]),
    ])
    summary = understanding_service.extract_requirements(db_session, Scope(draft_id=draft.id),
                                                         router=ScriptedRouter({"req_extract": [out]}))
    assert summary["merged_duplicates"] == 1
    merged = db_session.query(Requirement).filter(Requirement.status == "MERGED").one()
    survivor = db_session.get(Requirement, merged.merged_into_id)
    assert survivor.extra_citations and survivor.extra_citations[0]["requirement_key"] == merged.key
    understanding_service.unmerge(db_session, merged.id)
    db_session.expire_all()
    assert db_session.get(Requirement, merged.id).status == "PROPOSED"


# ----------------------------------------------------------------------------- Pass B

def _confirmed(db, draft, n_keys=("R-1", "R-2")):
    for i, key in enumerate(n_keys):
        db.add(Requirement(draft_id=draft.id, key=key, statement=f"Requirement {key}", module="Payments" if i else "Auth",
                           status="CONFIRMED", verification="VERIFIED", quote=f"quote {key}"))
    db.commit()


def test_pass_b_repairs_validates_and_links_dependencies(db_session, draft):
    _confirmed(db_session, draft)
    bad = DecompositionOutput(tasks=[ProposedTask(title="Do auth things", requirement_keys=["R-99"],
                                                  acceptance_criteria=["only one"])])
    fixed_auth = DecompositionOutput(tasks=[
        ProposedTask(title="Implement password reset endpoint", requirement_keys=["R-1"], target_role="BACKEND",
                     acceptance_criteria=["Link expires after 30 minutes", "Link is single-use"],
                     skill_tags=["backend"], depends_on_titles=["Set up email delivery"]),
        ProposedTask(title="Set up email delivery", requirement_keys=["R-1"], target_role="BACKEND",
                     acceptance_criteria=["SMTP credentials configured", "Test email delivered"],
                     depends_on_titles=["Implement password reset endpoint"]),      # cycle
    ])
    payments = DecompositionOutput(tasks=[
        ProposedTask(title="Build payment receipt page", requirement_keys=["R-2"], target_role="FRONTEND",
                     acceptance_criteria=["Receipt lists amount", "PDF download works"]),
    ])
    router = ScriptedRouter({"decompose": [bad, fixed_auth, payments]})
    summary = understanding_service.decompose(db_session, Scope(draft_id=draft.id), router=router)

    assert summary["proposals"] == 3 and summary["coverage"]["percent"] == 100.0
    assert "problems" in router.prompts["decompose"][1]                      # the one repair retry
    proposals = {p.title: p for p in db_session.query(TaskProposal).filter(TaskProposal.draft_id == draft.id)}
    reset, email = proposals["Implement password reset endpoint"], proposals["Set up email delivery"]
    assert reset.depends_on == [email.id] and email.depends_on == []           # cycle broken on one side
    assert any("circular" in i for i in email.issues + reset.issues)
    assert db_session.get(AIDecision, reset.decision_id).kind == "TASK_DECOMPOSITION"

    # Assignment v1: role-based (no repo, no skills, no capacity: those factors are "not available")
    assert reset.assignee_ref == "ali@acme.com"
    assert proposals["Build payment receipt page"].assignee_ref == "sara@acme.com"
    assignment = db_session.get(AIDecision, reset.assignment_decision_id)
    names = {s["name"]: s for s in assignment.signals}
    assert names["role_fit"]["value"] == 1.0
    for unavailable in ("code_ownership", "skill_match", "workload_headroom", "seniority_fit"):
        assert names[unavailable]["value"] is None
    assert all(a["name"] != "Pam" for a in assignment.alternatives)        # PM excluded from code tasks


def test_pass_b_fallback_one_task_per_requirement(db_session, draft):
    _confirmed(db_session, draft)
    summary = understanding_service.decompose(db_session, Scope(draft_id=draft.id), router=ScriptedRouter({}))
    assert summary["engine"] == "HEURISTIC" and summary["proposals"] == 2
    p = db_session.query(TaskProposal).filter(TaskProposal.draft_id == draft.id).first()
    assert any("Fallback" in i for i in p.issues)


def test_validation_rules():
    tasks = [
        ProposedTask(title="Task A", requirement_keys=["R-1", "R-X"], acceptance_criteria=["a", "b", "c", "d", "e", "f"],
                     depends_on_titles=["Unknown task"]),
        ProposedTask(title="Task A", requirement_keys=["R-1"], acceptance_criteria=["x", "y"]),   # duplicate title
        ProposedTask(title="Task B", requirement_keys=[], acceptance_criteria=["z" * 300, "w"]),
    ]
    out = validate_tasks(tasks, {"R-1"})
    assert [v.task.title for v in out] == ["Task A", "Task B"]
    a, b = out
    assert len(a.task.acceptance_criteria) == 5 and any("R-X" in i for i in a.issues)
    assert a.depends_on_titles == [] and any("Unknown task" in i for i in a.issues)
    assert any("untraced" in i for i in b.issues) and len(b.task.acceptance_criteria[0]) <= 201


# ----------------------------------------------------------------------------- assignment (§11.4)

def test_unassigned_when_no_role_fits_and_balance_guard():
    members = [Member(ref="a", name="A", role="BACKEND"), Member(ref="b", name="B", role="BACKEND"),
               Member(ref="f", name="F", role="FRONTEND")]
    devops = assign_batch([TaskSpec("Set up CI", "DEVOPS", [], [], "M", "MEDIUM")], [members[2]], {})
    assert devops[0].chosen is None and "No strong match" in devops[0].note

    tasks = [TaskSpec(f"Backend {i}", "BACKEND", [], [], "M", "MEDIUM") for i in range(6)]
    picks = [s.chosen.member.ref for s in assign_batch(tasks, members, {})]
    assert picks.count("a") >= 2 and picks.count("b") >= 2               # not all on one person


def test_code_ownership_from_git_history(tmp_path):
    repo = tmp_path / "own"
    repo.mkdir()

    def commit(email, path):
        f = repo / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f.read_text() + "x\n" if f.exists() else "x\n", encoding="utf-8")
        subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
        subprocess.run(["git", "-c", f"user.email={email}", "-c", "user.name=Dev", "commit", "-m", "c"],
                       cwd=repo, check=True, capture_output=True)

    subprocess.run(["git", "init", "-b", "main"], cwd=repo, check=True, capture_output=True)
    for _ in range(3):
        commit("ali@acme.com", "backend/api/pay.py")
    commit("sara@acme.com", "frontend/src/App.tsx")
    ownership = compute_path_ownership(str(repo))
    assert ownership["backend/api"]["ali@acme.com"] == pytest.approx(1.0)

    members = [Member(ref="ali", name="Ali", role="FULLSTACK", identities={"ali@acme.com"}),
               Member(ref="sara", name="Sara", role="FULLSTACK", identities={"sara@acme.com"})]
    pick = assign_batch([TaskSpec("Payments API", "BACKEND", [], ["backend/api/"], "M", "HIGH")], members, ownership)[0]
    assert pick.chosen.member.ref == "ali"
    own = next(s for s in pick.chosen.signals if s["name"] == "code_ownership")
    assert own["value"] == pytest.approx(1.0) and "backend/api" in own["explanation"]


# ----------------------------------------------------------------------------- gates, commit, onboarding

def test_commit_gates_then_tasks_with_keys_links_and_dependencies(db_session):
    project = Project(name="Pay Hub", settings_json="{}")
    db_session.add(project)
    db_session.commit()
    scope = Scope(project_id=project.id)
    req = Requirement(project_id=project.id, key="R-1", statement="Reset password", status="CONFIRMED",
                      verification="VERIFIED", quote="q")
    db_session.add(req)
    db_session.add(OpenQuestion(project_id=project.id, text="Which provider?", severity="BLOCKING", status="OPEN"))
    a = TaskProposal(project_id=project.id, title="API", requirement_keys=["R-1"], acceptance_criteria=["a", "b"], ordinal=0)
    b = TaskProposal(project_id=project.id, title="Untraced thing", requirement_keys=[], acceptance_criteria=["a", "b"], ordinal=1)
    db_session.add_all([a, b])
    db_session.commit()

    with pytest.raises(ValueError, match="blocking"):
        understanding_service.commit_backlog(db_session, project.id)
    q = db_session.query(OpenQuestion).one()
    understanding_service.update_question(db_session, q.id, "ANSWERED", "SendGrid")
    with pytest.raises(ValueError, match="Untraced thing"):
        understanding_service.commit_backlog(db_session, project.id)

    b.pm_added = True
    b.depends_on = [a.id]
    db_session.commit()
    ids = understanding_service.commit_backlog(db_session, project.id)
    tasks = {t.title: t for t in db_session.query(Task).filter(Task.id.in_(ids))}
    assert {t.key for t in tasks.values()} == {"PH-1", "PH-2"}
    assert json.loads(tasks["Untraced thing"].blocked_by) == [tasks["API"].id]
    assert db_session.query(RequirementTaskLink).filter(RequirementTaskLink.task_id == tasks["API"].id).count() == 1


def test_onboarding_commits_draft_proposals_with_roster_assignees(db_session, draft):
    from app.schemas.onboarding import OnboardingLaunchRequest, OnboardingRosterMember
    from app.services.onboarding_service import onboarding_service

    doc = _accepted_doc(db_session, draft)
    db_session.add(Requirement(draft_id=draft.id, key="R-1", statement="Reset password", status="CONFIRMED",
                               verification="VERIFIED", quote="q"))
    db_session.add(TaskProposal(draft_id=draft.id, title="Password reset API", requirement_keys=["R-1"],
                                acceptance_criteria=["a", "b"], assignee_ref="ali@acme.com", assignee_name="Ali"))
    db_session.commit()

    req = OnboardingLaunchRequest(
        draft_id=draft.id, basics={"name": "Payments"}, codebase={}, backlog=[], automation={},
        roster=[OnboardingRosterMember(name="Ali", email="ali@acme.com", role="BACKEND")],
    )
    res = onboarding_service.launch_onboarding(db_session, req)
    task = db_session.query(Task).filter(Task.project_id == res.project_id).one()
    assert task.title == "Password reset API" and task.assigned_to is not None
    assert db_session.get(Document, doc.id).project_id == res.project_id
    assert db_session.query(Requirement).filter(Requirement.project_id == res.project_id).count() == 1
