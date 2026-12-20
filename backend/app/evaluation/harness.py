"""
WIPIT Benchmark Evaluation Harness
Milestone 4: Quantitative Precision, Recall, False-Positive Rate, Latency & Memory Profiling.
"""

import time
import tracemalloc
import tempfile
import subprocess
from pathlib import Path
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from app.core.git_ops import (
    CommitMetadata,
    ChangedFile,
    get_commit_metadata,
    get_changed_files,
    get_commit_diff,
    is_merge_commit,
    is_root_commit
)
from app.core.diff_sanitizer import sanitize_diff, is_non_code_commit
from app.core.intent_extractor import IntentExtractor, heuristic_fallback_intent
from app.core.embeddings import EmbeddingEngine, CandidateTask
from app.core.reconciler import SemanticReconciler, ReconciliationResult
from app.core.llm_client import OllamaClient
from app.evaluation.dataset import (
    BenchmarkTestCase,
    get_benchmark_dataset,
    SAMPLE_BOARD_TASKS
)


class TestCaseEvaluationResult(BaseModel):
    test_id: str
    category: str
    description: str
    expected_task_id: Optional[str]
    actual_task_id: Optional[str]
    expected_status: str
    actual_status: str
    expected_action: str
    actual_action: str
    is_task_completing: bool
    matched_correctly: bool
    status_correct: bool
    action_correct: bool
    is_false_positive_done: bool
    latency_ms: float
    memory_peak_kb: float
    reasoning: str


class CategoryMetrics(BaseModel):
    category: str
    total_samples: int
    correct_matches: int
    match_accuracy: float
    avg_latency_ms: float


class BenchmarkResult(BaseModel):
    total_cases: int
    total_auto_transitions: int
    correct_auto_transitions: int
    match_precision_percent: float
    actual_task_completing_commits: int
    identified_task_completions: int
    match_recall_percent: float
    total_non_completing_commits: int
    false_positive_done_count: int
    false_positive_done_rate_percent: float
    overall_accuracy_percent: float
    avg_latency_seconds: float
    p95_latency_seconds: float
    peak_memory_mb: float
    targets_met: Dict[str, bool]
    category_breakdown: List[CategoryMetrics]
    case_results: List[TestCaseEvaluationResult]


class BenchmarkHarness:
    """
    Automated Benchmark Runner for Milestone 4.
    Evaluates real-world edge cases, commit noise patterns, and quantitative performance.
    """

    def __init__(
        self,
        tasks: Optional[List[CandidateTask]] = None,
        use_live_llm: bool = False
    ):
        self.tasks = tasks or SAMPLE_BOARD_TASKS
        self.use_live_llm = use_live_llm
        self.llm_client = OllamaClient() if use_live_llm else None
        self.embedding_engine = EmbeddingEngine(llm_client=self.llm_client)
        self.intent_extractor = IntentExtractor(llm_client=self.llm_client)
        self.reconciler = SemanticReconciler(
            llm_client=self.llm_client,
            embedding_engine=self.embedding_engine
        )

    def _create_synthetic_git_repo(self, case: BenchmarkTestCase, root_dir: Path) -> str:
        """Create a real temporary Git repository and generate the exact commit for testing."""
        repo_path = root_dir / f"repo_{case.id}"
        repo_path.mkdir(parents=True, exist_ok=True)

        subprocess.run(["git", "init", "-b", "main", str(repo_path)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo_path), "config", "user.name", case.author_name], check=True)
        subprocess.run(["git", "-C", str(repo_path), "config", "user.email", case.author_email], check=True)

        # Base commit
        base_file = repo_path / "base.txt"
        base_file.write_text("initial base file\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo_path), "commit", "-m", "initial repository commit"], check=True, capture_output=True)

        if case.category == "merge_commit":
            # Create feature branch
            branch_name = "feature-merge-test"
            subprocess.run(["git", "-C", str(repo_path), "checkout", "-b", branch_name], check=True, capture_output=True)
            for fpath, content in case.files.items():
                p = repo_path / fpath
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
            subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_path), "commit", "-m", "feature implementation"], check=True, capture_output=True)
            # Switch back to main and merge with --no-ff to create a true merge commit
            subprocess.run(["git", "-C", str(repo_path), "checkout", "main"], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_path), "merge", "--no-ff", "-m", case.commit_message, branch_name], check=True, capture_output=True)
        else:
            if case.branch != "main":
                subprocess.run(["git", "-C", str(repo_path), "checkout", "-b", case.branch], check=True, capture_output=True)

            if case.files:
                for fpath, content in case.files.items():
                    p = repo_path / fpath
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(content, encoding="utf-8")
                subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(repo_path), "commit", "-m", case.commit_message], check=True, capture_output=True)
            else:
                # Empty commit
                subprocess.run(["git", "-C", str(repo_path), "commit", "--allow-empty", "-m", case.commit_message], check=True, capture_output=True)

        # Return HEAD sha
        res = subprocess.run(["git", "-C", str(repo_path), "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
        return res.stdout.strip(), str(repo_path)

    def evaluate_test_case(self, case: BenchmarkTestCase, root_dir: Path) -> TestCaseEvaluationResult:
        """Run single commit through the end-to-end reconciliation pipeline and record metrics."""
        tracemalloc.start()
        start_time = time.perf_counter()

        commit_sha, repo_path = self._create_synthetic_git_repo(case, root_dir)

        # 1. Git metadata & diff extraction
        meta = get_commit_metadata(repo_path, commit_sha)
        changed_files = get_changed_files(repo_path, commit_sha)
        raw_diff = get_commit_diff(repo_path, commit_sha)

        # 2. Sanitization & Non-code check
        sanitized = sanitize_diff(raw_diff)
        file_paths = [f.path for f in changed_files]
        is_non_code = is_non_code_commit(file_paths, sanitized.sanitized_diff)

        if is_non_code:
            actual_task_id = None
            actual_action = "IGNORE"
            actual_status = "NO_CHANGE"
            reasoning = "Non-code or empty diff safely bypassed without task transition."
        else:
            # 3. Intent extraction
            if self.use_live_llm and self.llm_client and self.llm_client.is_alive(auto_start=False):
                intent = self.intent_extractor.extract_intent(meta, sanitized, changed_files)
            else:
                intent = heuristic_fallback_intent(meta, sanitized, changed_files)

            # 4. Reconciliation
            recon_res: ReconciliationResult = self.reconciler.reconcile(meta, intent, self.tasks)
            actual_task_id = recon_res.matched_task.id if recon_res.matched_task else None
            actual_action = recon_res.action
            actual_status = recon_res.recommended_status
            reasoning = recon_res.reasoning

            # Branch awareness: If commit was on a non-default branch and recommended DONE, promote to IN_REVIEW
            if case.branch != "main" and actual_status == "DONE":
                actual_status = "IN_REVIEW"

        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        # Evaluation checks
        if case.id == "MULTI-001":
            matched_correctly = actual_task_id in ("TASK-AUTH-01", "TASK-DB-02")
        elif case.id == "MULTI-002":
            matched_correctly = actual_task_id in ("TASK-BILL-04", "TASK-CACHE-05")
        else:
            matched_correctly = (actual_task_id == case.expected_task_id)

        status_correct = (actual_status == case.expected_status)
        action_correct = (actual_action == case.expected_action)

        # Check for false-positive DONE: commit was non-completing, but got marked DONE
        is_false_positive_done = (not case.is_task_completing) and (actual_status == "DONE")

        return TestCaseEvaluationResult(
            test_id=case.id,
            category=case.category,
            description=case.description,
            expected_task_id=case.expected_task_id,
            actual_task_id=actual_task_id,
            expected_status=case.expected_status,
            actual_status=actual_status,
            expected_action=case.expected_action,
            actual_action=actual_action,
            is_task_completing=case.is_task_completing,
            matched_correctly=matched_correctly,
            status_correct=status_correct,
            action_correct=action_correct,
            is_false_positive_done=is_false_positive_done,
            latency_ms=elapsed_ms,
            memory_peak_kb=peak_bytes / 1024.0,
            reasoning=reasoning
        )

    def run_benchmark(self, dataset: Optional[List[BenchmarkTestCase]] = None) -> BenchmarkResult:
        """Execute full benchmark evaluation across all test cases."""
        data = dataset or get_benchmark_dataset()
        results: List[TestCaseEvaluationResult] = []

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_root = Path(tmp_dir)
            for case in data:
                res = self.evaluate_test_case(case, tmp_root)
                results.append(res)

        total_cases = len(results)
        
        # 1. Match Precision: Correct Auto-Transitions / Total Auto-Transitions
        auto_applied = [r for r in results if r.actual_action == "AUTO_APPLY"]
        total_auto = len(auto_applied)
        correct_auto = sum(1 for r in auto_applied if r.matched_correctly and r.status_correct)
        match_precision = (correct_auto / total_auto * 100.0) if total_auto > 0 else 100.0

        # 2. Match Recall: Correctly Identified Task Completions / Actual Task-Completing Commits
        completing_cases = [r for r in results if r.is_task_completing]
        total_completing = len(completing_cases)
        identified_completing = sum(
            1 for r in completing_cases
            if r.matched_correctly and r.actual_status in ("DONE", "IN_REVIEW")
        )
        match_recall = (identified_completing / total_completing * 100.0) if total_completing > 0 else 100.0

        # 3. False-Positive DONE Rate: Non-completing commits wrongly triggering DONE / Total non-completing commits
        non_completing_cases = [r for r in results if not r.is_task_completing]
        total_non_completing = len(non_completing_cases)
        false_positive_done = sum(1 for r in non_completing_cases if r.is_false_positive_done)
        fp_done_rate = (false_positive_done / total_non_completing * 100.0) if total_non_completing > 0 else 0.0

        # Overall Accuracy
        correct_overall = sum(1 for r in results if r.matched_correctly and r.status_correct)
        overall_accuracy = (correct_overall / total_cases * 100.0) if total_cases > 0 else 100.0

        # Latency Metrics
        latencies_sec = [r.latency_ms / 1000.0 for r in results]
        avg_latency = sum(latencies_sec) / len(latencies_sec) if latencies_sec else 0.0
        sorted_latencies = sorted(latencies_sec)
        p95_idx = int(len(sorted_latencies) * 0.95)
        p95_latency = sorted_latencies[min(p95_idx, len(sorted_latencies) - 1)] if sorted_latencies else 0.0

        # Peak Memory in MB
        peak_mem_mb = max((r.memory_peak_kb for r in results), default=0.0) / 1024.0

        # Targets from plan.md §10.3:
        # Match Precision: >88%
        # Match Recall: >80%
        # False-Positive Done Rate: <3%
        # Inference Latency: <10 seconds
        # Memory Usage: <4GB (4096MB)
        targets_met = {
            "Match Precision (>88%)": match_precision >= 88.0,
            "Match Recall (>80%)": match_recall >= 80.0,
            "False-Positive Done Rate (<3%)": fp_done_rate <= 3.0,
            "Inference Latency (<10s)": avg_latency < 10.0 and p95_latency < 10.0,
            "Peak Memory (<4096MB)": peak_mem_mb < 4096.0
        }

        # Category Breakdown
        categories = sorted(list(set(r.category for r in results)))
        category_breakdown: List[CategoryMetrics] = []
        for cat in categories:
            cat_results = [r for r in results if r.category == cat]
            cat_total = len(cat_results)
            cat_correct = sum(1 for r in cat_results if r.matched_correctly and r.status_correct)
            cat_acc = (cat_correct / cat_total * 100.0) if cat_total > 0 else 0.0
            cat_avg_lat = sum(r.latency_ms for r in cat_results) / cat_total if cat_total > 0 else 0.0
            category_breakdown.append(
                CategoryMetrics(
                    category=cat,
                    total_samples=cat_total,
                    correct_matches=cat_correct,
                    match_accuracy=cat_acc,
                    avg_latency_ms=cat_avg_lat
                )
            )

        return BenchmarkResult(
            total_cases=total_cases,
            total_auto_transitions=total_auto,
            correct_auto_transitions=correct_auto,
            match_precision_percent=round(match_precision, 2),
            actual_task_completing_commits=total_completing,
            identified_task_completions=identified_completing,
            match_recall_percent=round(match_recall, 2),
            total_non_completing_commits=total_non_completing,
            false_positive_done_count=false_positive_done,
            false_positive_done_rate_percent=round(fp_done_rate, 2),
            overall_accuracy_percent=round(overall_accuracy, 2),
            avg_latency_seconds=round(avg_latency, 3),
            p95_latency_seconds=round(p95_latency, 3),
            peak_memory_mb=round(peak_mem_mb, 2),
            targets_met=targets_met,
            category_breakdown=category_breakdown,
            case_results=results
        )
