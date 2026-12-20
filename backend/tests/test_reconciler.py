import pytest
from datetime import datetime
from app.config import ReconciliationSettings
from app.core.git_ops import CommitMetadata
from app.core.intent_extractor import CommitIntent
from app.core.embeddings import CandidateTask, ScoredCandidate
from app.core.reconciler import SemanticReconciler, ReconciliationResult


class MockEmbeddingEngine:
    def __init__(self, candidates):
        self._candidates = candidates

    def rank_candidates(self, *args, **kwargs):
        return self._candidates


class MockSemanticReconciler(SemanticReconciler):
    """Subclass that stubs _run_judge to test threshold routing deterministically."""
    def __init__(self, mock_judge_decision, candidates, settings=None):
        super().__init__(settings=settings or ReconciliationSettings())
        self.mock_judge_decision = mock_judge_decision
        self.embedding_engine = MockEmbeddingEngine(candidates)

    def _run_judge(self, commit_metadata, intent, task):
        return self.mock_judge_decision


def test_reconcile_no_tasks():
    reconciler = SemanticReconciler()
    meta = CommitMetadata(
        sha="1234567890123456789012345678901234567890",
        author_name="Dev",
        author_email="dev@team.com",
        committed_at=datetime.now(),
        message="feat: login",
        branch="main"
    )
    intent = CommitIntent(primary_intent="Added login", scope="BACKEND")
    res = reconciler.reconcile(meta, intent, [])

    assert res.action == "IGNORE"
    assert res.recommended_status == "NO_CHANGE"
    assert res.matched_task is None


def test_reconcile_auto_apply():
    task = CandidateTask(
        id="TASK-1",
        title="Implement API Authentication",
        description="JWT tokens",
        status="TO_DO"
    )
    scored = ScoredCandidate(task=task, similarity_score=0.92)

    # Judge returns high confidence DONE
    judge_output = {
        "match": True,
        "recommended_status": "DONE",
        "confidence": 0.95,
        "reasoning": "Fully implements JWT token verification."
    }

    reconciler = MockSemanticReconciler(judge_output, [scored])
    meta = CommitMetadata(
        sha="1234567890123456789012345678901234567890",
        author_name="David",
        author_email="david@team.com",
        committed_at=datetime.now(),
        message="wip auth",
        branch="main"
    )
    intent = CommitIntent(primary_intent="Added JWT verification", scope="BACKEND")

    res = reconciler.reconcile(meta, intent, [task])
    assert res.action == "AUTO_APPLY"
    assert res.recommended_status == "DONE"
    assert res.is_auto_applied is True
    assert res.confidence_score >= 0.85


def test_reconcile_flag_for_review():
    task = CandidateTask(
        id="TASK-2",
        title="Implement API Authentication",
        description="JWT tokens",
        status="TO_DO"
    )
    # Stage 1 score is 0.60
    scored = ScoredCandidate(task=task, similarity_score=0.60)

    # Judge returns partial progress with 0.70 confidence (blended score will be ~0.67)
    judge_output = {
        "match": True,
        "recommended_status": "IN_REVIEW",
        "confidence": 0.70,
        "reasoning": "Partial logic added for auth."
    }

    reconciler = MockSemanticReconciler(judge_output, [scored])
    meta = CommitMetadata(
        sha="1234567890123456789012345678901234567890",
        author_name="David",
        author_email="david@team.com",
        committed_at=datetime.now(),
        message="patch",
        branch="main"
    )
    intent = CommitIntent(primary_intent="Touched auth middleware", scope="BACKEND")

    res = reconciler.reconcile(meta, intent, [task])
    assert res.action == "FLAG_FOR_REVIEW"
    assert res.flagged_for_review is True
    assert res.recommended_status == "IN_REVIEW"
    assert 0.60 <= res.confidence_score < 0.85


def test_reconcile_unrelated_ignored():
    task = CandidateTask(
        id="TASK-3",
        title="Implement API Authentication",
        status="TO_DO"
    )
    scored = ScoredCandidate(task=task, similarity_score=0.35)

    # Judge returns match: false
    judge_output = {
        "match": False,
        "recommended_status": "NO_CHANGE",
        "confidence": 0.10,
        "reasoning": "Commit changes CSS styling only."
    }

    reconciler = MockSemanticReconciler(judge_output, [scored])
    meta = CommitMetadata(
        sha="1234567890123456789012345678901234567890",
        author_name="Ali",
        author_email="ali@team.com",
        committed_at=datetime.now(),
        message="style button",
        branch="main"
    )
    intent = CommitIntent(primary_intent="Changed button background color", scope="FRONTEND")

    res = reconciler.reconcile(meta, intent, [task])
    assert res.action == "IGNORE"
    assert res.confidence_score == 0.0

