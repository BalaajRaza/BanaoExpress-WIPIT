import json
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.roles import normalize_role
from app.config import get_settings
from app.models import (
    Project, 
    Repository, 
    Task, 
    User, 
    ProjectRepository, 
    ProjectMember, 
    GitIdentity,
    Skill,
    UserSkill,
    MemberModuleOwnership
)
from app.schemas.team import (
    ProjectWorkloadResponse,
    MemberWorkloadItem,
    ModuleOwnershipItem
)
from app.schemas.project import (
    ProjectCreate,
    ProjectUpdate,
    ProjectResponse,
    ProjectSettingsUpdate,
    ProjectScaffoldRequest,
    ProjectRepoLinkRequest,
    ProjectRepoUpdateRequest,
    ProjectRepoResponse,
    ProjectMemberAddRequest,
    ProjectMemberUpdateRequest,
    ProjectMemberResponse
)
from app.schemas.prd import PRDParseResponse, PRDTaskProposal
from app.core.archetypes import scaffold_project_intent
from app.core.prd_parser import smart_assign_tasks_to_users
from app.services.settings_resolver import ProjectSettingsResolver
from app.schemas.settings import CalibrationSuggestion, AUTOMATION_PRESETS
from app.services.activity_service import activity_service
from app.models.project_draft import ProjectDraft
from app.schemas.onboarding import (
    OnboardingLaunchRequest,
    OnboardingLaunchResponse,
    OnboardingDraftCreate,
    OnboardingDraftUpdate,
    OnboardingDraftResponse
)
from app.services.onboarding_service import onboarding_service

router = APIRouter(prefix="/projects", tags=["Projects"])


def format_project_response(proj: Project, db: Session) -> ProjectResponse:
    repo_name = None
    repo_path = None
    if proj.repo_id:
        repo = db.query(Repository).filter(Repository.id == proj.repo_id).first()
        if repo:
            repo_name = repo.name
            repo_path = repo.local_path

    tasks_count = db.query(Task).filter(Task.project_id == proj.id).count()
    tasks_done_count = db.query(Task).filter(Task.project_id == proj.id, Task.status == "DONE").count()
    tasks_in_progress_count = db.query(Task).filter(Task.project_id == proj.id, Task.status == "IN_REVIEW").count()

    settings_dict = {}
    if proj.settings_json:
        try:
            settings_dict = json.loads(proj.settings_json)
        except Exception:
            settings_dict = {}

    from app.core.access import current_user_id, project_access
    me = current_user_id()
    access = project_access(db, me, proj.id) if me else None
    owner = db.query(User).filter(User.id == proj.owner_id).first() if proj.owner_id else None
    my_open = db.query(Task).filter(Task.project_id == proj.id, Task.assigned_to == me,
                                    Task.status != "DONE").count() if me else 0
    if access == "MEMBER":  # members see the shape of the project, not other people's work counts
        settings_dict = {}

    return ProjectResponse(
        id=proj.id,
        name=proj.name,
        owner_id=proj.owner_id,
        owner_name=owner.name if owner else None,
        access=access,
        my_open_tasks=my_open,
        description=proj.description,
        archetype=proj.archetype,
        repo_id=proj.repo_id,
        default_branch=proj.default_branch,
        settings=settings_dict,
        repo_name=repo_name,
        repo_path=repo_path,
        tasks_count=tasks_count,
        tasks_done_count=tasks_done_count,
        tasks_in_progress_count=tasks_in_progress_count,
        created_at=proj.created_at,
        updated_at=proj.updated_at
    )


@router.get("", response_model=List[ProjectResponse])
def list_projects(db: Session = Depends(get_db)):
    """Projects the signed-in user owns, manages or belongs to (each with their access level)."""
    from app.core.access import visible_filter
    projects = visible_filter(db.query(Project), Project.id, db, manage_only=False).order_by(Project.created_at.asc()).all()
    return [format_project_response(p, db) for p in projects]


@router.post("/scaffold", response_model=PRDParseResponse)
def scaffold_project(scaffold_in: ProjectScaffoldRequest, db: Session = Depends(get_db)):
    """
    Synthesize an initial architectural backlog from domain archetype and natural language intent.
    Pre-assigns tasks to active team members using role affinity.
    """
    result = scaffold_project_intent(
        archetype=scaffold_in.archetype,
        intent=scaffold_in.intent,
        project_name=scaffold_in.project_name
    )

    # Fetch active users and assign tasks based on target_role
    active_users = db.query(User).filter(User.is_active == True).all()
    user_dicts = [{"id": u.id, "name": u.name, "role": u.role} for u in active_users]
    assigned_tasks = smart_assign_tasks_to_users(result["tasks"], user_dicts)

    task_proposals = [PRDTaskProposal(**t) for t in assigned_tasks]

    return PRDParseResponse(
        project_name=result["project_name"],
        project_summary=result["project_summary"],
        detected_modules=result["detected_modules"],
        tasks=task_proposals
    )


@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
def create_project(project_in: ProjectCreate, db: Session = Depends(get_db)):
    """Create a new project workspace."""
    # Verify repo exists if repo_id provided
    repo_branch = project_in.default_branch
    if project_in.repo_id:
        repo = db.query(Repository).filter(Repository.id == project_in.repo_id).first()
        if not repo:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Repository with id '{project_in.repo_id}' not found.")
        if not repo_branch or repo_branch == "main":
            repo_branch = repo.default_branch

    initial_settings = dict(project_in.settings or {})
    initial_settings.setdefault("trust_level", "SHADOW")  # improve02 §4.3
    settings_json_str = json.dumps(initial_settings)

    project = Project(
        name=project_in.name,
        description=project_in.description,
        archetype=project_in.archetype,
        repo_id=project_in.repo_id,
        default_branch=repo_branch,
        settings_json=settings_json_str
    )
    db.add(project)
    db.flush()
    from app.core.access import current_user_id
    if current_user_id():
        from app.services.collab_service import collab_service
        collab_service.setup_new_project(db, project, current_user_id())
    db.commit()
    db.refresh(project)

    # Link ProjectRepository if repo_id provided
    if project_in.repo_id:
        existing_link = db.query(ProjectRepository).filter(
            ProjectRepository.project_id == project.id,
            ProjectRepository.repo_id == project_in.repo_id
        ).first()
        if not existing_link:
            proj_repo = ProjectRepository(
                project_id=project.id,
                repo_id=project_in.repo_id,
                is_primary=True,
                tracked_branches=[repo_branch] if repo_branch else []
            )
            db.add(proj_repo)
            db.commit()

    activity_service.record(db, "project_created", "PROJECT", project.id, project_id=project.id, actor="PM", data={"id": project.id, "name": project.name, "archetype": project.archetype})
    return format_project_response(project, db)


@router.post("/onboard", response_model=OnboardingLaunchResponse, status_code=status.HTTP_201_CREATED)
def onboard_project(req: OnboardingLaunchRequest, db: Session = Depends(get_db)):
    """
    Atomic transactional project and team onboarding endpoint (D6, D7).
    Executes repository linkage, team roster allocation, Git identities, and backlog ingestion.
    """
    return onboarding_service.launch_onboarding(db, req)


@router.get("/drafts", response_model=List[OnboardingDraftResponse])
def list_onboarding_drafts(db: Session = Depends(get_db)):
    """List the signed-in user's resumable onboarding drafts."""
    from app.core.access import current_user_id
    me = current_user_id()
    drafts = [d for d in onboarding_service.list_drafts(db) if not me or d.created_by in (None, me)]
    return [
        OnboardingDraftResponse(
            id=d.id,
            current_step=d.current_step,
            data=d.draft_data,
            created_at=d.created_at,
            updated_at=d.updated_at
        )
        for d in drafts
    ]


@router.post("/drafts", response_model=OnboardingDraftResponse, status_code=status.HTTP_201_CREATED)
def create_onboarding_draft(draft_in: OnboardingDraftCreate, db: Session = Depends(get_db)):
    """Create a new resumable onboarding draft."""
    from app.core.access import current_user_id
    from app.services.onboarding_service import draft_data_without_secrets
    draft = ProjectDraft(
        current_step=draft_in.current_step,
        data=json.dumps(draft_data_without_secrets(draft_in.data or {})),
        created_by=current_user_id(),
    )
    db.add(draft)
    db.commit()
    db.refresh(draft)
    return OnboardingDraftResponse(
        id=draft.id,
        current_step=draft.current_step,
        data=draft.draft_data,
        created_at=draft.created_at,
        updated_at=draft.updated_at
    )


@router.get("/drafts/{draft_id}", response_model=OnboardingDraftResponse)
def get_onboarding_draft(draft_id: str, db: Session = Depends(get_db)):
    """Retrieve an onboarding draft by ID."""
    draft = db.query(ProjectDraft).filter(ProjectDraft.id == draft_id).first()
    if not draft:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found")
    return OnboardingDraftResponse(
        id=draft.id,
        current_step=draft.current_step,
        data=draft.draft_data,
        created_at=draft.created_at,
        updated_at=draft.updated_at
    )


@router.put("/drafts/{draft_id}", response_model=OnboardingDraftResponse)
def update_onboarding_draft(draft_id: str, update_in: OnboardingDraftUpdate, db: Session = Depends(get_db)):
    """Update progress and collected data of an onboarding draft."""
    draft = onboarding_service.update_draft(db, draft_id, update_in)
    return OnboardingDraftResponse(
        id=draft.id,
        current_step=draft.current_step,
        data=draft.draft_data,
        created_at=draft.created_at,
        updated_at=draft.updated_at
    )


@router.delete("/drafts/{draft_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_onboarding_draft(draft_id: str, db: Session = Depends(get_db)):
    """Discard an in-progress onboarding draft."""
    deleted = onboarding_service.delete_draft(db, draft_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Draft not found")
    return None


@router.get("/{project_id}", response_model=ProjectResponse)
def get_project(project_id: str, db: Session = Depends(get_db)):
    """Get project details by ID."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")
    return format_project_response(project, db)


@router.put("/{project_id}", response_model=ProjectResponse)
def update_project(project_id: str, project_in: ProjectUpdate, db: Session = Depends(get_db)):
    """Update project details."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    update_data = project_in.model_dump(exclude_unset=True)

    if "repo_id" in update_data and update_data["repo_id"]:
        repo = db.query(Repository).filter(Repository.id == update_data["repo_id"]).first()
        if not repo:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Repository with id '{update_data['repo_id']}' not found.")
        project.repo_id = update_data["repo_id"]
    elif "repo_id" in update_data and update_data["repo_id"] is None:
        project.repo_id = None

    if "name" in update_data:
        project.name = update_data["name"]
    if "description" in update_data:
        project.description = update_data["description"]
    if "archetype" in update_data:
        project.archetype = update_data["archetype"]
    if "default_branch" in update_data:
        project.default_branch = update_data["default_branch"]
    if "settings" in update_data and update_data["settings"] is not None:
        project.settings_json = json.dumps(update_data["settings"])

    db.commit()
    db.refresh(project)

    activity_service.record(db, "project_updated", "PROJECT", project.id, project_id=project.id, actor="PM", data={"id": project.id, "name": project.name})
    return format_project_response(project, db)


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str, db: Session = Depends(get_db)):
    """Delete a project and its scoped tasks."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    from app.services.project_deletion import delete_project as delete_project_data
    delete_project_data(db, project)
    activity_service.record(db, "project_deleted", "PROJECT", project_id, project_id=None, actor="PM", data={"id": project_id})
    return None


@router.get("/{project_id}/settings")
def get_project_settings(project_id: str, db: Session = Depends(get_db)):
    """Return merged settings: global wipit.toml + project-scoped overrides."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    global_cfg = get_settings()

    project_overrides: Dict[str, Any] = {}
    if project.settings_json:
        try:
            project_overrides = json.loads(project.settings_json)
        except Exception:
            project_overrides = {}

    effective_obj = ProjectSettingsResolver.resolve(project)
    effective_settings = {
        "auto_transition_threshold": effective_obj.auto_transition_threshold,
        "review_flag_threshold": effective_obj.review_flag_threshold,
        "author_affinity_boost": effective_obj.author_affinity_boost,
        "auto_transition_enabled": effective_obj.auto_transition_enabled,
        "automation_preset": effective_obj.automation_preset,
        "top_k_candidates": effective_obj.top_k_candidates,
        "review_owner_user_id": effective_obj.review_owner_user_id,
        "tracked_branches": effective_obj.tracked_branches if effective_obj.tracked_branches else [project.default_branch],
        "observer_mode": project_overrides.get("observer_mode", global_cfg.git_observer.mode),
        "archetype": effective_obj.archetype or project.archetype,
        "chat_model": global_cfg.ollama.chat_model,
        "embed_model": global_cfg.ollama.embed_model,
        "trust_level": effective_obj.trust_level,
        "cloud_documents_allowed": effective_obj.cloud_documents_allowed,
        "cloud_commits_allowed": effective_obj.cloud_commits_allowed,
        "sources": effective_obj.sources
    }

    return {
        "project_id": project.id,
        "project_name": project.name,
        "global_defaults": {
            "auto_transition_threshold": global_cfg.reconciliation.auto_transition_threshold,
            "review_flag_threshold": global_cfg.reconciliation.review_flag_threshold,
            "author_affinity_boost": global_cfg.reconciliation.author_affinity_boost,
            "git_observer_mode": global_cfg.git_observer.mode,
            "chat_model": global_cfg.ollama.chat_model,
            "embed_model": global_cfg.ollama.embed_model
        },
        "project_overrides": project_overrides,
        "effective": effective_settings
    }


@router.put("/{project_id}/settings")
def update_project_settings(
    project_id: str,
    settings_in: ProjectSettingsUpdate,
    db: Session = Depends(get_db)
):
    """Update project-scoped configuration overrides."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    existing_overrides: Dict[str, Any] = {}
    if project.settings_json:
        try:
            existing_overrides = json.loads(project.settings_json)
        except Exception:
            existing_overrides = {}

    update_dict = settings_in.model_dump(exclude_unset=True)
    custom_overrides = update_dict.pop("custom_overrides", {}) or {}

    # Switching preset resets the values that preset controls, unless this same request sets
    # them explicitly; otherwise old explicit overrides would silently mask the new preset.
    new_preset = update_dict.get("automation_preset") or custom_overrides.pop("automation_preset", None)
    if new_preset and str(new_preset).upper() != str(existing_overrides.get("automation_preset", "")).upper():
        update_dict["automation_preset"] = str(new_preset).upper()
        for preset_key in AUTOMATION_PRESETS.get(str(new_preset).upper(), {}):
            if preset_key not in update_dict and preset_key not in custom_overrides:
                existing_overrides.pop(preset_key, None)

    for k, v in update_dict.items():
        if v is not None:
            existing_overrides[k] = v

    for k, v in custom_overrides.items():
        if v is not None:
            existing_overrides[k] = v

    project.settings_json = json.dumps(existing_overrides)
    db.commit()
    db.refresh(project)

    activity_service.record(db, "project_settings_updated", "PROJECT", project.id, project_id=project.id, actor="PM", data={"id": project.id, "settings": existing_overrides})
    return get_project_settings(project_id, db)


# ==============================================================================
# Project Repositories Endpoints (Multi-Repo Support)
# ==============================================================================

@router.get("/{project_id}/repositories", response_model=List[ProjectRepoResponse])
def list_project_repositories(project_id: str, db: Session = Depends(get_db)):
    """List all code repositories linked to this project workspace."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    links = db.query(ProjectRepository).filter(ProjectRepository.project_id == project_id).all()
    results = []
    for link in links:
        repo = link.repository
        if repo:
            results.append(ProjectRepoResponse(
                repo_id=repo.id,
                repo_name=repo.name,
                repo_path=repo.local_path,
                default_branch=repo.default_branch,
                is_primary=link.is_primary,
                tracked_branches=link.tracked_branches or [],
                hook_installed=link.hook_installed,
                hook_verified_at=link.hook_verified_at,
                created_at=link.created_at
            ))
    return results


@router.post("/{project_id}/repositories", response_model=ProjectRepoResponse, status_code=status.HTTP_201_CREATED)
def link_project_repository(project_id: str, link_in: ProjectRepoLinkRequest, db: Session = Depends(get_db)):
    """Link a repository to this project workspace."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    repo = db.query(Repository).filter(Repository.id == link_in.repo_id).first()
    if not repo:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository not found")

    existing = db.query(ProjectRepository).filter(
        ProjectRepository.project_id == project_id,
        ProjectRepository.repo_id == link_in.repo_id
    ).first()

    if link_in.is_primary:
        db.query(ProjectRepository).filter(
            ProjectRepository.project_id == project_id
        ).update({"is_primary": False})
        project.repo_id = repo.id

    if existing:
        existing.is_primary = link_in.is_primary
        if link_in.tracked_branches:
            existing.tracked_branches = link_in.tracked_branches
        db.commit()
        db.refresh(existing)
        target = existing
    else:
        has_other_repos = db.query(ProjectRepository).filter(ProjectRepository.project_id == project_id).count() > 0
        is_primary = link_in.is_primary or (not has_other_repos)
        if is_primary:
            project.repo_id = repo.id

        target = ProjectRepository(
            project_id=project_id,
            repo_id=repo.id,
            is_primary=is_primary,
            tracked_branches=link_in.tracked_branches or [repo.default_branch]
        )
        db.add(target)
        db.commit()
        db.refresh(target)

    activity_service.record(db, "project_repo_linked", "PROJECT", project_id, project_id=project_id, actor="PM", data={"project_id": project_id, "repo_id": repo.id})
    return ProjectRepoResponse(
        repo_id=repo.id,
        repo_name=repo.name,
        repo_path=repo.local_path,
        default_branch=repo.default_branch,
        is_primary=target.is_primary,
        tracked_branches=target.tracked_branches or [],
        hook_installed=target.hook_installed,
        hook_verified_at=target.hook_verified_at,
        created_at=target.created_at
    )


@router.patch("/{project_id}/repositories/{repo_id}", response_model=ProjectRepoResponse)
def update_project_repository(project_id: str, repo_id: str, update_in: ProjectRepoUpdateRequest, db: Session = Depends(get_db)):
    """Update primary status or tracked branches for a linked repository."""
    link = db.query(ProjectRepository).filter(
        ProjectRepository.project_id == project_id,
        ProjectRepository.repo_id == repo_id
    ).first()
    if not link:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository link not found")

    if update_in.is_primary is not None:
        if update_in.is_primary:
            db.query(ProjectRepository).filter(
                ProjectRepository.project_id == project_id
            ).update({"is_primary": False})
            link.is_primary = True
            project = db.query(Project).filter(Project.id == project_id).first()
            if project:
                project.repo_id = repo_id
        else:
            link.is_primary = False

    if update_in.tracked_branches is not None:
        link.tracked_branches = update_in.tracked_branches

    db.commit()
    db.refresh(link)
    repo = link.repository
    return ProjectRepoResponse(
        repo_id=repo.id,
        repo_name=repo.name,
        repo_path=repo.local_path,
        default_branch=repo.default_branch,
        is_primary=link.is_primary,
        tracked_branches=link.tracked_branches or [],
        hook_installed=link.hook_installed,
        hook_verified_at=link.hook_verified_at,
        created_at=link.created_at
    )


@router.delete("/{project_id}/repositories/{repo_id}", status_code=status.HTTP_204_NO_CONTENT)
def unlink_project_repository(project_id: str, repo_id: str, db: Session = Depends(get_db)):
    """Unlink a repository from this project."""
    link = db.query(ProjectRepository).filter(
        ProjectRepository.project_id == project_id,
        ProjectRepository.repo_id == repo_id
    ).first()
    if not link:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repository link not found")

    was_primary = link.is_primary
    db.delete(link)
    db.commit()

    if was_primary:
        next_link = db.query(ProjectRepository).filter(ProjectRepository.project_id == project_id).first()
        project = db.query(Project).filter(Project.id == project_id).first()
        if next_link and project:
            next_link.is_primary = True
            project.repo_id = next_link.repo_id
            db.commit()
        elif project:
            project.repo_id = None
            db.commit()

    return None


# ==============================================================================
# Project Members Endpoints (Progressive Team Allocation)
# ==============================================================================

@router.get("/{project_id}/members", response_model=List[ProjectMemberResponse])
def list_project_members(project_id: str, db: Session = Depends(get_db)):
    """List all team members allocated to this project."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    members = db.query(ProjectMember).filter(ProjectMember.project_id == project_id).all()
    results = []
    for m in members:
        user = m.user
        if user:
            idents = [{"type": i.identity_type, "value": i.identity_value, "is_primary": i.is_primary} for i in user.identities]
            results.append(ProjectMemberResponse(
                user_id=user.id,
                name=user.name,
                email=user.email,
                global_role=user.role,
                project_role=m.project_role,
                allocation_pct=m.allocation_pct,
                capacity_pts_per_week=m.capacity_pts_per_week,
                joined_at=m.joined_at,
                identities=idents
            ))
    return results


@router.post("/{project_id}/members", response_model=ProjectMemberResponse, status_code=status.HTTP_201_CREATED)
def add_project_member(project_id: str, member_in: ProjectMemberAddRequest, db: Session = Depends(get_db)):
    """Allocate a team member to this project workspace."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    target_user = None
    if member_in.user_id:
        target_user = db.query(User).filter(User.id == member_in.user_id).first()
        if not target_user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    elif member_in.email:
        clean_email = member_in.email.strip().lower()
        target_user = db.query(User).filter(User.email.ilike(clean_email)).first()
        if not target_user:
            name = member_in.name or clean_email.split("@")[0]
            target_user = User(
                name=name,
                email=clean_email,
                role=normalize_role(member_in.project_role)
            )
            db.add(target_user)
            db.commit()
            db.refresh(target_user)
            ident = GitIdentity(
                user_id=target_user.id,
                identity_type="EMAIL",
                identity_value=clean_email,
                is_primary=True
            )
            db.add(ident)
            db.commit()
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Must provide user_id or email")

    existing = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == target_user.id
    ).first()

    if existing:
        existing.project_role = member_in.project_role
        existing.allocation_pct = member_in.allocation_pct
        if member_in.capacity_pts_per_week is not None:
            existing.capacity_pts_per_week = member_in.capacity_pts_per_week
        db.commit()
        db.refresh(existing)
        target_member = existing
    else:
        target_member = ProjectMember(
            project_id=project_id,
            user_id=target_user.id,
            project_role=member_in.project_role,
            allocation_pct=member_in.allocation_pct,
            capacity_pts_per_week=member_in.capacity_pts_per_week
        )
        db.add(target_member)
        db.commit()
        db.refresh(target_member)

    idents = [{"type": i.identity_type, "value": i.identity_value, "is_primary": i.is_primary} for i in target_user.identities]
    return ProjectMemberResponse(
        user_id=target_user.id,
        name=target_user.name,
        email=target_user.email,
        global_role=target_user.role,
        project_role=target_member.project_role,
        allocation_pct=target_member.allocation_pct,
        capacity_pts_per_week=target_member.capacity_pts_per_week,
        joined_at=target_member.joined_at,
        identities=idents
    )


@router.patch("/{project_id}/members/{user_id}", response_model=ProjectMemberResponse)
def update_project_member(project_id: str, user_id: str, update_in: ProjectMemberUpdateRequest, db: Session = Depends(get_db)):
    """Update allocation, role, or capacity for a project member."""
    member = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == user_id
    ).first()
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project member not found")

    if update_in.project_role is not None:
        member.project_role = update_in.project_role
    if update_in.allocation_pct is not None:
        member.allocation_pct = update_in.allocation_pct
    if update_in.capacity_pts_per_week is not None:
        member.capacity_pts_per_week = update_in.capacity_pts_per_week

    db.commit()
    db.refresh(member)
    user = member.user
    idents = [{"type": i.identity_type, "value": i.identity_value, "is_primary": i.is_primary} for i in user.identities]
    return ProjectMemberResponse(
        user_id=user.id,
        name=user.name,
        email=user.email,
        global_role=user.role,
        project_role=member.project_role,
        allocation_pct=member.allocation_pct,
        capacity_pts_per_week=member.capacity_pts_per_week,
        joined_at=member.joined_at,
        identities=idents
    )


@router.delete("/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_project_member(project_id: str, user_id: str, db: Session = Depends(get_db)):
    """Remove a team member from this project."""
    member = db.query(ProjectMember).filter(
        ProjectMember.project_id == project_id,
        ProjectMember.user_id == user_id
    ).first()
    if not member:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project member not found")

    db.delete(member)
    db.commit()
    return None


@router.get("/{project_id}/pulse")
def get_project_pulse_endpoint(project_id: str, db: Session = Depends(get_db)):
    """Generate Project Pulse agile status metrics, risk signals, and AI standup summary."""
    from app.core.intelligence import generate_project_pulse
    return generate_project_pulse(db, project_id=project_id)


@router.get("/{project_id}/risks")
def get_project_risks_endpoint(project_id: str, db: Session = Depends(get_db)):
    """Return Risk Radar flagged tasks and dependency hazard signals for a project."""
    from app.core.intelligence import analyze_task_risks
    return analyze_task_risks(db, project_id=project_id)


# ==============================================================================
# Workload Radar & Module Ownership Endpoints (Phase 4)
# ==============================================================================

@router.get("/{project_id}/workload", response_model=ProjectWorkloadResponse)
def get_project_workload(project_id: str, db: Session = Depends(get_db)):
    """
    Calculate real-time developer capacity, active sprint load, and overload risk.
    """
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    members = db.query(ProjectMember).filter(ProjectMember.project_id == project_id).all()
    PRIORITY_POINTS = {"CRITICAL": 5, "HIGH": 3, "MEDIUM": 2, "LOW": 1}

    # Fetch all open tasks for this project
    open_tasks = db.query(Task).filter(
        Task.project_id == project_id,
        Task.status != "DONE"
    ).all()

    total_open_tasks = len(open_tasks)
    total_open_points = sum(PRIORITY_POINTS.get(t.priority.upper(), 2) for t in open_tasks if t.priority)

    # Group tasks by assigned user
    user_tasks_map = {}
    for t in open_tasks:
        if t.assigned_to:
            user_tasks_map.setdefault(t.assigned_to, []).append(t)

    member_items = []
    overloaded_count = 0

    for m in members:
        u = m.user
        if not u:
            continue

        assigned = user_tasks_map.get(u.id, [])
        open_pts = sum(PRIORITY_POINTS.get(t.priority.upper(), 2) for t in assigned if t.priority)
        cap = m.capacity_pts_per_week
        alloc = m.allocation_pct or 100

        eff_cap = int(round(cap * (alloc / 100.0))) if cap is not None else None
        load_pct = int(round((open_pts / eff_cap) * 100)) if eff_cap and eff_cap > 0 else None
        is_overloaded = bool(load_pct and load_pct > 100)
        if is_overloaded:
            overloaded_count += 1

        # Fetch skills
        skills_rows = (
            db.query(Skill)
            .join(UserSkill, Skill.id == UserSkill.skill_id)
            .filter(UserSkill.user_id == u.id)
            .all()
        )
        skill_names = [s.name for s in skills_rows]

        member_items.append(MemberWorkloadItem(
            user_id=u.id,
            name=u.name,
            email=u.email,
            role=u.role,
            project_role=m.project_role,
            seniority=u.seniority,
            allocation_pct=alloc,
            capacity_pts_per_week=cap,
            open_tasks_count=len(assigned),
            open_points=open_pts,
            effective_capacity=eff_cap,
            load_pct=load_pct,
            is_overloaded=is_overloaded,
            inferred_skills=skill_names
        ))

    return ProjectWorkloadResponse(
        project_id=project_id,
        total_open_tasks=total_open_tasks,
        total_open_points=total_open_points,
        members=member_items,
        overloaded_members_count=overloaded_count,
        suggested_rebalances_available=overloaded_count > 0
    )


@router.get("/{project_id}/ownership", response_model=List[ModuleOwnershipItem])
def get_project_module_ownership(project_id: str, db: Session = Depends(get_db)):
    """Fetch module code ownership distribution across project members."""
    records = db.query(MemberModuleOwnership).filter(
        MemberModuleOwnership.project_id == project_id
    ).all()

    results = []
    for r in records:
        user_name = r.user.name if r.user else None
        results.append(ModuleOwnershipItem(
            project_id=r.project_id,
            user_id=r.user_id,
            user_name=user_name,
            path_prefix=r.path_prefix,
            share=r.share,
            commits_count=r.commits_count,
            lines_changed=r.lines_changed
        ))
    return results


@router.post("/{project_id}/infer-expertise", status_code=status.HTTP_202_ACCEPTED)
def trigger_infer_expertise(project_id: str, db: Session = Depends(get_db)):
    """Enqueue an asynchronous INFER_EXPERTISE job to scan git logs and infer member skills and module ownership."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    from app.services.job_worker import job_worker
    job = job_worker.enqueue(
        db=db,
        job_type="INFER_EXPERTISE",
        payload={"project_id": project_id},
        project_id=project_id
    )
    return {"job_id": job.id, "status": "QUEUED", "message": "Expertise inference job enqueued."}


@router.get("/{project_id}/calibration", response_model=CalibrationSuggestion)
def get_project_calibration(project_id: str, db: Session = Depends(get_db)):
    """Analyze historical HITL reviews and recommend optimal autonomous/review threshold calibration."""
    project = db.query(Project).filter(Project.id == project_id).first()
    if not project:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Project not found")

    return ProjectSettingsResolver.suggest_calibration(db, project)

