"""WP7 (improve02 §8): per-criterion judge, composite confidence, accumulated evidence, calibration, trust proposals."""
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.core.ai.types import AIUnavailable, LLMResult
from app.core.confidence import composite, rescale_similarity, suggest_status
from app.core.diff_hunks import parse_hunks
from app.core.intent_extractor import CommitIntent
from app.core.judge_v2 import CriterionVerdict, Evidence, JudgeV2Output, verify_verdicts
from app.core.reconciler import SemanticReconciler
from app.models import AIDecision, Project, ProjectRepository, Reconciliation, Repository, Task, TaskCriteriaEvidence
from app.services import calibration_service
from app.services.decision_resolution import resolve_decision
from app.services.reconciliation_service import ReconciliationService

DIFF = """diff --git a/backend/auth/reset.py b/backend/auth/reset.py
--- a/backend/auth/reset.py
+++ b/backend/auth/reset.py
@@ -1,2 +1,6 @@
+RESET_TTL_MINUTES = 30
+def create_reset_token(user):
+    return sign(user, ttl=RESET_TTL_MINUTES)
diff --git a/frontend/src/App.tsx b/frontend/src/App.tsx
--- a/frontend/src/App.tsx
+++ b/frontend/src/App.tsx
@@ -10,3 +10,4 @@ export function App() {
+  return <ResetForm />;
"""


# ----------------------------------------------------------------------------- pure functions

def test_composite_renormalises_over_available_signals_and_ignores_self_rating():
    score, signals = composite(verdicts=["ADDRESSED", "NOT_ADDRESSED"], cosine=0.85, changed_files=["a/x.py"],
                               expected_prefixes=[], expected_source="expected code area",
                               author=(None, "unmapped"), related=True, task_key="PAY-1", key_referenced=False)
    by = {s["name"]: s for s in signals}
    assert by["files_in_expected_area"]["value"] is None and by["author_is_assignee"]["value"] is None
    expected = (0.5 * 0.25 + 1.0 * 0.25 + 1.0 * 0.15) / (0.25 + 0.25 + 0.15)
    assert score == pytest.approx(round(expected, 4))
    assert all("self" not in s["name"] for s in signals)


def test_task_key_floor_and_similarity_rescale():
    score, _ = composite(verdicts=["NOT_ADDRESSED"], cosine=0.3, changed_files=["x"], expected_prefixes=["y"],
                         expected_source="area", author=(0.0, "no"), related=False, task_key="PAY-7", key_referenced=True)
    assert score == 0.90
    assert rescale_similarity(0.25) == 0.0 and rescale_similarity(0.85) == pytest.approx(1.0)


@pytest.mark.parametrize("related,all_done,progress,default,msg,expected", [
    (True, False, True, True, "add reset", "IN_REVIEW"),
    (True, True, True, False, "finish reset", "IN_REVIEW"),
    (True, True, True, True, "finish reset", "DONE"),
    (True, False, False, True, "wip", "NO_CHANGE"),
    (False, False, False, True, "x", "NO_CHANGE"),
])
def test_status_rules(related, all_done, progress, default, msg, expected):
    assert suggest_status(related=related, all_criteria_addressed=all_done, any_progress=progress,
                          on_default_branch=default, commit_message=msg) == expected


def test_hunks_and_evidence_enforcement():
    hunks = parse_hunks(DIFF)
    assert [h.id for h in hunks] == ["H1", "H2"] and hunks[0].file == "backend/auth/reset.py"
    assert hunks[0].new_range == [1, 6] and "+RESET_TTL_MINUTES = 30" in hunks[0].excerpt()
    out = JudgeV2Output(related=True, criteria=[
        CriterionVerdict(criterion="Reset link expires after 30 minutes", verdict="ADDRESSED", evidence=Evidence(hunk="H1")),
        CriterionVerdict(criterion="Reset email is sent", verdict="ADDRESSED", evidence=Evidence(hunk="H9")),  # invented
    ])
    verdicts, details = verify_verdicts(out, ["Reset link expires after 30 minutes", "Reset email is sent"], hunks)
    assert verdicts == ["ADDRESSED", "NOT_ADDRESSED"]
    assert "not found" in details[1]["note"]


# ----------------------------------------------------------------------------- end to end

def _git(repo: Path, *args):
    return subprocess.run(["git", "-c", "user.name=Ali", "-c", "user.email=ali@acme.com", *args],
                          cwd=repo, check=True, capture_output=True, text=True).stdout.strip()


class _Intent:
    def extract_intent(self, meta, sanitized, files):
        return CommitIntent(primary_intent="password reset token expiry and reset email", technical_tags=["reset"],
                            scope="BACKEND", progress_indicator="NEW_FEATURE", changed_entities=["reset"])


class _JudgeRouter:
    """Returns one JudgeV2Output per commit_judge call."""

    def __init__(self, outputs):
        self.outputs = list(outputs)

    def generate_json(self, task, **kwargs):
        if task != "commit_judge" or not self.outputs:
            raise AIUnavailable(task, [])
        return LLMResult(data=self.outputs.pop(0), raw_text="{}", provider="local", provider_type="ollama",
                         model="qwen", latency_ms=2, repaired=False, data_egress=False)


@pytest.fixture
def setup(db_session, tmp_path):
    repo_path = tmp_path / "repo"
    repo_path.mkdir()
    _git(repo_path, "init", "-b", "main")
    (repo_path / "README.md").write_text("x\n", encoding="utf-8")
    _git(repo_path, "add", ".")
    _git(repo_path, "commit", "-m", "init")
    repo = Repository(name="repo", local_path=str(repo_path.resolve()), default_branch="main")
    project = Project(name="Pay App", settings_json=json.dumps({"trust_level": "AUTONOMOUS"}))
    db_session.add_all([repo, project])
    db_session.flush()
    db_session.add(ProjectRepository(project_id=project.id, repo_id=repo.id, is_primary=True,
                                     tracked_branches=json.dumps(["main"])))
    task = Task(project_id=project.id, repo_id=repo.id, title="Password reset token expiry and reset email",
                description="password reset token expiry reset email", status="TO_DO",
                acceptance_criteria=json.dumps(["Reset link expires after 30 minutes", "Reset email is sent"]),
                expected_paths=json.dumps(["backend/auth/"]))
    db_session.add(task)
    db_session.commit()
    return repo_path, repo, project, task


def _commit(repo_path: Path, path: str, content: str, message: str) -> str:
    f = repo_path / path
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(content, encoding="utf-8")
    _git(repo_path, "add", ".")
    _git(repo_path, "commit", "-m", message)
    return _git(repo_path, "rev-parse", "HEAD")


def _service(router):
    return ReconciliationService(intent_extractor=_Intent(), reconciler=SemanticReconciler(router=router))


def test_criteria_accumulate_across_commits_until_done(db_session, setup):
    repo_path, repo, project, task = setup
    first = JudgeV2Output(related=True, reasoning="Adds the token TTL.", criteria=[
        CriterionVerdict(criterion="Reset link expires after 30 minutes", verdict="ADDRESSED", evidence=Evidence(hunk="H1")),
        CriterionVerdict(criterion="Reset email is sent", verdict="NOT_ADDRESSED"),
    ])
    second = JudgeV2Output(related=True, reasoning="Sends the email.", criteria=[
        CriterionVerdict(criterion="Reset link expires after 30 minutes", verdict="NOT_ADDRESSED"),
        CriterionVerdict(criterion="Reset email is sent", verdict="ADDRESSED", evidence=Evidence(hunk="H1")),
    ])
    router = _JudgeRouter([first, second])

    sha1 = _commit(repo_path, "backend/auth/reset.py", "RESET_TTL_MINUTES = 30\n", "PA-1 password reset token expiry")
    _service(router).process_commit(db_session, commit_sha=sha1, repo_path=str(repo_path), branch="main")
    db_session.expire_all()
    assert db_session.get(Task, task.id).status == "IN_REVIEW"          # 1 of 2 criteria: progress, not done
    d1 = db_session.query(AIDecision).filter(AIDecision.kind == "COMMIT_MATCH").one()
    assert d1.confidence_method == "weighted_signals_v1" and d1.prompt_version == "2.0.0"
    names = {s["name"]: s for s in d1.signals}
    assert names["criteria_addressed"]["display"] == "1/2"
    assert names["files_in_expected_area"]["value"] == 1.0
    assert names["task_key_referenced"]["value"] == 1.0 and d1.confidence >= 0.90   # "PA-1" (project "Pay App") in the message
    assert any(src.get("excerpt") and "RESET_TTL_MINUTES" in src["excerpt"] for src in d1.sources)
    assert d1.calibration["sample_size"] == 0                           # honest: not calibrated yet

    sha2 = _commit(repo_path, "backend/auth/email.py", "def send_reset(): pass\n", "PA-1 send password reset email")
    _service(router).process_commit(db_session, commit_sha=sha2, repo_path=str(repo_path), branch="main")
    db_session.expire_all()
    assert db_session.get(Task, task.id).status == "DONE"               # all criteria now have evidence
    assert db_session.query(TaskCriteriaEvidence).filter(TaskCriteriaEvidence.task_id == task.id).count() == 2


def test_evidence_from_undone_match_does_not_count(db_session, setup):
    repo_path, repo, project, task = setup
    addressed_both = JudgeV2Output(related=True, criteria=[
        CriterionVerdict(criterion="Reset link expires after 30 minutes", verdict="ADDRESSED", evidence=Evidence(hunk="H1")),
        CriterionVerdict(criterion="Reset email is sent", verdict="PARTIAL", evidence=Evidence(hunk="H1")),
    ])
    sha = _commit(repo_path, "backend/auth/reset.py", "TTL = 30\n", "password reset token expiry")
    _service(_JudgeRouter([addressed_both])).process_commit(db_session, commit_sha=sha, repo_path=str(repo_path), branch="main")
    recon = db_session.query(Reconciliation).filter(Reconciliation.task_id == task.id).one()
    resolve_decision(db_session, recon.decision_id, "UNDO")
    state = ReconciliationService._accumulated_criteria(db_session, db_session.get(Task, task.id), ["NOT_ADDRESSED", "NOT_ADDRESSED"])
    assert state["addressed_before"] == []


# ----------------------------------------------------------------------------- calibration & trust

def _decisions(db, project, n, confidence, status, action="FLAG_FOR_REVIEW", days_ago=1):
    created = datetime.now(timezone.utc) - timedelta(days=days_ago)
    for _ in range(n):
        db.add(AIDecision(kind="COMMIT_MATCH", project_id=project.id, confidence=confidence, status=status,
                          output={"action": action}, created_at=created.replace(tzinfo=None)))
    db.commit()


def test_calibration_buckets_only_calibrated_from_20(db_session):
    project = Project(name="Cal", settings_json=json.dumps({"trust_level": "ASSISTED"}))
    db_session.add(project)
    db_session.commit()
    _decisions(db_session, project, 18, 0.85, "ACCEPTED")
    _decisions(db_session, project, 2, 0.85, "REJECTED")
    _decisions(db_session, project, 5, 0.65, "PROPOSED")           # pending: not counted
    b = {x["bucket"]: x for x in calibration_service.buckets(db_session, project.id)}
    assert b["0.8–0.9"]["resolved"] == 20 and b["0.8–0.9"]["agreement_rate"] == 0.9 and b["0.8–0.9"]["calibrated"]
    assert b["0.6–0.7"]["resolved"] == 0 and not b["0.6–0.7"]["calibrated"]
    snap = calibration_service.for_score(db_session, project.id, 0.87)
    assert snap == {"bucket": "0.8–0.9", "agreement_rate": 0.9, "sample_size": 20}


def test_trust_up_proposal_is_suggested_and_only_applied_when_accepted(db_session):
    project = Project(name="Up", settings_json=json.dumps({"trust_level": "ASSISTED"}))
    db_session.add(project)
    db_session.commit()
    _decisions(db_session, project, 31, 0.92, "ACCEPTED")
    proposal = calibration_service.refresh_trust_proposal(db_session, project)
    assert proposal.kind == "TRUST_PROPOSAL" and proposal.output["to"] == "AUTONOMOUS"
    db_session.refresh(project)
    assert json.loads(project.settings_json)["trust_level"] == "ASSISTED"         # not changed by itself
    resolve_decision(db_session, proposal.id, "ACCEPT")
    db_session.refresh(project)
    assert json.loads(project.settings_json)["trust_level"] == "AUTONOMOUS"


def test_trust_down_proposal_when_undo_rate_is_high(db_session):
    project = Project(name="Down", settings_json=json.dumps({"trust_level": "AUTONOMOUS"}))
    db_session.add(project)
    db_session.commit()
    _decisions(db_session, project, 7, 0.9, "APPLIED", action="AUTO_APPLY")
    _decisions(db_session, project, 3, 0.9, "UNDONE", action="AUTO_APPLY")
    result = calibration_service.evaluate_trust(db_session, project)
    assert result["suggestion"] == "DOWN" and result["evidence"]["undo_rate"] == 0.3
