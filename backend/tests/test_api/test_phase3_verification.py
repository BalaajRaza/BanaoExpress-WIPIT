import pytest
from pathlib import Path
from fastapi import HTTPException
from app.models import Project, Task, User, ProjectMember, GitIdentity, ProjectRepository, ActivityLog
from app.schemas.onboarding import (
    OnboardingLaunchRequest,
    OnboardingDraftCreate,
    OnboardingDraftUpdate,
    OnboardingRosterMember,
    OnboardingTaskItem
)
from app.schemas.repository import RepositoryValidateRequest
from app.services.onboarding_service import onboarding_service
from app.api.system import get_system_readiness
from app.api.repositories import validate_repository_path
from app.api.projects import (
    onboard_project,
    create_onboarding_draft,
    get_onboarding_draft,
    update_onboarding_draft,
    list_onboarding_drafts,
    delete_onboarding_draft
)


def test_system_readiness_endpoint(db_session):
    """Verify that /system/readiness returns git and db schema status."""
    res = get_system_readiness(db=db_session)
    assert res.ready is True
    assert res.git_installed is True
    assert res.database_revision is not None


def test_repository_validation_and_tech_stack():
    """Verify that validate_repository_path detects Git branches, authors, and stack."""
    cwd = str(Path.cwd().resolve())
    req = RepositoryValidateRequest(path_or_url=cwd)
    res = validate_repository_path(req)

    assert res.valid is True
    assert res.state == "OK"
    assert len(res.branches) > 0
    assert any("Python" in s or "JavaScript" in s for s in res.detected_stack)


def test_onboarding_drafts_lifecycle(db_session):
    """Verify draft creation, updates, and deletion."""
    create_in = OnboardingDraftCreate(
        current_step=1,
        data={"basics": {"name": "Draft Project Alpha"}}
    )
    draft_res = create_onboarding_draft(create_in, db=db_session)
    draft_id = draft_res.id
    assert draft_res.current_step == 1
    assert draft_res.data["basics"]["name"] == "Draft Project Alpha"

    # Update draft
    update_in = OnboardingDraftUpdate(
        current_step=3,
        data={"roster": [{"name": "Dev", "email": "dev@co.com"}]}
    )
    updated = update_onboarding_draft(draft_id, update_in, db=db_session)
    assert updated.current_step == 3
    assert "roster" in updated.data

    # List drafts
    drafts_list = list_onboarding_drafts(db=db_session)
    assert any(d.id == draft_id for d in drafts_list)

    # Delete draft
    delete_onboarding_draft(draft_id, db=db_session)
    with pytest.raises(HTTPException) as exc:
        get_onboarding_draft(draft_id, db=db_session)
    assert exc.value.status_code == 404


def test_transactional_onboarding_atomic_success(db_session):
    """
    Verify complete atomic launch of a new project with repo, team members,
    git aliases, automation preset, and initial tasks.
    """
    cwd = str(Path.cwd().resolve())
    req = OnboardingLaunchRequest(
        basics={
            "name": "Mission Control Next",
            "description": "Autonomous development workspace",
            "archetype": "SAAS"
        },
        codebase={
            "path_or_url": cwd,
            "tracked_branches": ["main"],
            "install_hook": False
        },
        roster=[
            OnboardingRosterMember(
                name="Elena Rostova",
                email="elena.r@wipit.internal",
                role="PM",
                git_alias="elena-r",
                allocation_pct=100
            ),
            OnboardingRosterMember(
                name="Marcus Vance",
                email="marcus.v@wipit.internal",
                role="BACKEND",
                git_alias="mvance",
                allocation_pct=80
            )
        ],
        backlog=[
            OnboardingTaskItem(
                title="Configure Real-Time SSE Stream",
                description="Live push notifications for Kanban board",
                priority="HIGH",
                target_role="BACKEND",
                assigned_to_email="marcus.v@wipit.internal",
                acceptance_criteria=["SSE reconnection with Last-Event-ID"]
            ),
            OnboardingTaskItem(
                title="Prepare Release Notes & Sprints",
                description="Draft product documentation",
                priority="MEDIUM",
                target_role="PM",
                assigned_to_email="elena.r@wipit.internal",
                acceptance_criteria=["Sprint breakdown finalized"]
            )
        ],
        automation={
            "preset": "BALANCED",
            "auto_transition_enabled": True
        }
    )

    resp = onboard_project(req, db=db_session)
    assert resp.project_id is not None
    assert resp.name == "Mission Control Next"

    # Verify project in DB
    proj = db_session.query(Project).filter(Project.id == resp.project_id).first()
    assert proj is not None
    assert proj.archetype == "SAAS"

    # Verify members
    members = db_session.query(ProjectMember).filter(ProjectMember.project_id == proj.id).all()
    assert len(members) == 2

    # Verify Git identities created
    mvance_user = db_session.query(User).filter(User.email == "marcus.v@wipit.internal").first()
    assert mvance_user is not None
    identities = [i.identity_value for i in mvance_user.git_identities]
    assert "marcus.v@wipit.internal" in identities
    assert "mvance" in identities

    # Verify tasks
    tasks = db_session.query(Task).filter(Task.project_id == proj.id).all()
    assert len(tasks) == 2
    task1 = next(t for t in tasks if t.title == "Configure Real-Time SSE Stream")
    assert task1.assigned_to == mvance_user.id
    assert task1.status == "TO_DO"


def test_transactional_onboarding_validation_failure(db_session):
    """Verify that duplicate emails in roster trigger HTTP 422 with structured step/field error."""
    req = OnboardingLaunchRequest(
        basics={"name": "Faulty Project"},
        roster=[
            OnboardingRosterMember(name="Dev One", email="same@company.com", role="FRONTEND"),
            OnboardingRosterMember(name="Dev Two", email="same@company.com", role="BACKEND")
        ]
    )

    with pytest.raises(HTTPException) as exc_info:
        onboard_project(req, db=db_session)

    assert exc_info.value.status_code == 422
    err_detail = exc_info.value.detail
    assert err_detail["step"] == 3
    assert "Duplicate email" in err_detail["message"]

    # Verify zero projects were created
    created = db_session.query(Project).filter(Project.name == "Faulty Project").first()
    assert created is None
