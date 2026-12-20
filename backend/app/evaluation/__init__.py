"""
WIPIT Evaluation Package
Milestone 4: Real-World Hardening + Multi-Developer Evaluation
"""

from app.evaluation.dataset import (
    BenchmarkTestCase,
    get_benchmark_dataset,
    SAMPLE_BOARD_TASKS
)
from app.evaluation.harness import (
    BenchmarkHarness,
    BenchmarkResult,
    CategoryMetrics
)
from app.evaluation.stress import (
    StressTestSuite,
    StressTestResult
)

__all__ = [
    "BenchmarkTestCase",
    "get_benchmark_dataset",
    "SAMPLE_BOARD_TASKS",
    "BenchmarkHarness",
    "BenchmarkResult",
    "CategoryMetrics",
    "StressTestSuite",
    "StressTestResult"
]

