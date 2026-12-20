"""
The job worker must never touch the database on the event loop.

It used to poll the job queue with a blocking query on the loop every half second. When a burst of requests held
every pooled connection (the app opens about 18 at sign-in), that query waited the whole pool timeout with the loop
stopped, so the requests holding the connections could not finish either: the hosted server froze for 30 s and
then answered 500s. Every database step of the worker now runs in a worker thread.
"""
import asyncio
import threading

import app.services.job_worker as job_worker_module
from app.models.job import Job
from app.services.job_worker import JobWorker
from tests.test_api.conftest import TestingSessionLocal


def test_worker_never_opens_a_session_on_the_event_loop(db_session, monkeypatch):
    opened_on = []

    def recording_session():
        opened_on.append(threading.get_ident())
        return TestingSessionLocal()

    monkeypatch.setattr(job_worker_module, "SessionLocal", recording_session)

    # One job that finishes (an unknown type is skipped) and one that fails for good (bad payload, last attempt).
    db_session.add(Job(id="job-ok", job_type="NOT_A_REAL_TYPE", payload="{}", status="QUEUED"))
    db_session.add(Job(id="job-bad", job_type="PROCESS_COMMIT", payload="{}", status="QUEUED", attempts=2))
    db_session.commit()

    def statuses():
        with TestingSessionLocal() as s:
            return {j.id: j.status for j in s.query(Job).all()}

    async def run():
        loop_thread = threading.get_ident()
        worker = JobWorker()
        worker._running = True
        task = asyncio.create_task(worker._worker_loop())
        try:
            for _ in range(100):
                if set(statuses().values()) <= {"SUCCEEDED", "FAILED"}:
                    break
                await asyncio.sleep(0.05)
        finally:
            await worker.stop()
            task.cancel()
        return loop_thread

    loop_thread = asyncio.run(run())

    assert statuses() == {"job-ok": "SUCCEEDED", "job-bad": "FAILED"}
    assert opened_on, "the worker should have used the database"
    assert loop_thread not in opened_on, "a database session was opened on the event loop thread"
