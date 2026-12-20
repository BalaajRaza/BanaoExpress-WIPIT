"""
WIPIT Stress Testing Suite
Milestone 4: 100+ Sequential Multi-Developer Commit Benchmark, SQLite WAL Integrity, & Memory Profiling.
"""

import time
import tracemalloc
import tempfile
import subprocess
import json
from pathlib import Path
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field

from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Repository, User, Task, Commit, Reconciliation
from app.services.reconciliation_service import ReconciliationService


class StressTestResult(BaseModel):
    total_commits_processed: int
    total_time_seconds: float
    throughput_commits_per_second: float
    avg_latency_ms: float
    initial_memory_mb: float
    peak_memory_mb: float
    final_memory_mb: float
    memory_leak_delta_mb: float
    wal_integrity_passed: bool
    foreign_keys_intact: bool
    idempotency_passed: bool
    duplicate_commits_count: int
    duplicate_reconciliations_count: int
    status_summary: Dict[str, int]


class StressTestSuite:
    """
    Simulates high-velocity multi-developer sequential git commit workload.
    Verifies SQLite WAL durability, zero memory leaks, and idempotent execution.
    """

    def __init__(self, commit_count: int = 100):
        self.commit_count = max(commit_count, 20)

    def run_stress_test(self, progress_callback=None) -> StressTestResult:
        tracemalloc.start()
        init_mem, _ = tracemalloc.get_traced_memory()
        init_mem_mb = init_mem / (1024 * 1024)

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_file = tmp_path / "stress_wipit.db"
            db_url = f"sqlite:///{db_file}"

            engine = create_engine(db_url, connect_args={"check_same_thread": False})
            
            # Enable WAL mode and foreign keys
            with engine.connect() as conn:
                conn.execute(text("PRAGMA journal_mode=WAL;"))
                conn.execute(text("PRAGMA foreign_keys=ON;"))
                conn.commit()

            Base.metadata.create_all(bind=engine)
            SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
            db = SessionLocal()

            # 1. Initialize Git Repository
            repo_path = tmp_path / "stress_repo"
            repo_path.mkdir(parents=True, exist_ok=True)
            subprocess.run(["git", "init", "-b", "main", str(repo_path)], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_path), "config", "user.name", "StressBot"], check=True)
            subprocess.run(["git", "-C", str(repo_path), "config", "user.email", "bot@team.com"], check=True)

            # Register repo and team in DB
            repo = Repository(
                id="repo-stress-01",
                name="stress-repo",
                local_path=str(repo_path.resolve()),
                default_branch="main"
            )
            db.add(repo)

            users = [
                User(id="user-david", name="David K", email="david@team.com", role="BACKEND", git_usernames=json.dumps(["david@team.com", "David K"])),
                User(id="user-sarah", name="Sarah PM", email="sarah@team.com", role="PM", git_usernames=json.dumps(["sarah@team.com", "Sarah PM"])),
                User(id="user-ali", name="Ali Khan", email="ali@team.com", role="FRONTEND", git_usernames=json.dumps(["ali@team.com", "Ali Khan"]))
            ]
            for u in users:
                db.add(u)

            # Seed Tasks
            tasks = [
                Task(
                    id="TASK-AUTH-01",
                    repo_id=repo.id,
                    title="Implement OAuth2 JWT Authentication",
                    description="Build JWT token generation, expiration check, and validation endpoints.",
                    acceptance_criteria=json.dumps(["Validate bearer JWT tokens", "Return 401 on expired"]),
                    status="TO_DO",
                    assigned_to="user-david"
                ),
                Task(
                    id="TASK-DB-02",
                    repo_id=repo.id,
                    title="PostgreSQL Database Migrations and Connection Pool",
                    description="Implement user tables and asyncpg connection pooling.",
                    acceptance_criteria=json.dumps(["Users table migration", "Spike load handling"]),
                    status="TO_DO",
                    assigned_to="user-david"
                ),
                Task(
                    id="TASK-UI-03",
                    repo_id=repo.id,
                    title="Kanban Board React Column and Drag-and-Drop",
                    description="Implement responsive Kanban board UI in React with dnd-kit.",
                    acceptance_criteria=json.dumps(["5 Kanban columns", "Smooth drag-and-drop"]),
                    status="TO_DO",
                    assigned_to="user-ali"
                ),
                Task(
                    id="TASK-BILL-04",
                    repo_id=repo.id,
                    title="Stripe Subscription and Webhook Billing Integration",
                    description="Handle customer subscription webhooks and invoice activation.",
                    acceptance_criteria=json.dumps(["Verify HMAC signatures", "Update billing tier"]),
                    status="TO_DO",
                    assigned_to="user-sarah"
                )
            ]
            for t in tasks:
                db.add(t)
            db.commit()

            # 2. Generate Commit History
            base_file = repo_path / "README.md"
            base_file.write_text("# Multi-Developer Stress Test Repository\n", encoding="utf-8")
            subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
            subprocess.run(["git", "-C", str(repo_path), "commit", "-m", "Initial commit"], check=True, capture_output=True)

            commit_shas: List[str] = []
            authors = [
                ("David K", "david@team.com"),
                ("Sarah PM", "sarah@team.com"),
                ("Ali Khan", "ali@team.com")
            ]

            service = ReconciliationService()

            start_time = time.perf_counter()
            status_counts: Dict[str, int] = {"AUTO_APPLY": 0, "FLAG_FOR_REVIEW": 0, "IGNORE": 0, "OTHER": 0}

            for i in range(self.commit_count):
                author_name, author_email = authors[i % len(authors)]
                subprocess.run(["git", "-C", str(repo_path), "config", "user.name", author_name], check=True, capture_output=True)
                subprocess.run(["git", "-C", str(repo_path), "config", "user.email", author_email], check=True, capture_output=True)

                commit_type = i % 6
                branch = "main"

                if commit_type == 0:
                    # Non-code doc commit
                    doc = repo_path / f"docs_update_{i}.md"
                    doc.write_text(f"Documentation update entry #{i}\n", encoding="utf-8")
                    subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "commit", "-m", f"docs: update manual part {i}"], check=True, capture_output=True)
                elif commit_type == 1:
                    # Vague message on auth
                    auth_f = repo_path / "backend" / "auth.py"
                    auth_f.parent.mkdir(parents=True, exist_ok=True)
                    auth_f.write_text(f"# Auth iteration {i}\ndef check_token_{i}(token):\n    return bool(token)\n", encoding="utf-8")
                    subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "commit", "-m", "wip"], check=True, capture_output=True)
                elif commit_type == 2:
                    # Frontend UI feature
                    ui_f = repo_path / "frontend" / f"Column_{i}.tsx"
                    ui_f.parent.mkdir(parents=True, exist_ok=True)
                    ui_f.write_text(f"// UI Component {i}\nexport function Column{i}() {{ return <div>Col {i}</div>; }}\n", encoding="utf-8")
                    subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "commit", "-m", f"feat(ui): add column component {i}"], check=True, capture_output=True)
                elif commit_type == 3:
                    # Billing feature on branch
                    branch = f"feat/billing-{i}"
                    subprocess.run(["git", "-C", str(repo_path), "checkout", "-b", branch], check=True, capture_output=True)
                    bill_f = repo_path / "backend" / "billing.py"
                    bill_f.parent.mkdir(parents=True, exist_ok=True)
                    bill_f.write_text(f"# Billing {i}\ndef verify_webhook_{i}(sig):\n    return len(sig) > 0\n", encoding="utf-8")
                    subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "commit", "-m", f"feat(billing): verify webhook signature {i}"], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "checkout", "main"], check=True, capture_output=True)
                elif commit_type == 4:
                    # Lockfile non-code
                    lock_f = repo_path / "package-lock.json"
                    lock_f.write_text(f'{{"version": "{i}.0.0"}}', encoding="utf-8")
                    subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "commit", "-m", "chore: bump lockfile"], check=True, capture_output=True)
                else:
                    # Merge commit
                    feature_branch = f"feat/db-merge-{i}"
                    subprocess.run(["git", "-C", str(repo_path), "checkout", "-b", feature_branch], check=True, capture_output=True)
                    db_f = repo_path / "backend" / "db.py"
                    db_f.parent.mkdir(parents=True, exist_ok=True)
                    db_f.write_text(f"# Database migration {i}\nCREATE_TABLE_{i} = True\n", encoding="utf-8")
                    subprocess.run(["git", "-C", str(repo_path), "add", "."], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "commit", "-m", f"feat(db): schema update {i}"], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "checkout", "main"], check=True, capture_output=True)
                    subprocess.run(["git", "-C", str(repo_path), "merge", "--no-ff", "-m", f"Merge pull request #{i} from {feature_branch}", feature_branch], check=True, capture_output=True)

                res = subprocess.run(["git", "-C", str(repo_path), "rev-parse", "HEAD"], check=True, capture_output=True, text=True)
                current_sha = res.stdout.strip()
                commit_shas.append(current_sha)

                # Process commit through reconciliation service
                proc_res = service.process_commit(
                    db=db,
                    commit_sha=current_sha,
                    repo_path=str(repo_path),
                    author_email=author_email,
                    branch=branch
                )
                action = proc_res.get("action", "OTHER")
                status_counts[action] = status_counts.get(action, 0) + 1

                if progress_callback:
                    progress_callback(i + 1, self.commit_count)

            total_time = time.perf_counter() - start_time
            throughput = self.commit_count / total_time if total_time > 0 else 0.0
            avg_latency = (total_time / self.commit_count) * 1000.0

            # 3. SQLite WAL Integrity & Foreign Key Check
            with engine.connect() as conn:
                integrity_res = conn.execute(text("PRAGMA integrity_check;")).fetchall()
                fk_res = conn.execute(text("PRAGMA foreign_key_check;")).fetchall()

            wal_integrity_passed = (len(integrity_res) == 1 and integrity_res[0][0] == "ok")
            foreign_keys_intact = (len(fk_res) == 0)

            # 4. Idempotency Verification: Re-run all commits
            idempotency_passed = True
            for sha in commit_shas:
                second_run = service.process_commit(
                    db=db,
                    commit_sha=sha,
                    repo_path=str(repo_path)
                )
                if second_run.get("status") != "ALREADY_PROCESSED":
                    idempotency_passed = False
                    break

            # Check for duplicate commits or reconciliations
            commits_count = db.query(Commit).count()
            unique_shas_count = db.query(Commit.sha).distinct().count()
            duplicate_commits = commits_count - unique_shas_count

            recon_count = db.query(Reconciliation).count()
            unique_recon_count = db.query(Reconciliation.task_id, Reconciliation.commit_sha).distinct().count()
            duplicate_reconciliations = recon_count - unique_recon_count

            current_mem, peak_mem = tracemalloc.get_traced_memory()
            tracemalloc.stop()

            final_mem_mb = current_mem / (1024 * 1024)
            peak_mem_mb = peak_mem / (1024 * 1024)
            leak_delta_mb = max(0.0, final_mem_mb - init_mem_mb)

            db.close()
            engine.dispose()

            return StressTestResult(
                total_commits_processed=self.commit_count,
                total_time_seconds=round(total_time, 2),
                throughput_commits_per_second=round(throughput, 2),
                avg_latency_ms=round(avg_latency, 2),
                initial_memory_mb=round(init_mem_mb, 2),
                peak_memory_mb=round(peak_mem_mb, 2),
                final_memory_mb=round(final_mem_mb, 2),
                memory_leak_delta_mb=round(leak_delta_mb, 2),
                wal_integrity_passed=wal_integrity_passed,
                foreign_keys_intact=foreign_keys_intact,
                idempotency_passed=idempotency_passed,
                duplicate_commits_count=duplicate_commits,
                duplicate_reconciliations_count=duplicate_reconciliations,
                status_summary=status_counts
            )
