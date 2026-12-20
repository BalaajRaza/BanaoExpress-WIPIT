"""
Seen on wipit.dev with the demo project (54 planned tasks with dependencies): opening the app took long and requests
failed with "QueuePool limit of size 5 overflow 5 reached". The Progress pulse ran several queries per task
dependency; against the hosted database (a remote round trip per query) one load took 21 s and held a pooled
connection all that time, so a few people signing in at once ran the pool dry.

The pulse must cost the same number of queries however many dependencies a project has.
"""
import json
from datetime import date, datetime, timedelta

from sqlalchemy import event

from app.core.security import create_access_token
from app.models import Project, ProjectMember, Task, User


def _project_with_dependency_chain(db, n_tasks: int):
    owner = User(name="PO", email=f"po{n_tasks}@x.dev", role="PM")
    dev = User(name="Dev", email=f"dev{n_tasks}@x.dev", role="BACKEND")
    db.add_all([owner, dev])
    db.flush()
    project = Project(name=f"P{n_tasks}", owner_id=owner.id)
    db.add(project)
    db.flush()
    db.add_all([ProjectMember(project_id=project.id, user_id=owner.id, project_role="PM"),
                ProjectMember(project_id=project.id, user_id=dev.id, project_role="BACKEND")])
    previous = None
    long_ago = datetime.now() - timedelta(days=10)
    for i in range(n_tasks):
        task = Task(project_id=project.id, title=f"Task {i}", status="TO_DO", priority="HIGH", assigned_to=dev.id,
                    blocked_by=json.dumps([previous.id] if previous else []), expected_paths=json.dumps(["src/"]),
                    created_at=long_ago, planned_start=date.today(), planned_end=date.today())
        db.add(task)
        db.flush()
        previous = task
    db.commit()
    return project, owner


def _pulse_queries(client, db_session, n_tasks: int) -> int:
    project, owner = _project_with_dependency_chain(db_session, n_tasks)
    headers = {"Authorization": f"Bearer {create_access_token({'sub': owner.id, 'email': owner.email})}"}
    url = f"/api/v1/projects/{project.id}/pulse"
    assert client.get(url, headers=headers).status_code == 200  # first load records the risk flags
    seen = []
    engine = db_session.get_bind()

    def count(*_args, **_kwargs):
        seen.append(1)

    event.listen(engine, "before_cursor_execute", count)
    try:
        res = client.get(url, headers=headers)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert res.status_code == 200
    assert len(res.json()["summary_sentences"]) > 0
    return len(seen)


def test_pulse_query_count_does_not_grow_with_task_dependencies(client, db_session):
    small = _pulse_queries(client, db_session, 10)
    large = _pulse_queries(client, db_session, 40)
    assert large <= small + 2, f"pulse ran {small} queries for 10 dependent tasks but {large} for 40"
