import pytest
from app.models import Repository


@pytest.fixture
def sample_repo(db_session):
    repo = Repository(name="Test Repo", local_path="/tmp/dummy_repo")
    db_session.add(repo)
    db_session.commit()
    db_session.refresh(repo)
    return repo


import pytest
from fastapi import HTTPException
from app.models import Repository
from app.schemas.task import TaskCreate, TaskStatusUpdate
from app.api.tasks import create_task, get_task, update_task_status, list_tasks, delete_task


@pytest.fixture
def sample_repo(db_session):
    repo = Repository(name="Test Repo", local_path="/tmp/dummy_repo")
    db_session.add(repo)
    db_session.commit()
    db_session.refresh(repo)
    return repo


def test_task_crud_lifecycle(db_session, sample_repo):
    # 1. Create task
    task_in = TaskCreate(
        repo_id=sample_repo.id,
        title="Implement JWT Authentication",
        description="Create backend validation",
        acceptance_criteria=["Return 401 on expired token", "Verify HS256 signature"],
        status="TO_DO",
        priority="HIGH"
    )
    task_data = create_task(task_in, db=db_session)
    assert task_data.title == "Implement JWT Authentication"
    assert task_data.status == "TO_DO"
    task_id = task_data.id

    # 2. Get task detail
    task_detail = get_task(task_id, db=db_session)
    assert task_detail["id"] == task_id
    assert "audit_trail" in task_detail

    # 3. Patch status (PM override)
    status_update = TaskStatusUpdate(status="IN_REVIEW", reason="Started work")
    updated = update_task_status(task_id, status_update, db=db_session)
    assert updated.status == "IN_REVIEW"

    # 4. List tasks with filter
    tasks = list_tasks(repo_id=sample_repo.id, status="IN_REVIEW", db=db_session)
    assert len(tasks) == 1
    assert tasks[0].id == task_id

    # 5. Delete task
    delete_task(task_id, db=db_session)

    with pytest.raises(HTTPException) as exc_info:
        get_task(task_id, db=db_session)
    assert exc_info.value.status_code == 404

