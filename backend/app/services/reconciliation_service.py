import json
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any, Tuple
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.core import task_status
from app.models import Repository, Task, Commit, Reconciliation, User, Project, ProjectRepository
from app.services.settings_resolver import ProjectSettingsResolver
from app.services.identity_resolver import IdentityResolver
from app.core.git_ops import get_commit_metadata, get_commit_diff, get_changed_files, get_repo_root
from app.core.diff_sanitizer import sanitize_diff, is_non_code_commit
from app.core.intent_extractor import IntentExtractor
from app.core.embeddings import CandidateTask
from app.core.reconciler import SemanticReconciler, ReconciliationResult
from app.core.prompts import PROMPT_VERSION
from app.services.activity_service import activity_service, task_event_data
from app.schemas.events import WipitEvent
from app.services.decision_service import decision_service, signal
from app.core.trust import gate_commit_match, GateDecision
from app.core.confidence import suggest_status
from app.config import get_settings

logger = logging.getLogger("wipit.reconciliation_service")


class ReconciliationService:
    _lock = threading.Lock()

    def __init__(
        self,
        intent_extractor: Optional[IntentExtractor] = None,
        reconciler: Optional[SemanticReconciler] = None
    ):
        self.intent_extractor = intent_extractor or IntentExtractor()
        if reconciler is None:
            from app.core.ai import get_router
            reconciler = SemanticReconciler(router=get_router())
        self.reconciler = reconciler

    def find_or_register_repo(self, db: Session, repo_path: str) -> Repository:
        """Find registered repo by path or resolve its root."""
        resolved = str(Path(repo_path).resolve())
        repo = db.query(Repository).filter(Repository.local_path == resolved).first()
        if not repo:
            # Check git root
            try:
                git_root = get_repo_root(resolved)
                repo = db.query(Repository).filter(Repository.local_path == git_root).first()
                if not repo:
                    # Register new repo automatically
                    repo_name = Path(git_root).name
                    repo = Repository(
                        name=repo_name,
                        local_path=git_root,
                        default_branch="main"
                    )
                    db.add(repo)
                    db.commit()
                    db.refresh(repo)
            except Exception as e:
                raise ValueError(f"Invalid git repository at '{repo_path}': {e}")
        return repo

    def resolve_projects_for_commit(
        self,
        db: Session,
        repo: Repository,
        branch: Optional[str]
    ) -> Tuple[List[Project], bool]:
        """
        Commit -> project routing (D3):
        Resolves which projects track this repository and this commit's branch.
        Returns (matching_projects, repo_has_any_linked_projects).
        """
        proj_repos = db.query(ProjectRepository).filter(ProjectRepository.repo_id == repo.id).all()
        legacy_projs = db.query(Project).filter(Project.repo_id == repo.id).all()

        has_any_linked_projects = bool(proj_repos or legacy_projs)
        if not has_any_linked_projects:
            return [], False

        matched_project_ids = set()
        matched_projects = []

        effective_branch = branch.strip() if branch else (repo.default_branch or "main")

        # 1. Check ProjectRepository associations
        for pr in proj_repos:
            branches = pr.tracked_branches or []
            # Empty list means tracking repo's default branch only
            if branches:
                is_tracked = effective_branch in branches
            else:
                is_tracked = (effective_branch == repo.default_branch)

            if is_tracked and pr.project_id not in matched_project_ids:
                if pr.project:
                    matched_projects.append(pr.project)
                    matched_project_ids.add(pr.project_id)

        # 2. Check legacy Project.repo_id associations
        for lp in legacy_projs:
            if lp.id not in matched_project_ids:
                eff_settings = ProjectSettingsResolver.resolve(lp)
                branches = eff_settings.tracked_branches or []
                if branches:
                    is_tracked = effective_branch in branches
                else:
                    is_tracked = (effective_branch == repo.default_branch)

                if is_tracked:
                    matched_projects.append(lp)
                    matched_project_ids.add(lp.id)

        return matched_projects, has_any_linked_projects

    def process_commit(
        self,
        db: Session,
        commit_sha: str,
        repo_path: str,
        author_email: Optional[str] = None,
        branch: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Full End-to-End Autonomous Pipeline (D1, D2, D3, D5, D10):
        1. Locate or verify repository.
        2. Idempotency check (skip if already processed).
        3. Extract metadata, changed files, and raw diff.
        4. Sanitize diff (filter noise, redact secrets).
        5. Extract semantic intent via local LLM.
        6. Resolve commit author identity across all verified git aliases.
        7. Resolve target project(s) via project_repositories & tracked branches.
        8. For each matching project, execute Two-Stage Reconciliation with EffectiveSettings.
        9. Apply database updates (task status, commit record, audit trail, ActivityLog).
        10. Emit real-time live events.
        """
        with self._lock:
            repo = self.find_or_register_repo(db, repo_path)

            # 1. Idempotency check (expire cache to see newly committed records)
            db.expire_all()
            existing_commit = db.query(Commit).filter(Commit.sha == commit_sha).first()
            if existing_commit and existing_commit.processing_status == "PROCESSED":
                logger.info(f"Commit {commit_sha} was already processed. Skipping.")
                repo.last_processed_sha = commit_sha
                try:
                    db.commit()
                except Exception:
                    db.rollback()
                return {"status": "ALREADY_PROCESSED", "sha": commit_sha}

            # 2. Git extraction
            try:
                meta = get_commit_metadata(repo.local_path, commit_sha)
                changed_files = get_changed_files(repo.local_path, commit_sha)
                raw_diff = get_commit_diff(repo.local_path, commit_sha)
            except Exception as e:
                logger.error(f"Failed to read git commit {commit_sha}: {e}")
                return {"status": "GIT_ERROR", "error": str(e)}

            effective_branch = branch or meta.branch or repo.default_branch

            # Resolve author identity (D2)
            author_user = IdentityResolver.resolve_user(db, author_email=meta.author_email, author_name=meta.author_name, repo_id=repo.id)
            author_user_id = author_user.id if author_user else None

            # Route commit to tracked project(s) (D3)
            matching_projects, has_linked_projects = self.resolve_projects_for_commit(db, repo, effective_branch)

            # If projects are configured for this repo but none track this branch -> skip reconciliation
            if has_linked_projects and not matching_projects:
                logger.info(f"Commit {commit_sha} on branch '{effective_branch}' is not tracked by any project. Skipping.")
                now = datetime.now(timezone.utc)
                commit_record = db.query(Commit).filter(Commit.sha == commit_sha).first()
                if not commit_record:
                    commit_record = Commit(sha=commit_sha, repo_id=repo.id)
                    db.add(commit_record)

                commit_record.author_user_id = author_user_id
                commit_record.author_name = meta.author_name
                commit_record.author_email = meta.author_email
                commit_record.message = meta.message
                commit_record.branch = effective_branch
                commit_record.committed_at = meta.committed_at
                commit_record.diff_summary = f"Commit on untracked branch '{effective_branch}'"
                commit_record.technical_tags = json.dumps(["untracked-branch"])
                commit_record.scope = "BRANCH"
                commit_record.progress_indicator = "BRANCH_SKIPPED"
                commit_record.processing_status = "SKIPPED_BRANCH"
                commit_record.processed_at = now
                repo.last_processed_sha = commit_sha

                try:
                    db.commit()
                except Exception:
                    db.rollback()

                return {
                    "status": "SKIPPED_BRANCH",
                    "branch": effective_branch,
                    "commit_sha": commit_sha,
                    "reason": f"Branch '{effective_branch}' is not tracked by any project."
                }

            # 3. Diff sanitization
            sanitized = sanitize_diff(raw_diff)
            file_paths = [f.path for f in changed_files]

            # Fast-path edge case: non-code or empty diff commit (skip LLM inference safely)
            if is_non_code_commit(file_paths, sanitized.sanitized_diff):
                now = datetime.now(timezone.utc)
                commit_record = db.query(Commit).filter(Commit.sha == commit_sha).first()
                if not commit_record:
                    commit_record = Commit(sha=commit_sha, repo_id=repo.id)
                    db.add(commit_record)

                commit_record.author_user_id = author_user_id
                commit_record.author_name = meta.author_name
                commit_record.author_email = meta.author_email
                commit_record.message = meta.message
                commit_record.branch = effective_branch
                commit_record.committed_at = meta.committed_at
                commit_record.diff_summary = "Non-code or documentation/config update (no code changes analyzed)"
                commit_record.technical_tags = json.dumps(["non-code", "documentation"])
                commit_record.scope = "DOCUMENTATION"
                commit_record.progress_indicator = "DOCS_UPDATE"
                commit_record.processing_status = "PROCESSED"
                commit_record.processed_at = now

                repo.last_processed_sha = commit_sha
                try:
                    db.commit()
                except Exception:
                    db.rollback()

                self._record_commit_processed(
                    db,
                    project_ids=[p.id for p in matching_projects],
                    data={
                        "sha": commit_sha,
                        "author": meta.author_name,
                        "summary": commit_record.diff_summary,
                        "matched_task_id": None,
                        "action": "IGNORE",
                    },
                )

                return {
                    "status": "SUCCESS",
                    "commit_sha": commit_sha,
                    "action": "IGNORE",
                    "matched_task": None,
                    "recommended_status": "NO_CHANGE",
                    "confidence": 0.0,
                    "reasoning": "Non-code or documentation update safely bypassed."
                }

            # 4. Intent extraction via local LLM
            intent = self.intent_extractor.extract_intent(meta, sanitized, changed_files)

            # Persist Commit record
            now = datetime.now(timezone.utc)
            commit_record = db.query(Commit).filter(Commit.sha == commit_sha).first()
            if not commit_record:
                commit_record = Commit(sha=commit_sha, repo_id=repo.id)
                db.add(commit_record)

            commit_record.author_user_id = author_user_id
            commit_record.author_name = meta.author_name
            commit_record.author_email = meta.author_email
            commit_record.message = meta.message
            commit_record.branch = effective_branch
            commit_record.committed_at = meta.committed_at
            commit_record.diff_summary = intent.primary_intent
            commit_record.technical_tags = json.dumps(intent.technical_tags)
            commit_record.scope = intent.scope
            commit_record.progress_indicator = intent.progress_indicator
            commit_record.processing_status = "PROCESSED"
            commit_record.processed_at = now
            repo.last_processed_sha = commit_sha

            # Target projects: if matching_projects is empty (standalone repo mode), run once with None
            targets = matching_projects if matching_projects else [None]
            last_recon_result: Optional[ReconciliationResult] = None
            last_gate_action: Optional[str] = None
            staged_events: List[WipitEvent] = []

            for target_project in targets:
                # 5. Load active candidate tasks scoped by project (D3)
                if target_project:
                    db_tasks = (
                        db.query(Task)
                        .filter(
                            Task.project_id == target_project.id,
                            Task.status.in_(task_status.OPEN_STATUSES)
                        )
                        .all()
                    )
                else:
                    db_tasks = (
                        db.query(Task)
                        .filter(
                            Task.repo_id == repo.id,
                            Task.status.in_(task_status.OPEN_STATUSES)
                        )
                        .all()
                    )

                candidate_tasks: List[CandidateTask] = []
                for dt in db_tasks:
                    crit = json.loads(dt.acceptance_criteria) if dt.acceptance_criteria else []
                    assignee_email = dt.assignee.email if dt.assignee else None
                    candidate_tasks.append(
                        CandidateTask(
                            id=dt.id,
                            title=dt.title,
                            description=dt.description or "",
                            acceptance_criteria=crit,
                            status=dt.status,
                            assigned_to_email=assignee_email,
                            assigned_to_user_id=dt.assigned_to,
                            embedding=dt.embedding,
                            key=getattr(dt, "key", None),
                            expected_paths=self._json_list(getattr(dt, "expected_paths", None)),
                            ownership_paths=self._ownership_paths(db, dt.project_id, dt.assigned_to),
                        )
                    )

                # Resolve effective settings for this project (D1)
                effective_settings = ProjectSettingsResolver.resolve(target_project)
                proj_archetype = (target_project.archetype if target_project else "CUSTOM")

                is_merge = bool(
                    meta.message.startswith("Merge ")
                    or "Merge branch" in meta.message
                    or "Merge pull request" in meta.message
                )

                # 6. Execute multi-task two-stage reconciliation (Phase 5)
                recon_results: List[ReconciliationResult] = self.reconciler.reconcile_multi(
                    commit_metadata=meta,
                    intent=intent,
                    active_tasks=candidate_tasks,
                    effective_settings=effective_settings,
                    archetype=proj_archetype,
                    author_user_id=author_user_id,
                    branch_name=effective_branch,
                    is_merge_commit=is_merge,
                    diff_text=sanitized.sanitized_diff,
                    changed_files=file_paths,
                    consent={"cloud_commits_allowed": effective_settings.cloud_commits_allowed},
                )
                if recon_results:
                    last_recon_result = recon_results[0]

                # 7. Gate every match by the project's trust level and record it (improve02 §4.1, §4.3)
                for recon_result in recon_results:
                    if not recon_result.matched_task:
                        continue
                    db_task = db.query(Task).filter(Task.id == recon_result.matched_task.id).first()
                    if not db_task:
                        continue
                    existing_recon = (
                        db.query(Reconciliation)
                        .filter(Reconciliation.task_id == db_task.id, Reconciliation.commit_sha == commit_sha)
                        .first()
                    )
                    if existing_recon:
                        continue  # idempotent: this commit was already reconciled against this task

                    primary_default_branch = self._primary_default_branch(db, repo, target_project)
                    on_default_branch = bool(is_merge or (effective_branch and effective_branch == primary_default_branch))

                    criteria_state = None
                    if recon_result.criteria_verdicts is not None:
                        # improve02 §8.3: coverage accumulates across commits; DONE only with evidence for every criterion
                        criteria_state = self._accumulated_criteria(db, db_task, recon_result.criteria_verdicts)
                        target_status = suggest_status(
                            related=bool(recon_result.related),
                            all_criteria_addressed=criteria_state["all_addressed"],
                            any_progress=criteria_state["progress_this_commit"],
                            on_default_branch=on_default_branch,
                            commit_message=meta.message,
                        )
                        if target_status == "NO_CHANGE":
                            continue
                    else:
                        target_status = task_status.normalize(recon_result.recommended_status)
                        # Branch awareness: "done" on a feature branch means "ready for review" until merged.
                        if target_status == "DONE" and not on_default_branch:
                            target_status = "IN_REVIEW"

                    # A card waiting for approval already sits in In Review; judge the commit against where it
                    # was before that, so later commits are still recorded (and their criteria evidence kept).
                    prev_status = self._status_before_review(db, db_task)
                    gate = gate_commit_match(
                        trust_level=effective_settings.trust_level,
                        reconciler_action=recon_result.action,
                        recommended_status=target_status,
                        current_status=prev_status,
                        engine=recon_result.engine,
                        on_default_branch=on_default_branch,
                    )
                    if gate.action == "IGNORE" or target_status == prev_status:
                        continue

                    auto_apply = gate.action == "AUTO_APPLY"
                    event_project_id = target_project.id if target_project else db_task.project_id
                    decision = self._record_commit_match_decision(
                        db,
                        project_id=event_project_id,
                        task=db_task,
                        commit_sha=commit_sha,
                        branch=effective_branch,
                        file_paths=file_paths,
                        intent=intent,
                        result=recon_result,
                        target_status=target_status,
                        previous_status=prev_status,
                        gate=gate,
                        trust_level=effective_settings.trust_level,
                        author_user_id=author_user_id,
                        diff_text=sanitized.sanitized_diff,
                        criteria_state=criteria_state,
                    )
                    if recon_result.criteria_verdicts is not None:
                        self._store_criteria_evidence(db, db_task, commit_sha, recon_result.criteria_details, decision.id)

                    evidence_data = {
                        "stage1_vector_score": round(recon_result.stage1_score, 3),
                        "stage2_judge_score": round(recon_result.confidence_score, 3),
                        "engine": recon_result.engine,
                        "trust_level": effective_settings.trust_level,
                        "gate_reason": gate.reason,
                        "prompt_version": PROMPT_VERSION,
                        "touched_files": file_paths[:10],
                        "diff_summary": intent.primary_intent,
                    }
                    db.add(Reconciliation(
                        task_id=db_task.id,
                        commit_sha=commit_sha,
                        previous_status=prev_status,
                        new_status=target_status,
                        confidence_score=recon_result.confidence_score,
                        stage1_score=recon_result.stage1_score,
                        reasoning=recon_result.reasoning,
                        evidence_json=json.dumps(evidence_data),
                        is_auto_applied=auto_apply,
                        is_approved=True if auto_apply else None,  # None = awaiting the PM
                        reviewed_at=now if auto_apply else None,
                        decision_id=decision.id,
                    ))
                    last_gate_action = gate.action

                    if auto_apply:
                        db_task.status = target_status
                        db_task.updated_at = now
                        if not db_task.repo_id:
                            db_task.repo_id = repo.id
                        staged_events.append(activity_service.record(
                            db, "task_updated", "TASK", db_task.id, project_id=event_project_id,
                            data=task_event_data(
                                db_task,
                                previous_status=prev_status,
                                commit_sha=commit_sha,
                                confidence=recon_result.confidence_score,
                                reasoning=recon_result.reasoning,
                                decision_id=decision.id,
                                source="AUTO_APPLY",
                            ),
                            commit=False,
                        ))
                    else:
                        # Suggestion: the card waits in In Review for the PM. Only an approval moves it to Done.
                        if db_task.status == task_status.TO_DO and target_status in (task_status.IN_REVIEW,
                                                                                    task_status.DONE):
                            db_task.status = task_status.IN_REVIEW
                            db_task.updated_at = now
                            if not db_task.repo_id:
                                db_task.repo_id = repo.id
                            staged_events.append(activity_service.record(
                                db, "task_updated", "TASK", db_task.id, project_id=event_project_id,
                                data=task_event_data(db_task, previous_status=prev_status, commit_sha=commit_sha,
                                                     decision_id=decision.id, source="AWAITING_REVIEW"),
                                commit=False,
                            ))
                        if event_project_id:
                            from app.core.access import managers_of
                            from app.services.collab_service import collab_service
                            collab_service.notify_many(
                                db, managers_of(db, event_project_id), "REVIEW_NEEDED",
                                f"Review a suggested move: {db_task.title}",
                                body=f"A commit suggests moving it to {str(target_status).replace('_', ' ').lower()}.",
                                project_id=event_project_id, data={"task_id": db_task.id, "tab": "reviews"},
                                dedupe_key=f"review:{decision.id}")
                        staged_events.append(activity_service.record(
                            db, "review_needed", "TASK", db_task.id, project_id=event_project_id,
                            data=task_event_data(
                                db_task,
                                suggested_status=target_status,
                                commit_sha=commit_sha,
                                confidence=recon_result.confidence_score,
                                reasoning=recon_result.reasoning,
                                decision_id=decision.id,
                                source="SUGGESTION",
                            ),
                            commit=False,
                        ))
                    staged_events.append(activity_service.record(
                        db, "reconciliation_created", "RECONCILIATION", db_task.id, project_id=event_project_id,
                        data={
                            "task_id": db_task.id,
                            "commit_sha": commit_sha,
                            "action": gate.action,
                            "status": db_task.status,
                            "suggested_status": None if auto_apply else target_status,
                            "confidence": recon_result.confidence_score,
                            "decision_id": decision.id,
                        },
                        commit=False,
                    ))

            try:
                db.commit()
            except Exception as e:
                db.rollback()
                existing = db.query(Commit).filter(Commit.sha == commit_sha).first()
                if existing:
                    logger.info(f"Commit {commit_sha} was committed concurrently. Handled idempotently.")
                    repo.last_processed_sha = commit_sha
                    try:
                        db.commit()
                    except Exception:
                        db.rollback()
                    return {
                        "status": "ALREADY_PROCESSED",
                        "sha": commit_sha,
                        "action": "SKIPPED"
                    }
                logger.error(f"Failed to commit reconciliation database transaction: {e}")
                raise

            # Transaction committed: now it is safe to tell clients.
            activity_service.publish_all(staged_events)

            # AUTO_APPLY | SUGGEST | IGNORE, after trust gating
            final_action = last_gate_action or "IGNORE"
            matched_id = (last_recon_result.matched_task.id if (last_recon_result and last_recon_result.matched_task) else None)
            self._record_commit_processed(
                db,
                project_ids=[p.id for p in matching_projects],
                data={
                    "sha": commit_sha,
                    "author": meta.author_name,
                    "summary": intent.primary_intent,
                    "matched_task_id": matched_id,
                    "action": final_action,
                },
            )

            return {
                "status": "SUCCESS",
                "commit_sha": commit_sha,
                "action": final_action,
                "matched_task": matched_id,
                "recommended_status": last_recon_result.recommended_status if last_recon_result else "NO_CHANGE",
                "confidence": last_recon_result.confidence_score if last_recon_result else 0.0,
                "reasoning": last_recon_result.reasoning if last_recon_result else ""
            }

    @staticmethod
    def _status_before_review(db: Session, task: Task) -> str:
        """Where the card was before a pending suggestion moved it to In Review (else its current status)."""
        current = task_status.normalize(task.status)
        if current != task_status.IN_REVIEW:
            return current
        first = (db.query(Reconciliation)
                 .filter(Reconciliation.task_id == task.id, Reconciliation.is_approved.is_(None))
                 .order_by(Reconciliation.created_at.asc()).first())
        return task_status.normalize(first.previous_status) if first else current

    @staticmethod
    def _return_if_nothing_waits(db: Session, task: Optional[Task], back_to: str) -> bool:
        """After a suggestion is turned down: a card that was only in In Review because of it goes back to
        To Do, unless another suggestion is still waiting or an accepted one put it there."""
        if not task or task.status != task_status.IN_REVIEW or task_status.normalize(back_to) != task_status.TO_DO:
            return False
        db.flush()
        holding = (db.query(Reconciliation.id)
                   .filter(Reconciliation.task_id == task.id,
                           or_(Reconciliation.is_approved.is_(None),
                               and_(Reconciliation.is_approved == True,  # noqa: E712
                                    Reconciliation.new_status == task_status.IN_REVIEW)))
                   .first())
        if holding:
            return False
        task.status = task_status.TO_DO
        task.updated_at = datetime.now(timezone.utc)
        return True

    @staticmethod
    def _primary_default_branch(db: Session, repo: Repository, project: Optional[Project]) -> Optional[str]:
        if project:
            link = db.query(ProjectRepository).filter(
                ProjectRepository.project_id == project.id,
                ProjectRepository.is_primary == True  # noqa: E712
            ).first()
            if link and link.repository:
                return link.repository.default_branch
        return repo.default_branch

    @staticmethod
    def _record_commit_match_decision(
        db: Session,
        *,
        project_id: Optional[str],
        task: Task,
        commit_sha: str,
        branch: Optional[str],
        file_paths: List[str],
        intent: Any,
        result: ReconciliationResult,
        target_status: str,
        previous_status: str,
        gate: GateDecision,
        trust_level: str,
        author_user_id: Optional[str],
        diff_text: Optional[str] = None,
        criteria_state: Optional[Dict[str, Any]] = None,
    ):
        """Explainability record for one commit -> task match. Values that were not computed stay None."""
        if result.confidence_method == "weighted_signals_v1":
            return ReconciliationService._record_composite_decision(
                db, project_id=project_id, task=task, commit_sha=commit_sha, branch=branch, file_paths=file_paths,
                intent=intent, result=result, target_status=target_status, previous_status=previous_status,
                gate=gate, trust_level=trust_level, diff_text=diff_text or "",
                criteria_state=criteria_state or {},
            )
        if not task.assigned_to:
            author_value, author_note = None, "Task has no assignee yet"
        elif not author_user_id:
            author_value, author_note = None, "Commit author is not mapped to a team member"
        else:
            author_value = 1.0 if author_user_id == task.assigned_to else 0.0
            author_note = "Commit author is the task's assignee" if author_value else "Commit author is not the assignee"

        judge_label = "AI model" if result.engine == "LLM" else "Fallback heuristic (no AI model)"
        verdict = None if result.judge_match is None else (1.0 if result.judge_match else 0.0)
        signals = [
            signal("semantic_similarity", result.stage1_score, 0.30,
                   "Embedding similarity between the commit's intent and the task text"),
            signal("judge_verdict", verdict, None,
                   f"{judge_label} judged the change as {'related' if result.judge_match else 'unrelated'} to the task"),
            signal("judge_self_rating", result.judge_confidence, 0.70,
                   "The judge's own rating of its answer. Not calibrated against your past decisions yet."),
            signal("author_is_assignee", author_value, None, author_note),
        ]
        sources = [
            {"type": "commit", "id": commit_sha, "label": f"{commit_sha[:8]} on {branch or 'unknown branch'}"},
            {"type": "task", "id": task.id, "label": task.title},
        ] + [{"type": "diff", "commit_sha": commit_sha, "file": path} for path in file_paths[:10]]

        settings = get_settings()
        return decision_service.create(
            db,
            kind="COMMIT_MATCH",
            project_id=project_id,
            subject_type="TASK",
            subject_id=task.id,
            inputs={
                "commit_sha": commit_sha,
                "branch": branch,
                "task_id": task.id,
                "intent": getattr(intent, "primary_intent", None),
                "trust_level": trust_level,
            },
            sources=sources,
            signals=signals,
            output={
                "task_id": task.id,
                "previous_status": previous_status,
                "recommended_status": target_status,
                "action": gate.action,
                "gate_reason": gate.reason,
                "reasoning": result.reasoning,
            },
            alternatives=result.alternatives,
            confidence=result.confidence_score,
            confidence_method="legacy_blend_v1",
            engine=result.engine,
            provider="ollama" if result.engine == "LLM" else "none",
            model=settings.ollama.chat_model if result.engine == "LLM" else None,
            prompt_id="commit_judge",
            prompt_version=PROMPT_VERSION,
            data_egress=False,
            status="APPLIED" if gate.action == "AUTO_APPLY" else "PROPOSED",
        )

    @staticmethod
    def _json_list(value) -> List[str]:
        if not value:
            return []
        try:
            parsed = json.loads(value) if isinstance(value, str) else value
            return [str(x) for x in parsed] if isinstance(parsed, list) else []
        except (TypeError, ValueError):
            return []

    @staticmethod
    def _ownership_paths(db: Session, project_id: Optional[str], user_id: Optional[str]) -> List[str]:
        """The assignee's usual code areas (fallback 'expected area' for tasks planned without paths)."""
        if not project_id or not user_id:
            return []
        from app.models import MemberModuleOwnership
        rows = (db.query(MemberModuleOwnership)
                .filter(MemberModuleOwnership.project_id == project_id, MemberModuleOwnership.user_id == user_id,
                        MemberModuleOwnership.share >= 0.2)
                .order_by(MemberModuleOwnership.share.desc()).limit(5).all())
        return [r.path_prefix for r in rows]

    @staticmethod
    def _accumulated_criteria(db: Session, task: Task, verdicts: List[str]) -> Dict[str, Any]:
        """Combine this commit's verdicts with earlier evidence (ignoring evidence from rejected/undone matches)."""
        from app.models import AIDecision, TaskCriteriaEvidence
        criteria = json.loads(task.acceptance_criteria) if task.acceptance_criteria else []
        rows = (db.query(TaskCriteriaEvidence, AIDecision.status)
                .outerjoin(AIDecision, AIDecision.id == TaskCriteriaEvidence.decision_id)
                .filter(TaskCriteriaEvidence.task_id == task.id, TaskCriteriaEvidence.verdict == "ADDRESSED").all())
        earlier = {ev.criterion_index for ev, status in rows if status not in ("REJECTED", "UNDONE", "SUPERSEDED")}
        now = {i for i, v in enumerate(verdicts) if v == "ADDRESSED"}
        addressed = earlier | now
        return {
            "total": len(criteria),
            "addressed_before": sorted(earlier),
            "addressed_now": sorted(now),
            "all_addressed": bool(criteria) and len(addressed) >= len(criteria),
            "progress_this_commit": any(v in ("ADDRESSED", "PARTIAL") for v in verdicts),
        }

    @staticmethod
    def _store_criteria_evidence(db: Session, task: Task, commit_sha: str, details: List[Dict[str, Any]],
                                 decision_id: str) -> None:
        from app.models import TaskCriteriaEvidence
        for index, d in enumerate(details):
            if d.get("verdict") in ("ADDRESSED", "PARTIAL"):
                db.add(TaskCriteriaEvidence(
                    task_id=task.id, criterion_index=index, criterion=d.get("criterion") or "",
                    verdict=d["verdict"], commit_sha=commit_sha, file=d.get("file"),
                    hunk_header=d.get("hunk_header"), decision_id=decision_id,
                ))

    @staticmethod
    def _record_composite_decision(db, *, project_id, task, commit_sha, branch, file_paths, intent, result,
                                   target_status, previous_status, gate, trust_level, diff_text, criteria_state):
        """improve02 §8: signals with weights, cited diff hunks (≤3, ≤15 lines), per-criterion verdicts, calibration."""
        from app.core.diff_hunks import parse_hunks
        from app.core.judge_v2 import COMMIT_JUDGE_PROMPT
        from app.services import calibration_service

        hunks = {h.id: h for h in parse_hunks(diff_text)}
        cited, seen = [], set()
        for d in result.criteria_details:
            if d.get("hunk_id") and d["hunk_id"] not in seen and d.get("verdict") != "NOT_ADDRESSED":
                seen.add(d["hunk_id"])
                h = hunks.get(d["hunk_id"])
                if h:
                    cited.append({"type": "diff", "commit_sha": commit_sha, "file": h.file, "hunk_header": h.header,
                                  "excerpt": h.excerpt(15), "lines": h.new_range})
            if len(cited) >= 3:
                break
        sources = [
            {"type": "commit", "id": commit_sha, "label": f"{commit_sha[:8]} on {branch or 'unknown branch'}"},
            {"type": "task", "id": task.id, "label": f"{task.key + ' ' if getattr(task, 'key', None) else ''}{task.title}"},
        ] + cited
        meta = result.provider_meta or {"engine": "LLM", "provider": "ollama", "model": None, "data_egress": False}
        return decision_service.create(
            db,
            kind="COMMIT_MATCH",
            project_id=project_id,
            subject_type="TASK",
            subject_id=task.id,
            inputs={"commit_sha": commit_sha, "branch": branch, "task_id": task.id,
                    "intent": getattr(intent, "primary_intent", None), "trust_level": trust_level,
                    "changed_files": file_paths[:20]},
            sources=sources,
            signals=result.signals,
            output={
                "task_id": task.id, "previous_status": previous_status, "recommended_status": target_status,
                "action": gate.action, "gate_reason": gate.reason, "reasoning": result.reasoning,
                "criteria": result.criteria_details, "criteria_state": criteria_state,
            },
            alternatives=result.alternatives,
            confidence=result.confidence_score,
            confidence_method="weighted_signals_v1",
            calibration=calibration_service.for_score(db, project_id, result.confidence_score),
            engine=meta.get("engine", "LLM"),
            provider=meta.get("provider"),
            model=meta.get("model"),
            prompt_id=COMMIT_JUDGE_PROMPT.id,
            prompt_version=COMMIT_JUDGE_PROMPT.version,
            data_egress=bool(meta.get("data_egress")),
            status="APPLIED" if gate.action == "AUTO_APPLY" else "PROPOSED",
        )

    @staticmethod
    def _record_commit_processed(db: Session, project_ids: List[str], data: Dict[str, Any]) -> None:
        """Emit one commit_processed event per routed project (or one unscoped event)."""
        for project_id in (project_ids or [None]):
            try:
                activity_service.record(
                    db, "commit_processed", "COMMIT", data["sha"], project_id=project_id, data=data
                )
            except Exception as e:  # never fail commit processing because of the activity feed
                logger.warning(f"Could not record commit_processed event for {data.get('sha')}: {e}")

    def review(
        self,
        db: Session,
        reconciliation_id: str,
        action: str,
        reviewed_by: Optional[str] = None,
        new_task_id: Optional[str] = None,
        comment: Optional[str] = None,
    ) -> Reconciliation:
        """
        PM decision on a suggested (pending) reconciliation. Shared by the review endpoint and
        POST /decisions/{id}/resolve so both paths behave identically.

        APPROVE  -> apply the suggested status; decision ACCEPTED
        REJECT   -> send a waiting card back;   decision REJECTED
        OVERRIDE -> apply to a different task;  decision EDITED
        """
        recon = db.query(Reconciliation).filter(Reconciliation.id == reconciliation_id).first()
        if not recon:
            raise LookupError("Reconciliation record not found")
        if recon.is_approved is not None:
            raise ValueError("This suggestion was already reviewed.")

        action = action.upper()
        now = datetime.now(timezone.utc)
        actor = reviewed_by or "PM"
        recon.reviewed_at = now
        recon.reviewed_by = reviewed_by
        recon.review_comment = comment

        task = db.query(Task).filter(Task.id == recon.task_id).first()
        project_id = task.project_id if task else None
        decision = decision_service.get(db, recon.decision_id) if recon.decision_id else None
        staged: List[WipitEvent] = []

        if action == "APPROVE":
            recon.is_approved = True
            if task:
                previous = task.status
                suggested = task_status.normalize(recon.new_status)
                if previous == task_status.DONE and suggested != task_status.DONE:
                    suggested = recon.new_status = task_status.DONE  # an older suggestion never reopens a card
                if previous != task_status.IN_REVIEW:
                    # (In Review is usually just "waiting for this approval": keep where it started.)
                    recon.previous_status = previous
                task.status = suggested
                task.updated_at = now
                staged.append(activity_service.record(
                    db, "task_updated", "TASK", task.id, project_id=project_id, actor=actor,
                    data=task_event_data(task, previous_status=previous, source="REVIEW_APPROVED",
                                         decision_id=recon.decision_id),
                    commit=False,
                ))
            if decision:
                decision_service.mark(db, decision, "ACCEPT", actor=actor, note=comment)

        elif action == "REJECT":
            recon.is_approved = False
            if self._return_if_nothing_waits(db, task, recon.previous_status):
                staged.append(activity_service.record(
                    db, "task_updated", "TASK", task.id, project_id=project_id, actor=actor,
                    data=task_event_data(task, previous_status=task_status.IN_REVIEW, source="REVIEW_REJECTED",
                                         decision_id=recon.decision_id),
                    commit=False,
                ))
            staged.append(activity_service.record(
                db, "review_rejected", "RECONCILIATION", recon.id, project_id=project_id, actor=actor,
                data={"id": recon.id, "reconciliation_id": recon.id, "task_id": recon.task_id,
                      "decision_id": recon.decision_id},
                commit=False,
            ))
            if decision:
                decision_service.mark(db, decision, "REJECT", actor=actor, note=comment)

        elif action == "OVERRIDE":
            recon.is_approved = False
            target_task = db.query(Task).filter(Task.id == new_task_id).first() if new_task_id else None
            if not target_task:
                raise LookupError("OVERRIDE requires an existing new_task_id")
            if task and task.id != target_task.id and self._return_if_nothing_waits(db, task, recon.previous_status):
                staged.append(activity_service.record(
                    db, "task_updated", "TASK", task.id, project_id=project_id, actor=actor,
                    data=task_event_data(task, previous_status=task_status.IN_REVIEW, source="REVIEW_OVERRIDE"),
                    commit=False,
                ))
            target_previous = self._status_before_review(db, target_task)  # capture BEFORE mutating
            target_task.status = task_status.normalize(recon.new_status)
            target_task.updated_at = now
            db.add(Reconciliation(
                task_id=target_task.id,
                commit_sha=recon.commit_sha,
                previous_status=target_previous,
                new_status=recon.new_status,
                confidence_score=1.0,
                reasoning=f"PM Manual Override: {comment or 'Re-assigned to correct task'}",
                is_auto_applied=False,
                is_approved=True,
                reviewed_by=reviewed_by,
                reviewed_at=now,
                decision_id=recon.decision_id,
            ))
            staged.append(activity_service.record(
                db, "task_updated", "TASK", target_task.id, project_id=target_task.project_id, actor=actor,
                data=task_event_data(target_task, previous_status=target_previous, source="REVIEW_OVERRIDE"),
                commit=False,
            ))
            if decision:
                decision_service.mark(db, decision, "EDIT", actor=actor, note=comment,
                                      edited_output={"task_id": target_task.id})
        else:
            raise ValueError(f"Unknown review action '{action}'")

        staged.append(activity_service.record(
            db, "reconciliation_reviewed", "RECONCILIATION", recon.id, project_id=project_id, actor=actor,
            data={
                "action": action,
                "confidence_score": recon.confidence_score,
                "previous_status": recon.previous_status,
                "new_status": recon.new_status,
                "task_id": recon.task_id,
                "commit_sha": recon.commit_sha,
                "decision_id": recon.decision_id,
                "comment": comment,
            },
            commit=False,
        ))
        db.commit()
        activity_service.publish_all(staged)
        db.refresh(recon)
        return recon

    def undo_reconciliation(
        self,
        db: Session,
        reconciliation_id: str,
        reviewer_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        One-Click Reversibility Safeguard:
        Roll back a reconciled task to its prior status and record a HUMAN_OVERRIDE in the audit trail.
        """
        recon = db.query(Reconciliation).filter(Reconciliation.id == reconciliation_id).first()
        if not recon:
            raise ValueError(f"Reconciliation record '{reconciliation_id}' not found.")

        task = db.query(Task).filter(Task.id == recon.task_id).first()
        if not task:
            raise ValueError(f"Task '{recon.task_id}' not found.")

        current_status = task.status
        revert_status = task_status.normalize(recon.previous_status)
        now = datetime.now(timezone.utc)

        # Restore task status
        task.status = revert_status
        task.updated_at = now

        # Update reconciliation record as HUMAN_OVERRIDE
        recon.previous_status = current_status
        recon.new_status = revert_status
        recon.is_auto_applied = False
        recon.is_approved = True
        recon.confidence_score = 1.0
        recon.stage1_score = 1.0
        recon.review_comment = "Undo Safeguard Rollback"
        recon.reasoning = f"Human Override: Reverted transition from '{current_status}' back to '{revert_status}'."
        recon.reviewed_at = now
        if reviewer_id:
            recon.reviewed_by = reviewer_id
        recon.evidence_json = json.dumps({
            "action": "HUMAN_OVERRIDE",
            "reverted_from": current_status,
            "timestamp": now.isoformat()
        })

        actor = reviewer_id or "PM"
        if recon.decision_id:
            undone = decision_service.get(db, recon.decision_id)
            if undone:
                decision_service.mark(db, undone, "UNDO", actor=actor, note="Undo safeguard rollback")
        staged = [
            activity_service.record(
                db, "task_updated", "TASK", task.id, project_id=task.project_id, actor=actor,
                data=task_event_data(
                    task,
                    previous_status=current_status,
                    reasoning="Human override undo transition",
                    source="UNDO",
                ),
                commit=False,
            ),
            activity_service.record(
                db, "reconciliation_undone", "RECONCILIATION", recon.id, project_id=task.project_id, actor=actor,
                data={
                    "reconciliation_id": recon.id,
                    "task_id": task.id,
                    "status": revert_status,
                    "reverted_from": current_status,
                },
                commit=False,
            ),
        ]
        db.commit()
        activity_service.publish_all(staged)

        return {
            "status": "UNDONE",
            "task_id": task.id,
            "reverted_to": revert_status,
            "reconciliation_id": recon.id
        }

    def undo_latest_task_transition(
        self,
        db: Session,
        task_id: str,
        reviewer_id: Optional[str] = None
    ) -> Dict[str, Any]:
        """Undo the most recent transition on a task."""
        latest_recon = (
            db.query(Reconciliation)
            .filter(Reconciliation.task_id == task_id, Reconciliation.is_approved == True)  # noqa: E712
            .order_by(Reconciliation.created_at.desc())
            .first()
        )
        if not latest_recon:
            raise ValueError(f"No reconciliation history found for task '{task_id}'.")
        return self.undo_reconciliation(db, latest_recon.id, reviewer_id=reviewer_id)
