"""WP1 (improve02): AIDecision records, trust-level gating; a suggestion waits in In Review, never in Done."""
import json
import subprocess
from pathlib import Path

import pytest

from app.core.embeddings import CandidateTask
from app.core.intent_extractor import CommitIntent
from app.core.reconciler import ReconciliationResult
from app.core.trust import gate_commit_match
from app.models import AIDecision, Project, ProjectRepository, Reconciliation, Repository, Task
from app.services.decision_resolution import resolve_decision
from app.services.reconciliation_service import ReconciliationService


# ----------------------------------------------------------------------------- gate rules

@pytest.mark.parametrize("level,rec,current,engine,on_default,expected", [
    ("SHADOW", "IN_REVIEW", "TO_DO", "LLM", True, "SUGGEST"),
    ("SHADOW", "DONE", "IN_REVIEW", "LLM", True, "SUGGEST"),
    ("ASSISTED", "IN_REVIEW", "TO_DO", "LLM", True, "AUTO_APPLY"),
    ("ASSISTED", "IN_REVIEW", "IN_REVIEW", "LLM", True, "SUGGEST"),   # not "starting work"
    ("ASSISTED", "DONE", "IN_REVIEW", "LLM", True, "SUGGEST"),
    ("AUTONOMOUS", "DONE", "IN_REVIEW", "LLM", True, "AUTO_APPLY"),
    ("AUTONOMOUS", "DONE", "IN_REVIEW", "LLM", False, "SUGGEST"),     # off the default branch
    ("AUTONOMOUS", "IN_REVIEW", "TO_DO", "HEURISTIC", True, "SUGGEST"),  # fallback never auto
    ("BOGUS", "IN_REVIEW", "TO_DO", "LLM", True, "SUGGEST"),          # unknown level = shadow
])
def test_gate_rules(level, rec, current, engine, on_default, expected):
    gate = gate_commit_match(trust_level=level, reconciler_action="AUTO_APPLY", recommended_status=rec,
                             current_status=current, engine=engine, on_default_branch=on_default)
    assert gate.action == expected
    assert gate.reason


def test_gate_below_threshold_is_suggestion_and_no_change_is_ignored():
    assert gate_commit_match(trust_level="AUTONOMOUS", reconciler_action="FLAG_FOR_REVIEW",
                             recommended_status="DONE", current_status="TO_DO", engine="LLM",
                             on_default_branch=True).action == "SUGGEST"
    assert gate_commit_match(trust_level="AUTONOMOUS", reconciler_action="IGNORE",
                             recommended_status="NO_CHANGE", current_status="TO_DO", engine="LLM",
                             on_default_branch=True).action == "IGNORE"


# ----------------------------------------------------------------------------- pipeline integration

def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=Dev", "-c", "user.email=dev@example.com", *args],
                          cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


class _FakeIntent:
    def extract_intent(self, meta, sanitized, changed_files):
        return CommitIntent(primary_intent="Adds password reset endpoint", technical_tags=["auth"],
                            scope="BACKEND", progress_indicator="NEW_FEATURE", changed_entities=["reset"])


class _FakeReconciler:
    def __init__(self, recommended="IN_REVIEW", engine="LLM", confidence=0.95):
        self.recommended, self.engine, self.confidence = recommended, engine, confidence

    def reconcile_multi(self, commit_metadata, intent, active_tasks, **kwargs):
        task: CandidateTask = active_tasks[0]
        return [ReconciliationResult(
            matched_task=task, action="AUTO_APPLY", previous_status=task.status,
            recommended_status=self.recommended, confidence_score=self.confidence, stage1_score=0.8,
            reasoning="Implements the reset endpoint.", is_auto_applied=True, engine=self.engine,
            judge_match=True, judge_confidence=0.95,
            alternatives=[{"task_id": "other", "title": "Login rate limit", "similarity": 0.4}],
        )]


@pytest.fixture
def board(db_session, tmp_path):
    def build(trust_level: str):
        repo_path = tmp_path / f"repo_{trust_level.lower()}"
        repo_path.mkdir()
        _git(repo_path, "init", "-b", "main")
        (repo_path / "reset.py").write_text("def reset(): pass\n", encoding="utf-8")
        _git(repo_path, "add", ".")
        _git(repo_path, "commit", "-m", "add reset endpoint")
        sha = _git(repo_path, "rev-parse", "HEAD")

        repo = Repository(name=repo_path.name, local_path=str(repo_path.resolve()), default_branch="main")
        project = Project(name=f"p-{trust_level}", settings_json=json.dumps({"trust_level": trust_level}))
        db_session.add_all([repo, project])
        db_session.flush()
        db_session.add(ProjectRepository(project_id=project.id, repo_id=repo.id, is_primary=True,
                                         tracked_branches=json.dumps(["main"])))
        task = Task(project_id=project.id, repo_id=repo.id, title="Password reset endpoint", status="TO_DO",
                    acceptance_criteria=json.dumps(["Sends reset email"]))
        db_session.add(task)
        db_session.commit()
        return repo, task, sha
    return build


def _process(db_session, repo, sha, **fake):
    service = ReconciliationService(intent_extractor=_FakeIntent(), reconciler=_FakeReconciler(**fake))
    return service.process_commit(db_session, commit_sha=sha, repo_path=repo.local_path, branch="main")


def test_shadow_mode_suggests_and_card_waits_in_review(db_session, board):
    repo, task, sha = board("SHADOW")
    result = _process(db_session, repo, sha)

    db_session.expire_all()
    assert result["action"] == "SUGGEST"
    assert db_session.get(Task, task.id).status == "IN_REVIEW"        # waiting for the PM
    recon = db_session.query(Reconciliation).filter(Reconciliation.task_id == task.id).one()
    assert recon.is_approved is None and (recon.previous_status, recon.new_status) == ("TO_DO", "IN_REVIEW")
    decision = db_session.get(AIDecision, recon.decision_id)
    assert decision.kind == "COMMIT_MATCH" and decision.status == "PROPOSED"
    assert decision.engine == "LLM" and decision.prompt_id == "commit_judge"
    assert decision.alternatives[0]["task_id"] == "other"
    names = {s["name"]: s for s in decision.signals}
    # task unassigned -> author signal is "not available", never a made-up number
    assert names["author_is_assignee"]["value"] is None
    assert "Shadow" in decision.output["gate_reason"]


def test_assisted_mode_auto_applies_start_of_work(db_session, board):
    repo, task, sha = board("ASSISTED")
    result = _process(db_session, repo, sha)
    db_session.expire_all()
    assert result["action"] == "AUTO_APPLY"
    assert db_session.get(Task, task.id).status == "IN_REVIEW"
    recon = db_session.query(Reconciliation).filter(Reconciliation.task_id == task.id).one()
    assert db_session.get(AIDecision, recon.decision_id).status == "APPLIED"


def test_heuristic_engine_is_never_auto_applied(db_session, board):
    repo, task, sha = board("AUTONOMOUS")
    _process(db_session, repo, sha, recommended="DONE", engine="HEURISTIC")
    db_session.expire_all()
    assert db_session.get(Task, task.id).status == "IN_REVIEW"   # never Done without a person
    recon = db_session.query(Reconciliation).filter(Reconciliation.task_id == task.id).one()
    assert recon.is_auto_applied is False and recon.is_approved is None


def test_accepting_decision_moves_card_and_undo_restores(db_session, board):
    repo, task, sha = board("SHADOW")
    _process(db_session, repo, sha, recommended="DONE")
    recon = db_session.query(Reconciliation).filter(Reconciliation.task_id == task.id).one()

    decision = resolve_decision(db_session, recon.decision_id, "ACCEPT", actor="pm-1", note="Looks right")
    db_session.expire_all()
    assert decision.status == "ACCEPTED" and decision.human_actor == "pm-1"
    assert db_session.get(Task, task.id).status == "DONE"

    with pytest.raises(ValueError):  # double review is refused
        resolve_decision(db_session, recon.decision_id, "ACCEPT")

    undone = resolve_decision(db_session, recon.decision_id, "UNDO")
    db_session.expire_all()
    assert undone.status == "UNDONE"
    assert db_session.get(Task, task.id).status == "TO_DO"


def test_rejecting_decision_sends_the_card_back(db_session, board, client):
    repo, task, sha = board("SHADOW")
    _process(db_session, repo, sha)
    recon = db_session.query(Reconciliation).filter(Reconciliation.task_id == task.id).one()

    res = client.post(f"/api/v1/decisions/{recon.decision_id}/resolve", json={"action": "REJECT"})
    assert res.status_code == 200 and res.json()["status"] == "REJECTED"
    assert res.json()["reconciliation_id"] == recon.id
    db_session.expire_all()
    assert db_session.get(Task, task.id).status == "TO_DO"

    listed = client.get(f"/api/v1/decisions?project_id={task.project_id}&kind=COMMIT_MATCH").json()
    assert [d["id"] for d in listed] == [recon.decision_id]


def test_new_projects_default_to_shadow(client, db_session):
    from app.services.settings_resolver import ProjectSettingsResolver

    res = client.post("/api/v1/projects", json={"name": "Fresh"})
    assert res.status_code == 201
    project = db_session.get(Project, res.json()["id"])
    assert json.loads(project.settings_json)["trust_level"] == "SHADOW"
    assert ProjectSettingsResolver.resolve(project).trust_level == "SHADOW"

    # A project row with no stored level (e.g. created directly) is also treated as SHADOW.
    bare = Project(name="bare", settings_json="{}")
    db_session.add(bare)
    db_session.commit()
    assert ProjectSettingsResolver.resolve(bare).trust_level == "SHADOW"


# ----------------------------------------------------------------------------- onboarding contract

def test_onboarding_defaults_to_shadow_and_reads_wizard_shapes(db_session, tmp_path, monkeypatch):
    from app.schemas.onboarding import OnboardingLaunchRequest
    from app.services.onboarding_service import onboarding_service
    from app.services import onboarding_service as onboarding_module

    repo_path = tmp_path / "wizard_repo"
    repo_path.mkdir()
    _git(repo_path, "init", "-b", "main")
    _git(repo_path, "commit", "--allow-empty", "-m", "init")

    queued = []
    monkeypatch.setattr(onboarding_module.job_worker, "enqueue",
                        lambda db, job_type, payload, **kw: queued.append((job_type, payload)) or type("J", (), {"id": "j"})())

    req = OnboardingLaunchRequest(
        basics={"name": "Wizard"},
        codebase={"path_or_url": str(repo_path), "install_hook": False, "history_baseline": "LAST_100"},
        roster=[], backlog=[],
        # exactly what the wizard sends: thresholds nested under "overrides", no trust_level
        automation={"preset": "BALANCED", "overrides": {"review_flag_threshold": 0.7}},
    )
    res = onboarding_service.launch_onboarding(db_session, req)
    stored = json.loads(db_session.get(Project, res.project_id).settings_json)
    assert stored["trust_level"] == "SHADOW"
    assert stored["review_flag_threshold"] == 0.7          # nested override honoured
    history = [p for t, p in queued if t == "IMPORT_HISTORY"]
    assert history and history[0]["count"] == 50           # LAST_100 capped at 50
