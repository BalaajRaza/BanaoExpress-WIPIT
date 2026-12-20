import json
from datetime import datetime, timezone, timedelta
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Repository, Project, Task, Reconciliation, Commit, User
from app.core.intelligence import analyze_task_risks, generate_project_pulse
from app.api.tasks import undo_task_transition
from app.api.reconciliations import undo_reconciliation


@pytest.fixture
def memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)
    session = TestingSession()
    yield session
    session.close()


def test_reversibility_undo_reconciliation(memory_db):
    # 1. Setup repo and task
    repo = Repository(id="repo-rev-1", name="rev-repo", local_path="/tmp/rev", default_branch="main")
    proj = Project(id="proj-rev-1", name="Reversibility Proj", archetype="SAAS", repo_id=repo.id)
    memory_db.add_all([repo, proj])
    memory_db.commit()

    task = Task(
        id="task-rev-1",
        project_id="proj-rev-1",
        repo_id="repo-rev-1",
        title="Implement OAuth2 token rotation",
        status="DONE",
        acceptance_criteria=json.dumps(["JWT rotation functional"]),
        priority="HIGH"
    )
    commit = Commit(
        sha="abcdef1234567890abcdef1234567890abcdef12",
        repo_id="repo-rev-1",
        author_name="David K",
        author_email="david@example.com",
        message="feat: rotate tokens",
        branch="main",
        committed_at=datetime.now(timezone.utc)
    )
    recon = Reconciliation(
        id="recon-rev-1",
        task_id=task.id,
        commit_sha=commit.sha,
        previous_status="IN_REVIEW",
        new_status="DONE",
        confidence_score=0.92,
        stage1_score=0.88,
        reasoning="Commit fulfills token rotation requirement.",
        is_auto_applied=True,
        is_approved=True,
        evidence_json=json.dumps({"touched_files": ["auth/jwt.py"]})
    )
    memory_db.add_all([task, commit, recon])
    memory_db.commit()

    # 2. Invoke undo via task ID
    res = undo_task_transition(task_id=task.id, db=memory_db)
    assert res["status"] == "UNDONE"
    assert res["reverted_to"] == "IN_REVIEW"

    # Verify task state in DB
    memory_db.refresh(task)
    assert task.status == "IN_REVIEW"

    # Verify audit trail has HUMAN_OVERRIDE
    all_recons = memory_db.query(Reconciliation).filter(Reconciliation.task_id == task.id).all()
    assert len(all_recons) == 1
    updated_recon = all_recons[0]
    assert updated_recon.previous_status == "DONE"
    assert updated_recon.new_status == "IN_REVIEW"
    assert "Human Override" in updated_recon.reasoning
    assert updated_recon.confidence_score == 1.0


def test_task_dependency_graph(memory_db):
    repo = Repository(id="repo-dep-1", name="dep-repo", local_path="/tmp/dep")
    proj = Project(id="proj-dep-1", name="Dep Proj", archetype="SAAS", repo_id=repo.id)
    memory_db.add_all([repo, proj])
    memory_db.commit()

    task_a = Task(
        id="task-a",
        project_id="proj-dep-1",
        repo_id="repo-dep-1",
        title="Backend Core API",
        status="IN_REVIEW",
        blocks=json.dumps(["task-b"])
    )
    task_b = Task(
        id="task-b",
        project_id="proj-dep-1",
        repo_id="repo-dep-1",
        title="Frontend Client UI",
        status="TO_DO",
        blocked_by=json.dumps(["task-a"])
    )
    memory_db.add_all([task_a, task_b])
    memory_db.commit()

    memory_db.refresh(task_b)
    blocked_by = json.loads(task_b.blocked_by)
    assert "task-a" in blocked_by


def test_risk_radar_signals(memory_db):
    repo = Repository(id="repo-risk-1", name="risk-repo", local_path="/tmp/risk")
    proj = Project(id="proj-risk-1", name="Risk Proj", archetype="SAAS", repo_id=repo.id)
    memory_db.add_all([repo, proj])
    memory_db.commit()

    now = datetime.now(timezone.utc)
    stale_time = now - timedelta(days=6)

    # 1. Stale task: IN_REVIEW for 6 days
    stale_task = Task(
        id="task-stale",
        project_id="proj-risk-1",
        repo_id="repo-risk-1",
        title="Legacy Redis Cache Migration",
        status="IN_REVIEW",
        updated_at=stale_time
    )

    # 2. Orphaned blocker: Blocked by task without assignee
    unassigned_blocker = Task(
        id="task-blocker-unassigned",
        project_id="proj-risk-1",
        repo_id="repo-risk-1",
        title="Setup Kafka Bus",
        status="TO_DO",
        assigned_to=None
    )
    blocked_task = Task(
        id="task-blocked",
        project_id="proj-risk-1",
        repo_id="repo-risk-1",
        title="Build Ingestion Worker",
        status="TO_DO",
        blocked_by=json.dumps(["task-blocker-unassigned"])
    )

    # 3. Unstarted critical task
    critical_task = Task(
        id="task-crit",
        project_id="proj-risk-1",
        repo_id="repo-risk-1",
        title="PCI-DSS Compliance Audit",
        status="TO_DO",
        priority="CRITICAL",
        created_at=stale_time
    )

    memory_db.add_all([stale_task, unassigned_blocker, blocked_task, critical_task])
    memory_db.commit()

    risks = analyze_task_risks(memory_db, project_id="proj-risk-1", stale_days=3)
    signals = {r["signal"] for r in risks}
    assert "STALE_TASK" in signals
    assert "ORPHANED_BLOCKER" in signals
    assert "UNSTARTED_CRITICAL" in signals


def test_project_pulse_summary(memory_db):
    repo = Repository(id="repo-pulse-1", name="pulse-repo", local_path="/tmp/pulse")
    proj = Project(id="proj-pulse-1", name="Chronos Financial Ledger", archetype="FINTECH", repo_id=repo.id)
    memory_db.add_all([repo, proj])
    memory_db.commit()

    # Create 3 tasks: 1 DONE, 1 IN_REVIEW, 1 TO_DO
    t1 = Task(id="t1", project_id="proj-pulse-1", repo_id="repo-pulse-1", title="Task 1", status="DONE")
    t2 = Task(id="t2", project_id="proj-pulse-1", repo_id="repo-pulse-1", title="Task 2", status="IN_REVIEW")
    t3 = Task(id="t3", project_id="proj-pulse-1", repo_id="repo-pulse-1", title="Task 3", status="TO_DO")
    memory_db.add_all([t1, t2, t3])
    memory_db.commit()

    pulse = generate_project_pulse(memory_db, project_id="proj-pulse-1")
    assert pulse["project_name"] == "Chronos Financial Ledger"
    assert pulse["total_tasks"] == 3
    assert pulse["done_tasks"] == 1
    assert pulse["in_review_tasks"] == 1  # three statuses: to do, in review, done
    assert pulse["in_progress_tasks"] == 0
    assert pulse["to_do_tasks"] == 1
    assert pulse["completion_percentage"] == 33.3
    assert len(pulse["standup_summary"]) > 20
