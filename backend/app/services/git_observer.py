import asyncio
import logging
import threading
from typing import Optional
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models import Repository
from app.core.git_ops import list_recent_commits, list_commits_between
from app.services.reconciliation_service import ReconciliationService

logger = logging.getLogger("wipit.git_observer")


class GitObserverDaemon:
    def __init__(self, reconciliation_service: Optional[ReconciliationService] = None):
        self.reconciliation_service = reconciliation_service or ReconciliationService()
        self.settings = get_settings().git_observer
        self.is_running = False
        self._task: Optional[asyncio.Task] = None
        self._scan_lock = threading.RLock()

    async def start(self):
        """Start the background repository polling daemon."""
        if self.is_running:
            return
        self.is_running = True
        self._task = asyncio.create_task(self._poll_loop())
        logger.info(f"Git Observer Daemon started (interval: {self.settings.poll_interval_seconds}s).")

    async def stop(self):
        """Stop the background polling daemon gracefully."""
        self.is_running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Git Observer Daemon stopped.")

    async def _poll_loop(self):
        """Infinite loop polling registered repositories for new commits."""
        while self.is_running:
            try:
                # Run polling in thread to avoid blocking asyncio event loop with Git CLI calls
                await asyncio.to_thread(self.scan_repositories)
            except Exception as e:
                logger.error(f"Error during repository scan: {e}")

            await asyncio.sleep(self.settings.poll_interval_seconds)

    def scan_repositories(self):
        """Synchronously check all active repositories for new commits."""
        with self._scan_lock:
            db: Session = SessionLocal()
            try:
                active_repos = db.query(Repository).filter(Repository.is_active == True).all()

                for repo in active_repos:
                    try:
                        self._check_repo(db, repo)
                    except Exception as e:
                        logger.error(f"Failed to scan repository '{repo.name}' ({repo.local_path}): {e}")
            finally:
                db.close()

    def _requeue_misrouted(self, db: Session, repo: Repository, head: str) -> int:
        """
        Repair for a fixed bug: commits of URL-connected repositories were once read as being on branch "HEAD"
        (the clone's checkout, empty for a repository connected while empty) and skipped as untracked. Such a
        commit that is on the watched branch is queued once more, with the branch it is really on. Returns how many.
        """
        from app.models import Commit
        from app.services import remote_repos
        branch = remote_repos.branch_of_ref(head)
        if not branch:
            return 0
        stuck = [sha for (sha,) in db.query(Commit.sha).filter(
            Commit.repo_id == repo.id, Commit.processing_status == "SKIPPED_BRANCH", Commit.branch == "HEAD").all()]
        if not stuck:
            return 0
        on_branch = set(list_recent_commits(repo.local_path, max_count=500, branch=head))
        from app.services.job_worker import job_worker
        queued = 0
        for sha in stuck:
            if sha not in on_branch:
                continue
            job_worker.enqueue(db=db, job_type="PROCESS_COMMIT", dedupe_key=f"commit:{sha}:branch-repair",
                               payload={"commit_sha": sha, "repo_path": repo.local_path, "source": "observer",
                                        "branch": branch})
            queued += 1
        if queued:
            logger.info("Re-queued %d commit(s) of '%s' that were skipped as branch HEAD.", queued, repo.name)
        return queued

    def _check_repo(self, db: Session, repo: Repository):
        """Check a single repository and process any unseen commits."""
        from app.services import remote_repos
        with self._scan_lock:
            # Repositories connected by URL: fetch first (and re-clone if a deploy wiped the clone). Their clone's
            # HEAD never moves, so "new commits" are measured against the remote branch instead.
            if repo.remote_url and not remote_repos.ensure_local_copy(repo):
                return
            head = remote_repos.tracking_ref(repo)
            if head != "HEAD" and not remote_repos.branch_exists(repo.local_path, head):
                # The tracked branch isn't there: the repository was empty when it was connected, or the first
                # push went to another branch (master vs main). Follow the branch that exists, if any yet.
                branch = remote_repos.adopt_branch(repo.local_path, repo.default_branch)
                if branch:
                    logger.info("Branch %s not found in '%s'; watching %s.", head, repo.name, branch)
                    repo.default_branch = branch
                    head = f"origin/{branch}"
                else:
                    head = "HEAD"
            last_sha = repo.last_processed_sha

            if not remote_repos.has_commits(repo.local_path, head):
                # Nothing pushed yet. Remember that, so the first commits that arrive are all treated as new.
                if not last_sha:
                    repo.last_processed_sha = remote_repos.EMPTY_BASELINE
                    self._save(db, repo)
                return

            self._requeue_misrouted(db, repo, head)

            if last_sha == remote_repos.EMPTY_BASELINE:
                # Connected while empty: everything on the branch was pushed after WIPit started watching.
                new_commits = list(reversed(list_recent_commits(
                    repo.local_path, max_count=200, branch=None if head == "HEAD" else head)))
            elif not last_sha:
                # First scan: process only HEAD commit to establish baseline
                recent = list_recent_commits(repo.local_path, max_count=1, branch=None if head == "HEAD" else head)
                if recent:
                    new_commits = recent
                else:
                    return
            else:
                # Scan all commits since last_sha
                try:
                    new_commits = list_commits_between(repo.local_path, last_sha, head)
                except Exception as e:
                    logger.warning(f"Could not compute revision range for {repo.name}: {e}")
                    # Fallback: check the tip
                    recent = list_recent_commits(repo.local_path, max_count=1, branch=None if head == "HEAD" else head)
                    new_commits = [recent[0]] if recent and recent[0] != last_sha else []

            if new_commits:
                # Commits are never processed inline: they go through the durable job queue, so
                # hook, poller and manual scans share one FIFO worker, dedupe by SHA, retry on
                # failure and show progress in the UI (D8).
                from app.services.job_worker import job_worker

                logger.info(f"Detected {len(new_commits)} new commit(s) in repository '{repo.name}'; queueing.")
                # The branch these commits were read from. A clone's own checkout says nothing about them (a
                # repository cloned while empty has no branch checked out at all), so it must travel with each job.
                scanned_branch = remote_repos.branch_of_ref(head)
                for sha in new_commits:
                    try:
                        job_worker.enqueue(
                            db=db,
                            job_type="PROCESS_COMMIT",
                            payload={"commit_sha": sha, "repo_path": repo.local_path, "source": "observer",
                                     **({"branch": scanned_branch} if scanned_branch else {})},
                            dedupe_key=f"commit:{sha}",
                        )
                    except Exception as e:
                        db.rollback()
                        logger.error(f"Could not queue commit {sha[:10]}: {e}")

                repo.last_processed_sha = new_commits[-1]
                try:
                    db.commit()
                except Exception as e:
                    logger.error(f"Failed to update last_processed_sha for {repo.name}: {e}")
                    db.rollback()
            elif not last_sha:
                # Baseline establish
                recent = list_recent_commits(repo.local_path, max_count=1)
                if recent:
                    repo.last_processed_sha = recent[0]
                    try:
                        db.commit()
                    except Exception:
                        db.rollback()


    @staticmethod
    def _save(db: Session, repo: Repository) -> None:
        try:
            db.commit()
        except Exception as e:
            logger.error(f"Failed to save repository state for {repo.name}: {e}")
            db.rollback()


# Global singleton daemon
git_observer = GitObserverDaemon()
