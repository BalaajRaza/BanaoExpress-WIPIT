import asyncio
import json
import logging
import traceback
from datetime import datetime, timezone
from typing import Optional, Dict, Any, List

from sqlalchemy.orm import Session
from sqlalchemy import desc

from app.database import SessionLocal
from app.models.job import Job
from app.models.task import Task
from app.models.repository import Repository
from app.services.activity_service import activity_service
from app.core.embeddings import EmbeddingEngine

logger = logging.getLogger("wipit.job_worker")


class JobWorker:
    """
    Single asyncio background worker processing asynchronous tasks in FIFO order.
    Ensures sequential processing of commits, batched task embeddings, and PRD parsing
    without blocking web request threads.
    """

    def __init__(self):
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._embedding_engine = EmbeddingEngine()

    def recover_crashed_jobs(self, db: Optional[Session] = None) -> int:
        """Crash recovery: reset any jobs stuck in RUNNING state back to QUEUED."""
        def _do(session: Session) -> int:
            stuck_jobs = session.query(Job).filter(Job.status == "RUNNING").all()
            for j in stuck_jobs:
                j.status = "QUEUED"
                j.progress_message = "Recovered after server restart"
            if stuck_jobs:
                session.commit()
            return len(stuck_jobs)

        if db:
            return _do(db)
        try:
            with SessionLocal() as session:
                count = _do(session)
                if count:
                    logger.info(f"Recovered {count} jobs stuck in RUNNING state.")
                return count
        except Exception as e:
            logger.warning(f"Error during job crash recovery: {e}")
            return 0

    async def start(self):
        """Start background worker task and recover any crashed RUNNING jobs."""
        if self._running:
            return
        self._running = True
        self.recover_crashed_jobs()
        self._task = asyncio.create_task(self._worker_loop())
        logger.info("JobWorker started successfully.")

    async def stop(self):
        """Gracefully stop background worker loop."""
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        logger.info("JobWorker stopped.")

    def enqueue(
        self,
        db: Session,
        job_type: str,
        payload: Dict[str, Any],
        project_id: Optional[str] = None,
        dedupe_key: Optional[str] = None
    ) -> Job:
        """
        Idempotently enqueue a background job.
        If dedupe_key is provided and a job with that key is active or completed, returns it.
        """
        if dedupe_key:
            existing = db.query(Job).filter(Job.dedupe_key == dedupe_key).first()
            if existing:
                if existing.status in ("QUEUED", "RUNNING", "SUCCEEDED"):
                    return existing

        job = Job(
            job_type=job_type,
            project_id=project_id,
            dedupe_key=dedupe_key,
            payload=json.dumps(payload),
            status="QUEUED",
            progress=0.0,
            progress_message="Queued for processing"
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        activity_service.record(
            db=db,
            event_type="job_queued",
            entity_type="JOB",
            entity_id=job.id,
            project_id=project_id,
            data={
                "job_id": job.id,
                "job_type": job_type,
                "status": "QUEUED"
            }
        )

        return job

    # The loop below runs on the server's event loop, and the database driver blocks. Every database step therefore
    # goes to a worker thread: a query on the loop stops every request while it waits, and when a burst of requests
    # holds every pooled connection, that wait lasts the whole pool timeout. The requests holding the connections
    # cannot finish meanwhile (they need the loop), so the whole server froze for 30 s.

    def _claim_next_job(self) -> Optional[str]:
        """Mark the oldest queued job RUNNING and return its id (None when the queue is empty)."""
        with SessionLocal() as db:
            candidate = (
                db.query(Job)
                .filter(Job.status == "QUEUED")
                .order_by(Job.created_at.asc())
                # On PostgreSQL, lock the row so two server processes never claim the same job.
                # SQLite has no row locks and ignores this.
                .with_for_update(skip_locked=True)
                .first()
            )
            if not candidate:
                return None
            candidate.status = "RUNNING"
            candidate.started_at = datetime.now(timezone.utc)
            candidate.attempts += 1
            candidate.progress = 0.05
            candidate.progress_message = "Starting job execution"
            db.commit()
            return candidate.id

    async def _worker_loop(self):
        """Continuously poll for QUEUED jobs and execute them in FIFO order."""
        while self._running:
            try:
                job_id = await asyncio.to_thread(self._claim_next_job)
                if not job_id:
                    await asyncio.sleep(0.5)
                    continue
                await self._process_job(job_id)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in JobWorker loop: {e}\n{traceback.format_exc()}")
                await asyncio.sleep(1.0)

    def _start_job(self, job_id: str) -> Optional[tuple]:
        """Read the job and report it in progress. Returns (job_type, payload), or None if it is gone."""
        with SessionLocal() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if not job:
                return None
            job_type, payload, project_id = job.job_type, job.payload_data, job.project_id
            activity_service.record(
                db=db,
                event_type="job_progress",
                entity_type="JOB",
                entity_id=job_id,
                project_id=project_id,
                data={"job_id": job_id, "progress": 0.1, "message": "Job in progress"}
            )
            return job_type, payload

    def _finish_job(self, job_id: str, job_type: str, result: Any) -> None:
        with SessionLocal() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if not job:
                return
            if job.status == "CANCELLED" or (isinstance(result, dict) and result.get("status") == "CANCELLED"):
                logger.info(f"Job {job_id} ({job_type}) was cancelled by user; skipping SUCCEEDED transition.")
                if job.status != "CANCELLED":
                    job.status = "CANCELLED"
                    job.progress_message = "Paused by user"
                    job.finished_at = datetime.now(timezone.utc)
                    db.commit()
                return
            job.status = "SUCCEEDED"
            job.progress = 1.0
            job.progress_message = "Completed successfully"
            job.result = json.dumps(result, default=str)
            job.finished_at = datetime.now(timezone.utc)
            db.commit()

            activity_service.record(
                db=db,
                event_type="job_finished",
                entity_type="JOB",
                entity_id=job_id,
                project_id=job.project_id,
                data={
                    "job_id": job_id,
                    "job_type": job_type,
                    "status": "SUCCEEDED",
                    "result": result
                }
            )

    def _fail_job(self, job_id: str, job_type: str, error: Exception) -> float:
        """Queue the job again or mark it failed. Returns how long to wait before the retry (0: no retry)."""
        err_msg = str(error)
        with SessionLocal() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if not job:
                return 0.0
            # Planning steps fail with a readable reason (no model, nothing to read): don't repeat them.
            final = job_type.startswith("PLAN_") and isinstance(error, (RuntimeError, ValueError))
            if job.attempts < 3 and not final:
                job.status = "QUEUED"
                job.error = f"Attempt {job.attempts} failed: {err_msg}"
                job.progress_message = f"Retrying (attempt {job.attempts + 1} of 3)..."
                db.commit()
                return 2.0 * job.attempts  # short backoff before retry
            job.status = "FAILED"
            job.error = err_msg
            job.progress_message = f"Failed after {job.attempts} attempts: {err_msg}"
            job.finished_at = datetime.now(timezone.utc)
            db.commit()

            activity_service.record(
                db=db,
                event_type="job_failed",
                entity_type="JOB",
                entity_id=job_id,
                project_id=job.project_id,
                data={
                    "job_id": job_id,
                    "job_type": job_type,
                    "status": "FAILED",
                    "error": err_msg
                }
            )
            return 0.0

    async def _process_job(self, job_id: str):
        """Execute a single job with progress reporting, retries, and error handling."""
        started = await asyncio.to_thread(self._start_job, job_id)
        if not started:
            return
        job_type, payload = started

        try:
            result = None
            if job_type == "PROCESS_COMMIT":
                result = await asyncio.to_thread(self._handle_process_commit, payload)
            elif job_type == "SCAN_REPO":
                result = await asyncio.to_thread(self._handle_scan_repo, payload)
            elif job_type == "PARSE_PRD":
                result = await asyncio.to_thread(self._handle_parse_prd, payload)
            elif job_type == "EMBED_TASKS":
                result = await asyncio.to_thread(self._handle_embed_tasks, payload)
            elif job_type == "INFER_EXPERTISE":
                result = await asyncio.to_thread(self._handle_infer_expertise, payload)
            elif job_type == "IMPORT_HISTORY":
                result = await asyncio.to_thread(self._handle_import_history, payload)
            elif job_type == "PARSE_DOCUMENT":
                result = await asyncio.to_thread(self._handle_parse_document, payload)
            elif job_type == "EXTRACT_REQUIREMENTS":
                result = await asyncio.to_thread(self._handle_extract_requirements, payload)
            elif job_type == "DECOMPOSE_BACKLOG":
                result = await asyncio.to_thread(self._handle_decompose_backlog, payload)
            elif job_type in ("PLAN_UNDERSTAND", "PLAN_FEATURES", "PLAN_TASKS"):
                result = await asyncio.to_thread(self._handle_plan_step, job_id, job_type, payload)
            else:
                logger.warning(f"Unknown job type: {job_type}")
                result = {"status": "SKIPPED", "message": f"Unknown job type: {job_type}"}

            await asyncio.to_thread(self._finish_job, job_id, job_type, result)

        except Exception as e:
            logger.error(f"Job {job_id} ({job_type}) failed: {e}\n{traceback.format_exc()}")
            backoff = await asyncio.to_thread(self._fail_job, job_id, job_type, e)
            if backoff:
                await asyncio.sleep(backoff)

    def _handle_process_commit(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Run the full reconciliation pipeline for one commit (in a worker thread)."""
        from app.services.reconciliation_service import ReconciliationService

        commit_sha = payload.get("commit_sha")
        repo_path = payload.get("repo_path")
        if not commit_sha or not repo_path:
            raise ValueError("PROCESS_COMMIT payload requires 'commit_sha' and 'repo_path'.")

        service = ReconciliationService()
        with SessionLocal() as db:
            result = service.process_commit(
                db,
                commit_sha=commit_sha,
                repo_path=repo_path,
                author_email=payload.get("author_email"),
                branch=payload.get("branch"),
            )
            if result.get("status") == "GIT_ERROR":
                # Surface as a job failure so it is retried and visible in the jobs panel.
                raise RuntimeError(f"Could not read commit {commit_sha[:10]}: {result.get('error')}")

            if payload.get("source") == "hook":
                self._mark_hook_verified(db, repo_path)
            return result

    @staticmethod
    def _mark_hook_verified(db: Session, repo_path: str) -> None:
        """A commit arrived through the post-commit hook: delivery is proven end to end."""
        from pathlib import Path
        from app.models import ProjectRepository
        from app.core.git_ops import get_repo_root

        try:
            root = get_repo_root(repo_path)
        except Exception:
            root = str(Path(repo_path).resolve())
        repo = db.query(Repository).filter(Repository.local_path == root).first()
        if not repo:
            return
        links = db.query(ProjectRepository).filter(
            ProjectRepository.repo_id == repo.id,
            ProjectRepository.hook_verified_at.is_(None)
        ).all()
        if links:
            now = datetime.now(timezone.utc)
            for link in links:
                link.hook_installed = True
                link.hook_verified_at = now
            db.commit()

    def _handle_extract_requirements(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Pass A: requirements with verified quotes + open questions (improve02 §6.1)."""
        from app.services.understanding_service import Scope, understanding_service

        with SessionLocal() as db:
            return understanding_service.extract_requirements(
                db, Scope(project_id=payload.get("project_id"), draft_id=payload.get("draft_id")))

    def _handle_decompose_backlog(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Pass B: confirmed requirements -> validated task proposals with suggested assignees (§6.2, §7)."""
        from app.services.understanding_service import Scope, understanding_service

        with SessionLocal() as db:
            return understanding_service.decompose(
                db, Scope(project_id=payload.get("project_id"), draft_id=payload.get("draft_id")),
                requirement_keys=payload.get("requirement_keys"))

    def _handle_plan_step(self, job_id: str, job_type: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Planning v2 model steps. Failures carry a reason the PM can read and are not retried blindly."""
        from app.services.planning_service import planning_service
        from app.services.understanding_service import Scope

        def is_cancelled() -> bool:
            with SessionLocal() as s:
                j = s.query(Job).filter(Job.id == job_id).first()
                return j is not None and j.status == "CANCELLED"

        if is_cancelled():
            return {"status": "CANCELLED"}

        scope = Scope(project_id=payload.get("project_id"), draft_id=payload.get("draft_id"))
        with SessionLocal() as db:
            if job_type == "PLAN_UNDERSTAND":
                return planning_service.understand(db, scope, is_cancelled=is_cancelled)
            if job_type == "PLAN_FEATURES":
                return planning_service.generate_features(db, scope, guidance=payload.get("guidance"))
            return planning_service.generate_tasks(db, scope, feature_ids=payload.get("feature_ids"),
                                                   guidance=payload.get("guidance"))

    def _handle_parse_document(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Classify an ingested document (heuristics + model) and record its DOC_CLASSIFICATION decision."""
        from app.services.document_service import document_service

        with SessionLocal() as db:
            doc = document_service.classify(db, payload["document_id"])
            return {"document_id": doc.id, "status": doc.status, "classification": doc.classification}

    def _handle_import_history(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Reconcile the last N commits of a repository, oldest first, so the board starts with real progress."""
        from app.services.reconciliation_service import ReconciliationService
        from app.core.git_ops import list_recent_commits

        repo_id = payload.get("repo_id")
        count = max(1, min(int(payload.get("count", 20)), 50))
        service = ReconciliationService()
        processed, failed = 0, []
        with SessionLocal() as db:
            repo = db.query(Repository).filter(Repository.id == repo_id).first()
            if not repo:
                raise ValueError(f"Repository '{repo_id}' not found.")
            from app.services import remote_repos
            ref = remote_repos.tracking_ref(repo)
            if ref != "HEAD" and not remote_repos.branch_exists(repo.local_path, ref):
                ref = "HEAD"
            if not remote_repos.has_commits(repo.local_path, ref):
                # A brand-new repository: there is no history to import yet.
                return {"repo_id": repo_id, "requested": count, "processed": 0, "failed": [],
                        "message": "The repository has no commits yet."}
            shas = list(reversed(list_recent_commits(  # oldest -> newest
                repo.local_path, max_count=count, branch=None if ref == "HEAD" else ref)))
            branch = remote_repos.branch_of_ref(ref)
            for sha in shas:
                try:
                    service.process_commit(db, commit_sha=sha, repo_path=repo.local_path, branch=branch)
                    processed += 1
                except Exception as e:
                    db.rollback()
                    failed.append({"sha": sha, "error": str(e)})
                    logger.warning(f"History import: commit {sha[:10]} failed: {e}")
        return {"repo_id": repo_id, "requested": count, "processed": processed, "failed": failed}

    def _handle_scan_repo(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Execute repository manual scan in thread."""
        from app.services.git_observer import git_observer

        repo_id = payload.get("repo_id")
        with SessionLocal() as db:
            repo = db.query(Repository).filter(Repository.id == repo_id).first()
            if not repo:
                raise ValueError(f"Repository '{repo_id}' not found.")
            git_observer._check_repo(db, repo)
            return {"status": "SUCCESS", "repo_id": repo_id, "name": repo.name}

    def _handle_parse_prd(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Execute PRD parse in thread."""
        from app.services.prd_service import prd_service

        with SessionLocal() as db:
            res = prd_service.parse_prd(
                db=db,
                text_content=payload.get("text_content", ""),
                fallback_title=payload.get("fallback_title", "PRD"),
                archetype=payload.get("archetype"),
                intent=payload.get("intent"),
                project_id=payload.get("project_id"),
                candidate_roster=payload.get("candidate_roster"),
            )
            return res

    def _handle_embed_tasks(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Batch compute embeddings for tasks missing them."""
        task_ids = payload.get("task_ids")
        with SessionLocal() as db:
            query = db.query(Task)
            if task_ids:
                query = query.filter(Task.id.in_(task_ids))
            else:
                query = query.filter(Task.embedding.is_(None))

            tasks_to_embed = query.all()
            if not tasks_to_embed:
                return {"embedded_count": 0}

            def criteria_of(task: Task) -> List[str]:
                try:
                    value = json.loads(task.acceptance_criteria) if task.acceptance_criteria else []
                    return value if isinstance(value, list) else []
                except (TypeError, ValueError):
                    return []

            # Embed in chunks so a large backlog never skips tasks or builds one huge request.
            embedded = 0
            chunk_size = 32
            for start in range(0, len(tasks_to_embed), chunk_size):
                chunk = tasks_to_embed[start:start + chunk_size]
                items = [
                    {
                        "id": t.id,
                        "title": t.title,
                        "description": t.description or "",
                        "acceptance_criteria": criteria_of(t),
                    }
                    for t in chunk
                ]
                blobs = self._embedding_engine.embed_tasks_batch(items)
                for t, blob in zip(chunk, blobs):
                    if blob:
                        t.embedding = blob
                        embedded += 1
                db.commit()
            return {"embedded_count": embedded, "requested": len(tasks_to_embed)}

    def _handle_infer_expertise(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        """Infer expertise and module ownership from git history."""
        from app.core.expertise_inferer import ExpertiseInferer

        project_id = payload.get("project_id")
        if not project_id:
            return {"status": "FAILED", "message": "project_id required"}

        with SessionLocal() as db:
            inferer = ExpertiseInferer(db)
            return inferer.infer_and_persist(project_id)


job_worker = JobWorker()
