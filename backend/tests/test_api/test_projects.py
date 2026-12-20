import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi import HTTPException

from app.database import Base
from app.models import Repository, Project, Task
from app.schemas.project import ProjectCreate, ProjectUpdate, ProjectSettingsUpdate, ProjectScaffoldRequest
from app.api.projects import (
    list_projects,
    create_project,
    get_project,
    update_project,
    delete_project,
    get_project_settings,
    update_project_settings,
    scaffold_project
)
from app.api.tasks import list_tasks, create_task
from app.schemas.task import TaskCreate


@pytest.fixture
def memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSession = sessionmaker(bind=engine)
    session = TestingSession()
    yield session
    session.close()


def test_create_and_list_projects(memory_db):
    # 1. Create repo
    repo = Repository(id="repo-test-1", name="chronos-engine", local_path="/tmp/repos/chronos", default_branch="main")
    memory_db.add(repo)
    memory_db.commit()

    # 2. Create project
    create_in = ProjectCreate(
        name="Chronos Ledger",
        description="High-throughput financial ledger",
        archetype="FINTECH",
        repo_id="repo-test-1",
        default_branch="main",
        settings={"auto_transition_threshold": 0.92, "auto_transition_enabled": True}
    )
    p = create_project(create_in, memory_db)
    assert p.name == "Chronos Ledger"
    assert p.archetype == "FINTECH"
    assert p.repo_id == "repo-test-1"
    assert p.repo_name == "chronos-engine"
    assert p.settings["auto_transition_threshold"] == 0.92

    # 3. List projects
    projects = list_projects(memory_db)
    assert len(projects) == 1
    assert projects[0].name == "Chronos Ledger"


def test_project_settings_override(memory_db):
    create_in = ProjectCreate(
        name="SaaS Platform",
        archetype="SAAS",
        default_branch="main"
    )
    p = create_project(create_in, memory_db)

    # Read initial merged settings
    settings_data = get_project_settings(p.id, memory_db)
    assert "global_defaults" in settings_data
    assert "effective" in settings_data
    assert settings_data["effective"]["archetype"] == "SAAS"

    # Update settings
    update_in = ProjectSettingsUpdate(
        auto_transition_threshold=0.95,
        author_affinity_boost=0.15,
        auto_transition_enabled=False
    )
    updated = update_project_settings(p.id, update_in, memory_db)
    assert updated["effective"]["auto_transition_threshold"] == 0.95
    assert updated["effective"]["author_affinity_boost"] == 0.15
    assert updated["effective"]["auto_transition_enabled"] is False


def test_project_task_scoping(memory_db):
    repo = Repository(id="repo-multi", name="multi-repo", local_path="/tmp/repos/multi", default_branch="main")
    memory_db.add(repo)
    memory_db.commit()

    p1 = create_project(ProjectCreate(name="Project Alpha", repo_id=repo.id), memory_db)
    p2 = create_project(ProjectCreate(name="Project Beta", repo_id=repo.id), memory_db)

    # Create task for Alpha
    t1 = create_task(TaskCreate(repo_id=repo.id, project_id=p1.id, title="Alpha Task 1", status="TO_DO"), memory_db)
    # Create task for Beta
    t2 = create_task(TaskCreate(repo_id=repo.id, project_id=p2.id, title="Beta Task 1", status="TO_DO"), memory_db)

    # Query tasks scoped by project_id
    alpha_tasks = list_tasks(project_id=p1.id, db=memory_db)
    assert len(alpha_tasks) == 1
    assert alpha_tasks[0].title == "Alpha Task 1"

    beta_tasks = list_tasks(project_id=p2.id, db=memory_db)
    assert len(beta_tasks) == 1
    assert beta_tasks[0].title == "Beta Task 1"


def test_project_deletion(memory_db):
    p1 = create_project(ProjectCreate(name="Project One"), memory_db)
    assert len(list_projects(memory_db)) == 1

    # Deleting project succeeds cleanly
    del_res = delete_project(p1.id, memory_db)
    assert del_res is None

    # Verify project list is now empty
    remaining = list_projects(memory_db)
    assert len(remaining) == 0


def test_archetype_intent_scaffold(memory_db):
    scaffold_in = ProjectScaffoldRequest(
        archetype="FINTECH",
        intent="Build an autonomous double-entry transaction ledger with idempotency keys",
        project_name="Fintech Core"
    )
    result = scaffold_project(scaffold_in, memory_db)
    assert result.project_name == "Fintech Core"
    assert len(result.tasks) >= 3
    assert len(result.detected_modules) >= 1
    # Check that Fintech specific task was scaffolded
    titles = [t.title for t in result.tasks]
    assert any("entry" in t.lower() or "idempotency" in t.lower() or "ledger" in t.lower() for t in titles)
    # Check acceptance criteria exist
    assert all(len(t.acceptance_criteria) >= 2 for t in result.tasks)

