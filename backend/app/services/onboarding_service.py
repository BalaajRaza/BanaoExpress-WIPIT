import os
import shutil
import uuid
import json
import logging
from pathlib import Path
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.config import cloud_ai_on_by_default
from app.core.roles import normalize_role
from app.models.project import Project
from app.models.repository import Repository
from app.models.project_repository import ProjectRepository
from app.models.user import User
from app.models.project_member import ProjectMember
from app.models.git_identity import GitIdentity
from app.models.task import Task
from app.models.project_draft import ProjectDraft
from app.models.collab import Invitation
from app.schemas.onboarding import (
    OnboardingLaunchRequest,
    OnboardingLaunchResponse,
    OnboardingDraftCreate,
    OnboardingDraftUpdate,
    OnboardingDraftResponse
)
from app.schemas.settings import ProjectSettings, AUTOMATION_PRESETS
from app.services.activity_service import activity_service
from app.services.hook_service import install_git_hook
from app.services.job_worker import job_worker
from app.core.git_ops import get_repo_root, get_current_branch, _run_git, GitOpsError, NotAGitRepositoryError


def draft_data_without_secrets(data: Dict[str, Any]) -> Dict[str, Any]:
    """Drafts are saved as plain JSON: a repository token (its own field, or inside the URL) never goes in one."""
    from app.core.repo_secrets import split_credentials
    data = dict(data or {})
    codebase = data.get("codebase")
    if isinstance(codebase, dict):
        codebase = {k: v for k, v in codebase.items() if k != "access_token"}
        if isinstance(codebase.get("path_or_url"), str):
            codebase["path_or_url"] = split_credentials(codebase["path_or_url"])[0]
        data["codebase"] = codebase
    return data

logger = logging.getLogger("wipit.onboarding_service")


class OnboardingService:
    @staticmethod
    def get_or_create_draft(db: Session, draft_id: Optional[str] = None) -> ProjectDraft:
        if draft_id:
            draft = db.query(ProjectDraft).filter(ProjectDraft.id == draft_id).first()
            if draft:
                return draft
        draft = ProjectDraft(current_step=1, data="{}")
        db.add(draft)
        db.commit()
        db.refresh(draft)
        return draft

    @staticmethod
    def update_draft(db: Session, draft_id: str, update_in: OnboardingDraftUpdate) -> ProjectDraft:
        draft = db.query(ProjectDraft).filter(ProjectDraft.id == draft_id).first()
        if not draft:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found")
        if update_in.current_step is not None:
            draft.current_step = update_in.current_step
        if update_in.data is not None:
            current_data = draft.draft_data
            current_data.update(draft_data_without_secrets(update_in.data))
            draft.data = json.dumps(current_data)
        db.commit()
        db.refresh(draft)
        return draft

    @staticmethod
    def delete_draft(db: Session, draft_id: str) -> bool:
        draft = db.query(ProjectDraft).filter(ProjectDraft.id == draft_id).first()
        if draft:
            from app.models import Feature, PlanPhase, ProjectPlan
            for plan in db.query(ProjectPlan).filter(ProjectPlan.draft_id == draft_id,
                                                     ProjectPlan.project_id.is_(None)).all():
                db.query(Feature).filter(Feature.plan_id == plan.id).delete(synchronize_session=False)
                db.query(PlanPhase).filter(PlanPhase.plan_id == plan.id).delete(synchronize_session=False)
                db.delete(plan)
            db.delete(draft)
            db.commit()
            return True
        return False

    @staticmethod
    def list_drafts(db: Session) -> List[ProjectDraft]:
        return db.query(ProjectDraft).order_by(ProjectDraft.updated_at.desc()).all()

    def launch_onboarding(self, db: Session, req: OnboardingLaunchRequest) -> OnboardingLaunchResponse:
        """
        Transactional onboarding workflow executing atomic project creation (D6, D7):
        1. Upfront payload validation (422 with structured errors).
        2. Filesystem preparation outside DB transaction (isolated temp clones, explicit git init).
        3. Single atomic DB transaction spanning project, repo link, members, identities & backlog.
        4. Post-commit hook verification & background embedding job dispatch.
        5. Compensation rollback if filesystem or database operations fail.
        """
        # =========================================================================
        # 1. UPFRONT VALIDATION
        # =========================================================================
        basics = req.basics or {}
        project_name = basics.get("name", "").strip()
        if not project_name:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail={"step": 1, "field": "name", "message": "Project name is required."}
            )

        # Validate unique emails in roster
        seen_emails = set()
        for idx, member in enumerate(req.roster):
            m_email = member.email.strip().lower()
            if m_email in seen_emails:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail={"step": 3, "field": f"roster[{idx}].email", "message": f"Duplicate email '{m_email}' in team roster."}
                )
            seen_emails.add(m_email)

        # Signed in: the roster becomes invitations. People with an account get one in WIPit; anyone else is
        # emailed and joins once they sign up with that address.
        from app.core.access import current_user_id
        owner_id = current_user_id()
        email_invites: List[str] = []   # invitation ids to email once the project is committed

        # =========================================================================
        # 2. FILESYSTEM PREPARATION (Outside DB transaction)
        # =========================================================================
        codebase = req.codebase or {}
        path_or_url = codebase.get("path_or_url", "").strip()
        is_remote = codebase.get("is_remote", False)
        init_if_missing = codebase.get("init_if_missing", False)
        # A hosted server finds commits by fetching (git_observer); a hook in its own clone would never fire.
        from app.config import is_hosted
        install_hook = codebase.get("install_hook", True) and not is_hosted()
        tracked_branches = codebase.get("tracked_branches", ["main"])
        # The wizard sends history_baseline = NONE | LAST_<N>; older clients send import_history_count.
        import_history_count = int(codebase.get("import_history_count") or 0)
        baseline = str(codebase.get("history_baseline") or "").upper()
        if not import_history_count and baseline.startswith("LAST_"):
            try:
                import_history_count = int(baseline.split("_", 1)[1])
            except ValueError:
                import_history_count = 0
        import_history_count = max(0, min(import_history_count, 50))

        resolved_repo_path: Optional[str] = None
        remote_token: Optional[str] = None
        remote_info: Dict[str, Any] = {}
        created_temp_dir: Optional[str] = None
        created_init_repo: bool = False
        warnings: List[str] = []
        job_ids: List[str] = []

        if path_or_url:
            if is_remote or path_or_url.startswith("http://") or path_or_url.startswith("https://") or "github.com" in path_or_url:
                # Clone into this URL's own folder. The token (a private repository) is kept out of the URL: it
                # is stored encrypted on the repository and handed to git through its environment.
                from app.core import repo_secrets
                from app.services import remote_repos
                path_or_url, url_token = repo_secrets.split_credentials(path_or_url)
                remote_token = str(codebase.get("access_token") or "").strip() or url_token
                is_remote = True
                try:
                    remote_info = remote_repos.probe(path_or_url, token=remote_token)
                    clone_dir = remote_repos.clone_dir_for(path_or_url)
                    existed = (clone_dir / ".git").exists()
                    resolved_repo_path = remote_repos.clone_or_reuse(path_or_url, token=remote_token)
                    if not existed:
                        # Made by this request: removed again if the DB transaction below fails.
                        created_temp_dir = resolved_repo_path
                except GitOpsError as e:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail={"step": 2, "field": "path_or_url", "message": str(e)}
                    )
            else:
                # Local repository path (laptop installs only: a hosted server would be opening its own disk)
                from app.services.remote_repos import refuse_local_paths_when_hosted
                refuse_local_paths_when_hosted(step=2)
                local_p = Path(path_or_url).expanduser().resolve()
                if not local_p.exists():
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail={"step": 2, "field": "path_or_url", "message": f"Folder not found: {path_or_url}"}
                    )
                if not local_p.is_dir():
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail={"step": 2, "field": "path_or_url", "message": f"Not a folder: {path_or_url}"}
                    )
                # Resolve the enclosing repository root, so a subfolder of a repo is accepted
                # (and never gets a nested `git init`).
                try:
                    resolved_repo_path = get_repo_root(str(local_p))
                except NotAGitRepositoryError:
                    if not init_if_missing:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail={"step": 2, "field": "path_or_url", "message": "Directory is not a Git repository. Check 'Initialize a Git repository here' to initialize."}
                        )
                    try:
                        _run_git(["init"], repo_path=str(local_p))
                        created_init_repo = True
                        resolved_repo_path = get_repo_root(str(local_p))
                    except Exception as e:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail={"step": 2, "field": "path_or_url", "message": f"Could not initialize git repo: {e}"}
                        )
                except GitOpsError as e:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail={"step": 2, "field": "path_or_url", "message": f"Could not read Git repository: {e}"}
                    )

        # =========================================================================
        # 3. SINGLE ATOMIC DATABASE TRANSACTION
        # =========================================================================
        try:
            # 3.1 Repository entity
            repo_entity: Optional[Repository] = None
            if resolved_repo_path:
                repo_name = Path(resolved_repo_path).name
                repo_entity = db.query(Repository).filter(Repository.local_path == resolved_repo_path).first()
                is_remote_repo = bool(is_remote or path_or_url.startswith(("http://", "https://", "git@", "ssh://")))
                if not repo_entity:
                    # A clone's checked-out branch isn't the one to watch (and an empty clone has none): the
                    # remote's default branch is.
                    default_br = (str(remote_info.get("default_branch") or "main") if is_remote_repo
                                  else get_current_branch(resolved_repo_path))
                    from app.core import repo_secrets
                    repo_entity = Repository(
                        name=remote_info.get("name") or repo_name,
                        local_path=resolved_repo_path,
                        default_branch=default_br,
                        remote_url=path_or_url if is_remote_repo else None,
                        access_token_enc=repo_secrets.encrypt(remote_token) if is_remote_repo else None,
                    )
                    db.add(repo_entity)
                    db.flush()
                elif remote_token:
                    from app.core import repo_secrets
                    repo_entity.access_token_enc = repo_secrets.encrypt(remote_token)

            # 3.2 Automation settings construction
            auto_cfg = dict(req.automation or {})
            # The wizard nests advanced thresholds under "overrides"; accept both shapes.
            nested = auto_cfg.pop("overrides", None) or {}
            for key, value in nested.items():
                auto_cfg.setdefault(key, value)
            preset_name = auto_cfg.get("preset", "BALANCED").upper()
            preset_defaults = AUTOMATION_PRESETS.get(preset_name, AUTOMATION_PRESETS["BALANCED"])
            # Persist the chosen preset plus ONLY the values the PM actually changed from it.
            # Storing every preset value as an explicit override would freeze them, so a later
            # preset switch in Settings would have no effect.
            if preset_name not in AUTOMATION_PRESETS:
                preset_name = "BALANCED"
            trust_level = str(auto_cfg.get("trust_level") or "SHADOW").upper()
            if trust_level not in ("SHADOW", "ASSISTED", "AUTONOMOUS"):
                trust_level = "SHADOW"
            settings_payload: Dict[str, Any] = {
                "automation_preset": preset_name,
                "tracked_branches": tracked_branches,
                "trust_level": trust_level,  # improve02 §4.3: new projects start in SHADOW
                # The wizard sends the PM's choice; when it doesn't, the server default applies
                # (on for a cloud-only server, off on a laptop).
                "cloud_documents_allowed": bool(auto_cfg.get("cloud_documents_allowed", cloud_ai_on_by_default())),
                "cloud_commits_allowed": bool(auto_cfg.get("cloud_commits_allowed", cloud_ai_on_by_default())),
            }
            for key, preset_value in preset_defaults.items():
                if key in auto_cfg and auto_cfg[key] is not None and auto_cfg[key] != preset_value:
                    settings_payload[key] = auto_cfg[key]
            project_settings = ProjectSettings(**settings_payload)

            # 3.3 Project entity
            archetype = basics.get("archetype", "CUSTOM").upper()
            project = Project(
                name=project_name,
                description=basics.get("description"),
                archetype=archetype,
                repo_id=repo_entity.id if repo_entity else None,
                default_branch=tracked_branches[0] if tracked_branches else "main",
                settings_json=project_settings.model_dump_json(exclude_unset=True)
            )
            db.add(project)
            db.flush()

            # 3.4 ProjectRepository link
            if repo_entity:
                proj_repo = ProjectRepository(
                    project_id=project.id,
                    repo_id=repo_entity.id,
                    is_primary=True,
                    tracked_branches=tracked_branches
                )
                db.add(proj_repo)

            # 3.5 Team Members & Git Identities
            # Signed in: the creator owns the project and is in its PM/PO team; everyone else is invited to the
            # team for their role and joins when they accept. Without a signed-in user (scripts, tests) the
            # roster is added directly, as before.
            from app.services.collab_service import collab_service
            teams = None
            if owner_id:
                teams = collab_service.setup_new_project(db, project, owner_id)
                teams = collab_service.ensure_default_teams(
                    db, project, [normalize_role(m.role) for m in req.roster])
            user_map: Dict[str, User] = {}
            for member in req.roster:
                clean_email = member.email.strip().lower()
                clean_name = member.name.strip()
                user = db.query(User).filter(User.email == clean_email).first()
                if owner_id and not collab_service.registered(user):
                    role = normalize_role(member.role)
                    team = teams.get(role) or teams.get("FULLSTACK") or teams["PM"]
                    out = collab_service.invite_email(db, project.id, team.id, clean_email, owner_id,
                                                      commit=False, send=False)
                    if out["invitation"].invitee_id is None:
                        email_invites.append(out["invitation"].id)
                    continue
                if not user:
                    user = User(
                        name=clean_name,
                        email=clean_email,
                        role=normalize_role(member.role)
                    )
                    db.add(user)
                    db.flush()

                    # Primary email identity
                    db.add(GitIdentity(
                        user_id=user.id,
                        identity_type="EMAIL",
                        identity_value=clean_email,
                        is_primary=True
                    ))

                # Extra commit emails grouped as this same person (D11)
                for extra in member.extra_emails or []:
                    clean_extra = extra.strip().lower()
                    if not clean_extra or clean_extra == clean_email:
                        continue
                    claimed = db.query(GitIdentity).filter(
                        GitIdentity.identity_type == "EMAIL",
                        GitIdentity.identity_value == clean_extra
                    ).first()
                    if not claimed:
                        db.add(GitIdentity(
                            user_id=user.id,
                            identity_type="EMAIL",
                            identity_value=clean_extra,
                            is_primary=False
                        ))
                        db.flush()

                # Secondary Git alias identity if provided
                if member.git_alias:
                    clean_alias = member.git_alias.strip().lower()
                    existing_alias = db.query(GitIdentity).filter(
                        GitIdentity.identity_type == "USERNAME",
                        GitIdentity.identity_value == clean_alias
                    ).first()
                    if not existing_alias:
                        db.add(GitIdentity(
                            user_id=user.id,
                            identity_type="USERNAME",
                            identity_value=clean_alias,
                            is_primary=False
                        ))

                # Project membership (or an invitation to it)
                if owner_id:
                    role = normalize_role(member.role)
                    team = teams.get(role) or teams.get("FULLSTACK") or teams["PM"]
                    if user.id != owner_id:
                        collab_service.invite(db, project.id, team.id, user.id, owner_id, commit=False)
                    elif role != "PM":
                        collab_service.add_to_team(db, team, user.id, added_by=owner_id)
                else:
                    db.add(ProjectMember(
                        project_id=project.id,
                        user_id=user.id,
                        project_role=normalize_role(member.role),
                        allocation_pct=member.allocation_pct
                    ))
                user_map[clean_email] = user

            db.flush()

            # 3.6 Backlog Ingestion (Tasks created with embedding=NULL)
            created_task_ids: List[str] = []
            for t_item in req.backlog:
                assigned_user_id = None
                if t_item.assigned_to_email:
                    u = user_map.get(t_item.assigned_to_email.strip().lower())
                    if u:
                        assigned_user_id = u.id

                task = Task(
                    project_id=project.id,
                    repo_id=repo_entity.id if repo_entity else None,
                    title=t_item.title,
                    description=t_item.description,
                    status="TO_DO",
                    priority=t_item.priority or "MEDIUM",
                    assigned_to=assigned_user_id,
                    acceptance_criteria=json.dumps(t_item.acceptance_criteria),
                    embedding=None
                )
                db.add(task)
                db.flush()
                created_task_ids.append(task.id)

            # 3.6b Documents, requirements, proposals and AI decisions created during onboarding
            #      move to the new project; reviewed proposals become board tasks (improve02 §6.2.4).
            if req.draft_id:
                from app.services.document_service import DocumentService
                from app.services.understanding_service import Scope, UnderstandingService, understanding_service
                from app.models import TaskProposal as _TaskProposal
                has_proposals = db.query(_TaskProposal).filter(
                    _TaskProposal.draft_id == req.draft_id, _TaskProposal.status == "PROPOSED").count() > 0
                from app.models import ProjectPlan as _ProjectPlan
                from app.services.planning_service import PlanningService, planning_service
                has_plan = db.query(_ProjectPlan).filter(_ProjectPlan.draft_id == req.draft_id).count() > 0
                DocumentService.reparent_draft(db, req.draft_id, project.id)
                UnderstandingService.reparent_draft(db, req.draft_id, project.id)
                PlanningService.reparent_draft(db, req.draft_id, project.id)
                if has_plan and has_proposals:
                    try:
                        created_task_ids += planning_service.materialize(
                            db, Scope(draft_id=req.draft_id), project,
                            resolve_assignee=lambda ref: user_map[ref.lower()].id if ref and ref.lower() in user_map else None,
                        )
                    except ValueError as gate_error:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail={"step": 4, "field": "plan", "message": str(gate_error)},
                        )
                elif has_proposals:
                    try:
                        created_task_ids += understanding_service.materialize(
                            db, Scope(draft_id=req.draft_id), project,
                            resolve_assignee=lambda ref: user_map[ref.lower()].id if ref and ref.lower() in user_map else None,
                        )
                    except ValueError as gate_error:
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail={"step": 4, "field": "backlog", "message": str(gate_error)},
                        )

            # 3.7 ActivityLog (staged inside the transaction; published only after commit)
            created_event = activity_service.record(
                db=db,
                event_type="project_created",
                entity_type="PROJECT",
                entity_id=project.id,
                project_id=project.id,
                actor="PM",
                data={
                    "id": project.id,
                    "name": project.name,
                    "archetype": project.archetype,
                    "tasks_count": len(created_task_ids),
                    "members_count": len(req.roster)
                },
                commit=False,
            )

            db.commit()
            activity_service.publish(created_event)
            for inv_id in email_invites:
                inv = db.get(Invitation, inv_id)
                if inv is not None:
                    collab_service.send_invitation_email(db, inv)

        except Exception as e:
            db.rollback()
            # Compensation: undo filesystem side effects created by THIS request only.
            if created_temp_dir and Path(created_temp_dir).exists():
                shutil.rmtree(created_temp_dir, ignore_errors=True)
            if created_init_repo and resolved_repo_path:
                # We ran `git init` in the user's folder: remove only the .git we created.
                shutil.rmtree(Path(resolved_repo_path) / ".git", ignore_errors=True)
            if isinstance(e, HTTPException):
                raise  # a specific, user-facing validation error (e.g. coverage gate)
            logger.error(f"Onboarding transaction failed: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to create project: {e}"
            )

        # =========================================================================
        # 4. POST-COMMIT ACTIONS & HOOK VERIFICATION
        # =========================================================================
        if repo_entity and resolved_repo_path and install_hook:
            # The hook is only *installed* here. `hook_verified_at` is set by /hooks/commit when the
            # first commit actually arrives through the hook, i.e. when delivery is proven end to end.
            try:
                install_git_hook(resolved_repo_path)
                pr = db.query(ProjectRepository).filter(
                    ProjectRepository.project_id == project.id,
                    ProjectRepository.repo_id == repo_entity.id
                ).first()
                if pr:
                    pr.hook_installed = True
                    db.commit()
            except Exception as e:
                db.rollback()
                warnings.append(f"Repository hook could not be installed automatically: {e}")

        # Enqueue background task embedding
        if created_task_ids:
            try:
                emb_job = job_worker.enqueue(
                    db=db,
                    job_type="EMBED_TASKS",
                    payload={"task_ids": created_task_ids},
                    project_id=project.id
                )
                job_ids.append(emb_job.id)
            except Exception as e:
                warnings.append(f"Could not enqueue background task embeddings: {e}")

        # Enqueue import of the last N commits if requested (N is capped at 50).
        if repo_entity and import_history_count > 0:
            try:
                history_job = job_worker.enqueue(
                    db=db,
                    job_type="IMPORT_HISTORY",
                    payload={"repo_id": repo_entity.id, "count": min(int(import_history_count), 50)},
                    project_id=project.id,
                    dedupe_key=f"import_history:{repo_entity.id}"
                )
                job_ids.append(history_job.id)
            except Exception as e:
                warnings.append(f"Could not enqueue commit history import: {e}")

        # Delete draft upon successful launch
        if req.draft_id:
            try:
                self.delete_draft(db, req.draft_id)
            except Exception:
                pass

        return OnboardingLaunchResponse(
            project_id=project.id,
            name=project.name,
            warnings=warnings,
            job_ids=job_ids,
            message="Project onboarded and initialized successfully."
        )


onboarding_service = OnboardingService()
