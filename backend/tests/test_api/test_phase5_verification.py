from datetime import datetime, timezone
import json
import pytest
from unittest.mock import MagicMock, patch
from app.models import Task, Commit, Reconciliation, Repository, Project
from app.core.reconciler import SemanticReconciler, CandidateTask
from app.core.intent_extractor import CommitIntent
from app.core.git_ops import CommitMetadata
from app.core.prompts import PROMPT_VERSION
from app.core.structured_logger import JsonLogFormatter
from app.api.system import get_system_diagnostics
import logging


def test_multi_task_matching():
    """Verify Stage 2 judges multiple top candidates and produces multiple matches."""
    reconciler = SemanticReconciler()

    meta = CommitMetadata(
        sha="abc1234",
        author_name="Alice Dev",
        author_email="alice@company.com",
        message="Implement Stripe webhook and build payment status UI",
        branch="main",
        committed_at=datetime.now(timezone.utc)
    )

    intent = CommitIntent(
        primary_intent="Payment webhook and payment status UI",
        technical_tags=["stripe", "webhook", "ui", "payment"],
        scope="PAYMENTS",
        changed_entities=["webhook_handler.py", "PaymentStatus.tsx"],
        progress_indicator="NEW_FEATURE"
    )

    task1 = CandidateTask(
        id="t-1",
        title="Stripe webhook receiver",
        description="Receive Stripe charge succeeded event",
        acceptance_criteria=["Webhook handles charge event"],
        status="IN_REVIEW"
    )

    task2 = CandidateTask(
        id="t-2",
        title="Payment status UI component",
        description="Display success or failed transaction status in React",
        acceptance_criteria=["PaymentStatus component renders status"],
        status="TO_DO"
    )

    active_tasks = [task1, task2]

    # Mock judge to return a match for both tasks
    def mock_judge(c_meta, c_intent, c_task, domain_lexicon=None):
        return {
            "match": True,
            "recommended_status": "DONE",
            "confidence": 0.90,
            "reasoning": f"Matches {c_task.title}"
        }

    with patch.object(reconciler, "_run_judge", side_effect=mock_judge), \
         patch.object(reconciler.embedding_engine, "rank_candidates", return_value=[
             MagicMock(task=task1, similarity_score=0.85),
             MagicMock(task=task2, similarity_score=0.82)
         ]):
        results = reconciler.reconcile_multi(
            commit_metadata=meta,
            intent=intent,
            active_tasks=active_tasks,
            is_merge_commit=False
        )

        assert len(results) == 2
        matched_ids = [r.matched_task.id for r in results]
        assert "t-1" in matched_ids
        assert "t-2" in matched_ids
        assert all(r.action in ("AUTO_APPLY", "FLAG_FOR_REVIEW") for r in results)


def test_branch_aware_lifecycle_and_merge_promotion():
    """Verify merge commit promotes in-flight tasks to DONE."""
    reconciler = SemanticReconciler()

    meta = CommitMetadata(
        sha="merge-sha",
        author_name="PM Elena",
        author_email="elena@company.com",
        message="Merge branch 'feature/payments' into main",
        branch="main",
        committed_at=datetime.now(timezone.utc)
    )

    intent = CommitIntent(
        primary_intent="Merge payments feature branch",
        technical_tags=["merge", "payments"],
        scope="MERGE",
        changed_entities=["payments.py"],
        progress_indicator="MERGE"
    )

    task = CandidateTask(
        id="t-3",
        title="Payments core API",
        description="Backend payments endpoint",
        acceptance_criteria=["Endpoints working"],
        status="IN_REVIEW"
    )

    def mock_judge(c_meta, c_intent, c_task, domain_lexicon=None):
        return {
            "match": True,
            "recommended_status": "IN_REVIEW",
            "confidence": 0.88,
            "reasoning": "Feature branch merged"
        }

    with patch.object(reconciler, "_run_judge", side_effect=mock_judge), \
         patch.object(reconciler.embedding_engine, "rank_candidates", return_value=[
             MagicMock(task=task, similarity_score=0.80)
         ]):
        # When is_merge_commit=True, recommended_status should be promoted to DONE
        results = reconciler.reconcile_multi(
            commit_metadata=meta,
            intent=intent,
            active_tasks=[task],
            is_merge_commit=True
        )

        assert len(results) == 1
        assert results[0].recommended_status == "DONE"
        assert "Merged into base branch" in results[0].reasoning


def test_system_diagnostics_endpoint(db_session):
    """Verify diagnostics reports job queue depth, reconciliations, and prompt version."""
    diag = get_system_diagnostics(db=db_session)
    assert diag["status"] == "HEALTHY"
    assert diag["prompt_version"] == PROMPT_VERSION
    assert "jobs" in diag
    assert "queue_depth" in diag["jobs"]
    assert "reconciliations" in diag
    assert "approval_rate_pct" in diag["reconciliations"]


def test_structured_json_log_formatting():
    """Verify JsonLogFormatter produces valid JSON with contextual metadata."""
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="wipit.engine",
        level=logging.INFO,
        pathname="reconciler.py",
        lineno=42,
        msg="Task transitioned autonomously",
        args=(),
        exc_info=None
    )
    record.project_id = "proj-123"
    record.commit_sha = "abc789"

    formatted = formatter.format(record)
    parsed = json.loads(formatted)

    assert parsed["level"] == "INFO"
    assert parsed["message"] == "Task transitioned autonomously"
    assert parsed["project_id"] == "proj-123"
    assert parsed["commit_sha"] == "abc789"
    assert "timestamp" in parsed


def test_calibration_suggestion(db_session):
    """Verify calibration suggestion generates actionable recommendations based on review history."""
    from app.services.settings_resolver import ProjectSettingsResolver
    project = Project(
        name="Calibration Test",
        settings_json=json.dumps({"auto_transition_threshold": 0.85})
    )
    db_session.add(project)
    db_session.commit()
    db_session.refresh(project)

    task = Task(project_id=project.id, title="Test Task", status="DONE")
    db_session.add(task)
    db_session.commit()

    # Add 5 reviewed reconciliations with >= 0.80 confidence, all approved
    for i in range(5):
        recon = Reconciliation(
            task_id=task.id,
            commit_sha=f"sha-{i}",
            previous_status="IN_REVIEW",
            new_status="DONE",
            confidence_score=0.82,
            reasoning="Code changes complete task requirements",
            is_approved=True,
            reviewed_at=datetime.now(timezone.utc)
        )
        db_session.add(recon)
    db_session.commit()

    suggestion = ProjectSettingsResolver.suggest_calibration(db_session, project)
    assert suggestion.total_reviews == 5
    assert suggestion.approval_rate == 1.0
    assert suggestion.has_suggestion is True
    assert suggestion.suggested_auto_threshold == 0.80

