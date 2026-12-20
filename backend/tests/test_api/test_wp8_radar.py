"""WP8 (improve02 §9.1-9.2): dependency radar with citations, upserted RISK_FLAG decisions, cited pulse."""
import json
from datetime import datetime, timedelta

from app.core.intelligence import generate_project_pulse
from app.models import AIDecision, Project, Reconciliation, Task, Commit, Repository
from app.services import radar_service
from app.services.decision_resolution import resolve_decision


def _project(db, stall_days=6):
    project = Project(name="Radar App", settings_json="{}")
    db.add(project)
    db.flush()
    old = datetime.utcnow() - timedelta(days=stall_days)
    blocker = Task(project_id=project.id, title="Email service", status="IN_REVIEW", created_at=old,
                   expected_paths=json.dumps(["backend/email/"]))
    db.add(blocker)
    db.flush()
    blocked = Task(project_id=project.id, title="Password reset", status="TO_DO", assigned_to=None,
                   blocked_by=json.dumps([blocker.id]))
    db.add(blocked)
    db.commit()
    return project, blocker, blocked


def _assign(db, task):
    from app.models import User
    u = User(name="Ali", email=f"ali-{task.id[:6]}@acme.com", role="BACKEND")
    db.add(u)
    db.flush()
    task.assigned_to = u.id
    db.commit()


def test_stalled_blocker_is_flagged_with_citations_and_upserted(db_session):
    project, blocker, blocked = _project(db_session)
    _assign(db_session, blocked)
    first = radar_service.refresh(db_session, project.id)
    assert [f["signal"] for f in first] == ["STALLED_BLOCKER"]
    assert "no commits for 6 days" in first[0]["summary"]
    assert {s["id"] for s in first[0]["sources"]} >= {blocked.id, blocker.id}
    radar_service.refresh(db_session, project.id)
    flags = db_session.query(AIDecision).filter(AIDecision.kind == "RISK_FLAG").all()
    assert len(flags) == 1 and flags[0].status == "PROPOSED"          # no duplicates on repeated loads


def test_flag_is_superseded_when_blocker_is_done_and_not_renagged_after_dismiss(db_session):
    project, blocker, blocked = _project(db_session)
    _assign(db_session, blocked)
    flag_id = radar_service.refresh(db_session, project.id)[0]["decision_id"]
    resolve_decision(db_session, flag_id, "REJECT")
    assert radar_service.refresh(db_session, project.id) == []         # dismissed recently: don't nag

    project2, blocker2, blocked2 = _project(db_session)
    _assign(db_session, blocked2)
    radar_service.refresh(db_session, project2.id)
    blocker2.status = "DONE"
    db_session.commit()
    assert radar_service.refresh(db_session, project2.id) == []
    d = db_session.query(AIDecision).filter(AIDecision.project_id == project2.id, AIDecision.kind == "RISK_FLAG").one()
    assert d.status == "SUPERSEDED"


def test_unassigned_blocked_task_is_not_flagged_as_stalled(db_session):
    project, _, _ = _project(db_session)
    assert radar_service.refresh(db_session, project.id) == []


def test_workaround_signal_from_commits_touching_blocker_area(db_session):
    project, blocker, blocked = _project(db_session, stall_days=0)
    db_session.add(AIDecision(kind="COMMIT_MATCH", project_id=project.id, subject_type="TASK", subject_id=blocked.id,
                              inputs={"changed_files": ["backend/email/smtp.py", "frontend/x.tsx"]}, status="APPLIED"))
    db_session.commit()
    flags = radar_service.refresh(db_session, project.id)
    assert [f["signal"] for f in flags] == ["WORKAROUND"]
    assert any(s.get("file") == "backend/email/smtp.py" for s in flags[0]["sources"])


def test_cited_pulse_sentences_all_have_sources(db_session):
    project, blocker, blocked = _project(db_session)
    _assign(db_session, blocked)
    blocked.status = "DONE"
    db_session.commit()
    pulse = generate_project_pulse(db_session, project_id=project.id)
    assert pulse["summary_method"] == "facts_only_v1"
    assert pulse["summary_sentences"] and all(s["sources"] for s in pulse["summary_sentences"])
    assert pulse["standup_summary"].startswith("1 of 2 tasks are done (50%).")
    assert all("sources" in r for r in pulse["risks"])
