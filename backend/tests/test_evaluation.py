"""
Unit tests for Milestone 4 Evaluation Harness, Dataset, and Edge Cases.
"""

import pytest
from pathlib import Path

from app.evaluation.dataset import get_benchmark_dataset, SAMPLE_BOARD_TASKS
from app.evaluation.harness import BenchmarkHarness
from app.core.diff_sanitizer import is_non_code_commit, sanitize_diff
from app.core.git_ops import is_root_commit, is_merge_commit


def test_benchmark_dataset_integrity():
    """Verify benchmark dataset covers all required categories."""
    dataset = get_benchmark_dataset()
    assert len(dataset) >= 20

    categories = set(c.category for c in dataset)
    expected_categories = {
        "feature_complete",
        "vague_message",
        "non_code",
        "partial_refactor",
        "multi_task",
        "empty_diff",
        "merge_commit"
    }
    assert expected_categories.issubset(categories)


def test_non_code_detection():
    """Verify non-code bypass logic correctly flags documentation and lockfiles."""
    # Docs only
    assert is_non_code_commit(["README.md", "docs/index.md"], "# Docs diff\n") is True
    # Lockfile only
    assert is_non_code_commit(["package-lock.json"], '{"name": "test"}') is True
    # Empty diff
    assert is_non_code_commit(["backend/auth.py"], "   \n\n  ") is True
    # Real source code file with code diff
    assert is_non_code_commit(["backend/auth.py"], "def validate_token(): pass\n") is False


def test_harness_evaluation_offline_deterministic():
    """Run evaluation on a subset of cases to ensure precision and speed."""
    dataset = get_benchmark_dataset()
    # Test 7 representative samples across categories
    sample_cases = [c for c in dataset if c.id in (
        "FEAT-001",
        "VAGUE-001",
        "NONCODE-001",
        "EMPTY-001",
        "MERGE-001",
        "BRANCH-001",
        "PARTIAL-001"
    )]

    harness = BenchmarkHarness(tasks=SAMPLE_BOARD_TASKS, use_live_llm=False)
    result = harness.run_benchmark(dataset=sample_cases)

    assert result.total_cases == len(sample_cases)
    assert result.match_precision_percent >= 88.0
    assert result.match_recall_percent >= 80.0
    assert result.false_positive_done_rate_percent <= 3.0
    assert result.avg_latency_seconds < 10.0
    assert result.peak_memory_mb < 4096.0

