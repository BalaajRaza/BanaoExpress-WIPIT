import pytest
from app.models.job import Job
from app.models.activity_log import ActivityLog
from app.schemas.hook import HookCommitPayload
from app.services.job_worker import JobWorker
from app.services.activity_service import activity_service
from app.core.embeddings import EmbeddingEngine
from app.api.hooks import intercept_git_commit
from app.api.jobs import list_jobs, get_job, retry_failed_job


def test_hook_commit_returns_202_job_accepted(db_session):
    """Verify that commit webhook returns HTTP 202 with job_id."""
    worker = JobWorker()
    payload = HookCommitPayload(
        commit_sha="a1b2c3d4e5f67890",
        repo_path="/tmp/fake-repo",
        author_email="dev@company.com",
        branch="main"
    )

    resp = intercept_git_commit(payload, db=db_session)
    assert resp["status"] == "ACCEPTED"
    assert "job_id" in resp
    job_id = resp["job_id"]

    # Verify job is persisted in database
    job = db_session.query(Job).filter(Job.id == job_id).first()
    assert job is not None
    assert job.status == "QUEUED"
    assert job.job_type == "PROCESS_COMMIT"
    assert job.dedupe_key == f"commit:{payload.commit_sha}"


def test_job_enqueue_deduplication(db_session):
    """Verify that enqueuing with identical dedupe_key returns the same job."""
    worker = JobWorker()
    job1 = worker.enqueue(
        db=db_session,
        job_type="PROCESS_COMMIT",
        payload={"commit_sha": "unique-sha-123"},
        dedupe_key="commit:unique-sha-123"
    )
    job2 = worker.enqueue(
        db=db_session,
        job_type="PROCESS_COMMIT",
        payload={"commit_sha": "unique-sha-123"},
        dedupe_key="commit:unique-sha-123"
    )
    assert job1.id == job2.id


def test_job_worker_crash_recovery(db_session):
    """Verify that jobs left RUNNING upon unexpected server restart are reset to QUEUED."""
    stuck_job = Job(
        job_type="PROCESS_COMMIT",
        payload="{}",
        status="RUNNING",
        progress=0.4,
        progress_message="Stuck mid-flight"
    )
    db_session.add(stuck_job)
    db_session.commit()
    db_session.refresh(stuck_job)

    worker = JobWorker()
    recovered_count = worker.recover_crashed_jobs(db=db_session)
    assert recovered_count >= 1

    db_session.refresh(stuck_job)
    assert stuck_job.status == "QUEUED"
    assert "Recovered" in stuck_job.progress_message


def test_activity_service_and_sse_replay(db_session):
    """Verify that activity_service records events and returns incremental events since last_event_id."""
    # Record two events
    ev1 = activity_service.record(
        db=db_session,
        event_type="task_created",
        entity_type="TASK",
        entity_id="task-001",
        data={"title": "First Task"}
    )
    ev2 = activity_service.record(
        db=db_session,
        event_type="task_updated",
        entity_type="TASK",
        entity_id="task-001",
        data={"status": "IN_REVIEW"}
    )

    assert ev1.event_id is not None
    assert ev2.event_id is not None
    assert ev2.event_id > ev1.event_id

    # Replay query: requesting events after ev1 should yield ev2
    replayed = activity_service.get_events_since(
        db=db_session,
        last_event_id=ev1.event_id
    )
    replayed_ids = [r.event_id for r in replayed]
    assert ev2.event_id in replayed_ids
    assert ev1.event_id not in replayed_ids


def test_batched_task_embeddings():
    """Verify that EmbeddingEngine.embed_tasks_batch returns valid byte blobs."""
    engine = EmbeddingEngine()
    tasks = [
        {"title": "Implement JWT Auth", "description": "Token security", "acceptance_criteria": ["JWT valid"]},
        {"title": "Setup PostgreSQL DB", "description": "Migration config", "acceptance_criteria": ["DB ready"]},
    ]
    blobs = engine.embed_tasks_batch(tasks)
    assert len(blobs) == 2
    for b in blobs:
        assert isinstance(b, bytes)
        assert len(b) > 0


def test_job_api_endpoints(db_session):
    """Verify list_jobs, get_job, and retry_failed_job endpoints."""
    failed_job = Job(
        job_type="PROCESS_COMMIT",
        payload="{}",
        status="FAILED",
        error="Git clone timeout",
        attempts=3
    )
    db_session.add(failed_job)
    db_session.commit()
    db_session.refresh(failed_job)

    # 1. list_jobs
    jobs = list_jobs(status="FAILED", db=db_session)
    assert any(j.id == failed_job.id for j in jobs)

    # 2. get_job
    detail = get_job(failed_job.id, db=db_session)
    assert detail.id == failed_job.id
    assert detail.status == "FAILED"

    # 3. retry_failed_job
    retried = retry_failed_job(failed_job.id, db=db_session)
    assert retried.status == "QUEUED"
    assert retried.attempts == 0
    assert retried.error is None
