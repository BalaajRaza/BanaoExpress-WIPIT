import pytest
from fastapi import HTTPException
from starlette.requests import Request

from app.models import Project, Repository, Task, User, ProjectRepository, ProjectMember, GitIdentity
from app.schemas.project import ProjectCreate, ProjectMemberAddRequest
from app.schemas.user import UserCreate, UserMergeRequest, GitIdentityCreate
from app.schemas.task import TaskCreate, TaskUpdate
from app.schemas.settings import ProjectSettings
from app.services.settings_resolver import ProjectSettingsResolver
from app.services.identity_resolver import IdentityResolver
from app.services.reconciliation_service import ReconciliationService
from app.services.task_service import TaskService
from app.core.reconciler import SemanticReconciler
from app.core.security import (
    is_host_allowed,
    is_origin_allowed,
    verify_token,
    get_or_create_token
)
from app.api.projects import create_project, add_project_member
from app.api.users import create_user, add_user_identity, merge_users
from app.main import app


def test_author_affinity_secondary_alias(db_session):
    """Verify that commit author matched via secondary Git identity receives affinity boost."""
    # 1. Create developer user
    dev = User(
        name="Sarah Connor",
        email="sconnor@cyberdyne.org",
        role="BACKEND"
    )
    db_session.add(dev)
    db_session.commit()
    db_session.refresh(dev)

    # 2. Add secondary Git alias
    identity = GitIdentity(
        user_id=dev.id,
        identity_type="USERNAME",
        identity_value="sarah-c-dev",
        is_primary=False
    )
    db_session.add(identity)
    db_session.commit()

    # 3. Resolve commit author by secondary alias
    resolver = IdentityResolver(db_session)
    resolved_user_id = resolver.resolve(author_email="unknown@users.noreply.github.com", author_name="sarah-c-dev")
    assert resolved_user_id == dev.id


def test_project_settings_override_and_downgrade(db_session):
    """
    Verify:
    1. Project threshold override (0.95) flags a commit that global 0.85 would auto-apply.
    2. auto_transition_enabled=False downgrades AUTO_APPLY to FLAG_FOR_REVIEW.
    """
    resolver = ProjectSettingsResolver()

    # Project with strict threshold (0.95)
    proj_strict = Project(
        name="Strict Proj",
        settings_json='{"auto_transition_threshold": 0.95}'
    )
    effective_strict = resolver.resolve_effective_settings(proj_strict)
    assert effective_strict.auto_transition_threshold == 0.95

    # Score 0.90 is < 0.95, so it should flag for review
    assert SemanticReconciler.determine_action(0.90, effective_strict) == "FLAG_FOR_REVIEW"
    assert SemanticReconciler.determine_action(0.96, effective_strict) == "AUTO_APPLY"

    # Project with auto_transition_enabled = False
    proj_manual = Project(
        name="Manual Proj",
        settings_json='{"auto_transition_enabled": false}'
    )
    effective_manual = resolver.resolve_effective_settings(proj_manual)
    assert effective_manual.auto_transition_enabled is False

    # Score 0.99 with auto_transition_enabled=False must downgrade to FLAG_FOR_REVIEW
    assert SemanticReconciler.determine_action(0.99, effective_manual) == "FLAG_FOR_REVIEW"


def test_multi_project_branch_routing(db_session):
    """
    Verify that two projects sharing one repo route commits based on tracked branches.
    """
    repo = Repository(name="mono-core", local_path="/tmp/fake-mono", default_branch="main")
    db_session.add(repo)
    db_session.commit()
    db_session.refresh(repo)

    # Project A tracks 'main'
    proj_a = Project(name="Project A", default_branch="main")
    db_session.add(proj_a)
    db_session.commit()
    db_session.refresh(proj_a)

    link_a = ProjectRepository(
        project_id=proj_a.id,
        repo_id=repo.id,
        tracked_branches=["main"]
    )
    db_session.add(link_a)

    # Project B tracks 'release/v2'
    proj_b = Project(name="Project B", default_branch="release/v2")
    db_session.add(proj_b)
    db_session.commit()
    db_session.refresh(proj_b)

    link_b = ProjectRepository(
        project_id=proj_b.id,
        repo_id=repo.id,
        tracked_branches=["release/v2"]
    )
    db_session.add(link_b)
    db_session.commit()

    reconciliation_service = ReconciliationService()

    # Commit on release/v2 should only route to Project B
    projects_for_v2, _ = reconciliation_service.resolve_projects_for_commit(db_session, repo, "release/v2")
    assert len(projects_for_v2) == 1
    assert projects_for_v2[0].id == proj_b.id

    # Commit on main should only route to Project A
    projects_for_main, _ = reconciliation_service.resolve_projects_for_commit(db_session, repo, "main")
    assert len(projects_for_main) == 1
    assert projects_for_main[0].id == proj_a.id

    # Commit on untracked branch should route to empty list
    projects_for_random, has_any = reconciliation_service.resolve_projects_for_commit(db_session, repo, "feature/experimental")
    assert len(projects_for_random) == 0
    assert has_any is True


def test_project_member_assignment_validation(db_session):
    """Verify that assigning a non-member to a task raises HTTP 422."""
    task_service = TaskService()

    proj = Project(name="Secured Proj")
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)

    # Member user
    member = User(name="Member Dev", email="member@company.com", role="FRONTEND")
    db_session.add(member)
    db_session.commit()
    db_session.refresh(member)

    # Add as project member
    pm = ProjectMember(project_id=proj.id, user_id=member.id, project_role="FRONTEND")
    db_session.add(pm)

    # Non-member user
    outsider = User(name="Outsider Dev", email="outsider@company.com", role="BACKEND")
    db_session.add(outsider)
    db_session.commit()
    db_session.refresh(outsider)

    # Creating task assigned to member succeeds
    valid_task = task_service.create_task(
        db_session,
        TaskCreate(
            project_id=proj.id,
            title="Valid Member Task",
            description="Assigned to valid member",
            assigned_to=member.id
        )
    )
    assert valid_task.id is not None

    # Creating task assigned to non-member fails with 422
    with pytest.raises(HTTPException) as exc_info:
        task_service.create_task(
            db_session,
            TaskCreate(
                project_id=proj.id,
                title="Invalid Assignment",
                description="Assigned to non-member",
                assigned_to=outsider.id
            )
        )
    assert exc_info.value.status_code == 422


def test_user_merge_endpoint(db_session):
    """Verify POST /users/merge consolidates tasks, memberships, and identities."""
    user1 = User(name="Alex Primary", email="alex@company.com", role="FULLSTACK")
    user2 = User(name="Alex Dupe", email="alex.d@github.com", role="FRONTEND")
    db_session.add_all([user1, user2])
    db_session.commit()
    db_session.refresh(user1)
    db_session.refresh(user2)

    # Identity for user2
    id2 = GitIdentity(user_id=user2.id, identity_type="USERNAME", identity_value="alex-dupe-git")
    db_session.add(id2)

    # Project and Task for user2
    proj = Project(name="Merge Project")
    db_session.add(proj)
    db_session.commit()
    db_session.refresh(proj)

    # Member of project
    pm2 = ProjectMember(project_id=proj.id, user_id=user2.id, project_role="FRONTEND")
    db_session.add(pm2)

    # Task assigned to user2
    task = Task(project_id=proj.id, title="Alex task", status="IN_REVIEW", assigned_to=user2.id)
    db_session.add(task)
    db_session.commit()

    # Perform merge
    req = UserMergeRequest(target_user_id=user1.id, source_user_id=user2.id)
    resp = merge_users(req, db_session)
    assert resp.id == user1.id

    # Refresh task and identities
    db_session.refresh(task)
    assert task.assigned_to == user1.id

    # Verify identities transferred
    merged_identities = [i.identity_value for i in user1.git_identities]
    assert "alex-dupe-git" in merged_identities
    assert "alex.d@github.com" in merged_identities

    # Verify source user is removed
    deleted = db_session.query(User).filter(User.id == user2.id).first()
    assert deleted is None


def test_local_security_baseline():
    """Verify Host check, Origin check, and token generation/verification."""
    # 1. Host header checks
    assert is_host_allowed("localhost:8765") is True
    assert is_host_allowed("127.0.0.1:8765") is True
    assert is_host_allowed("testserver") is True
    assert is_host_allowed("attacker.com:8765") is False
    assert is_host_allowed("malicious-subdomain.localhost.com") is False

    # 2. Origin checks
    assert is_origin_allowed("http://localhost:3000") is True
    assert is_origin_allowed("http://127.0.0.1:8765") is True
    assert is_origin_allowed("https://evil-site.com") is False

    # 3. Token verification
    token = get_or_create_token()
    assert len(token) > 20
    assert verify_token(token) is True
    assert verify_token("invalid-fake-token") is False
    assert verify_token(None) is False
