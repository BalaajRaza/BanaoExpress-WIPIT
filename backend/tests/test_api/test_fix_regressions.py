"""
Regression tests for defects found in the post-implementation review of docs/improve01.md.
Each test names the defect it guards.
"""
import asyncio
import json
import subprocess
import threading
from pathlib import Path

import pytest
from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

from app.config import get_settings
from app.models import Project, Repository, ProjectRepository, Task, ActivityLog, GitIdentity
from app.schemas.onboarding import OnboardingLaunchRequest, OnboardingRosterMember
from app.schemas.project import ProjectSettingsUpdate
from app.services.settings_resolver import ProjectSettingsResolver
from app.services.onboarding_service import onboarding_service
from app.services.reconciliation_service import ReconciliationService
from app.services.activity_service import task_event_data
from app.services.event_bus import EventBus
from app.services.job_worker import job_worker
from app.core.embeddings import CandidateTask
from app.core.reconciler import build_project_lexicon
from app.api.projects import update_project_settings


# ----------------------------------------------------------------------------- helpers

def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-c", "user.name=Test Dev", "-c", "user.email=dev@example.com", *args],
        cwd=repo, check=True, capture_output=True, text=True,
    ).stdout.strip()


def _make_repo(path: Path, commits: int = 1) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    _git(path, "init", "-b", "main")
    for i in range(commits):
        (path / f"file{i}.py").write_text(f"x = {i}\n", encoding="utf-8")
        _git(path, "add", ".")
        _git(path, "commit", "-m", f"commit {i}")
    return path


@pytest.fixture
def session_factory(db_session):
    return sessionmaker(autocommit=False, autoflush=False, bind=db_session.get_bind())


# ----------------------------------------------------------------------------- settings (#5)

def test_project_without_preset_uses_global_toml_values(db_session):
    project = Project(name="p", settings_json=json.dumps({"tracked_branches": ["main"]}))
    db_session.add(project)
    db_session.commit()

    eff = ProjectSettingsResolver.resolve(project)
    assert eff.auto_transition_threshold == get_settings().reconciliation.auto_transition_threshold
    assert eff.sources["auto_transition_threshold"] == "GLOBAL"


def test_preset_values_apply_and_explicit_override_wins(db_session):
    project = Project(name="p", settings_json=json.dumps({
        "automation_preset": "CONSERVATIVE", "review_flag_threshold": 0.7
    }))
    db_session.add(project)
    db_session.commit()

    eff = ProjectSettingsResolver.resolve(project)
    assert eff.auto_transition_threshold == 0.92          # from preset
    assert eff.sources["auto_transition_threshold"] == "PRESET"
    assert eff.review_flag_threshold == 0.7               # explicit override
    assert eff.sources["review_flag_threshold"] == "PROJECT_OVERRIDE"


def test_switching_preset_clears_overrides_of_previous_preset(db_session):
    project = Project(name="p", settings_json=json.dumps({
        "automation_preset": "BALANCED", "auto_transition_threshold": 0.85
    }))
    db_session.add(project)
    db_session.commit()

    update_project_settings(project.id, ProjectSettingsUpdate(automation_preset="CONSERVATIVE"), db_session)
    db_session.refresh(project)
    eff = ProjectSettingsResolver.resolve(project)
    assert eff.automation_preset == "CONSERVATIVE"
    assert eff.auto_transition_threshold == 0.92


def test_onboarding_stores_only_changed_values(db_session, tmp_path):
    req = OnboardingLaunchRequest(
        basics={"name": "Settings Project"},
        codebase={},
        roster=[],
        backlog=[],
        automation={"preset": "BALANCED", "auto_transition_threshold": 0.85, "review_flag_threshold": 0.7},
    )
    res = onboarding_service.launch_onboarding(db_session, req)
    stored = json.loads(db_session.query(Project).filter(Project.id == res.project_id).one().settings_json)
    assert stored["automation_preset"] == "BALANCED"
    assert "auto_transition_threshold" not in stored     # same as preset -> not frozen
    assert stored["review_flag_threshold"] == 0.7        # changed by the PM -> kept


# ----------------------------------------------------------------------------- onboarding (#2, #8, D7)

def test_onboarding_accepts_subfolder_of_a_repository(db_session, tmp_path):
    repo = _make_repo(tmp_path / "mono")
    sub = repo / "services" / "api"
    sub.mkdir(parents=True)
    req = OnboardingLaunchRequest(
        basics={"name": "Sub"}, codebase={"path_or_url": str(sub), "install_hook": False},
        roster=[], backlog=[], automation={},
    )
    res = onboarding_service.launch_onboarding(db_session, req)
    link = db_session.query(ProjectRepository).filter(ProjectRepository.project_id == res.project_id).one()
    repo_row = db_session.query(Repository).filter(Repository.id == link.repo_id).one()
    assert Path(repo_row.local_path).resolve() == repo.resolve()
    assert not (sub / ".git").exists()  # never a nested repo


def test_onboarding_plain_folder_requires_consent(db_session, tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    req = OnboardingLaunchRequest(
        basics={"name": "Plain"}, codebase={"path_or_url": str(plain)}, roster=[], backlog=[], automation={},
    )
    with pytest.raises(HTTPException) as exc:
        onboarding_service.launch_onboarding(db_session, req)
    assert exc.value.status_code == 422
    assert not (plain / ".git").exists()


def test_onboarding_failure_removes_git_init_it_created(db_session, tmp_path, monkeypatch):
    plain = tmp_path / "plain2"
    plain.mkdir()

    def boom(*args, **kwargs):
        raise RuntimeError("simulated failure inside the transaction")

    monkeypatch.setattr("app.services.onboarding_service.activity_service.record", boom)
    req = OnboardingLaunchRequest(
        basics={"name": "Rollback"},
        codebase={"path_or_url": str(plain), "init_if_missing": True, "install_hook": False},
        roster=[OnboardingRosterMember(name="A", email="a@example.com")],
        backlog=[], automation={},
    )
    with pytest.raises(HTTPException):
        onboarding_service.launch_onboarding(db_session, req)
    assert not (plain / ".git").exists()                      # compensation ran
    assert db_session.query(Project).filter(Project.name == "Rollback").count() == 0


def test_onboarding_stores_grouped_extra_emails_as_identities(db_session):
    req = OnboardingLaunchRequest(
        basics={"name": "Team"}, codebase={}, backlog=[], automation={},
        roster=[OnboardingRosterMember(
            name="Ali", email="ali@acme.com", extra_emails=["ali.personal@gmail.com"], git_alias="alik"
        )],
    )
    onboarding_service.launch_onboarding(db_session, req)
    values = {i.identity_value for i in db_session.query(GitIdentity).all()}
    assert {"ali@acme.com", "ali.personal@gmail.com", "alik"} <= values


def test_register_plain_folder_needs_explicit_init(client, tmp_path):
    plain = tmp_path / "plain3"
    plain.mkdir()
    res = client.post("/api/v1/repositories", json={"local_path": str(plain)})
    assert res.status_code == 409
    assert res.json()["detail"]["state"] == "NOT_A_REPO"
    assert not (plain / ".git").exists()

    res = client.post("/api/v1/repositories", json={"local_path": str(plain), "init_if_missing": True})
    assert res.status_code == 201
    assert (plain / ".git").exists()


# ----------------------------------------------------------------------------- worker (critical, #6, #9, D8)

def test_worker_commit_handler_runs_pipeline_and_verifies_hook(db_session, session_factory, tmp_path, monkeypatch):
    repo_path = _make_repo(tmp_path / "hooked")
    repo = Repository(name="hooked", local_path=str(repo_path.resolve()), default_branch="main")
    project = Project(name="hooked-project")
    db_session.add_all([repo, project])
    db_session.flush()
    db_session.add(ProjectRepository(project_id=project.id, repo_id=repo.id, is_primary=True, hook_installed=True))
    db_session.commit()

    calls = {}

    def fake_process_commit(self, db, commit_sha, repo_path, author_email=None, branch=None):
        calls.update(commit_sha=commit_sha, repo_path=repo_path, author_email=author_email, branch=branch)
        return {"status": "SUCCESS", "commit_sha": commit_sha}

    monkeypatch.setattr(ReconciliationService, "process_commit", fake_process_commit)
    monkeypatch.setattr("app.services.job_worker.SessionLocal", session_factory)

    result = job_worker._handle_process_commit({
        "commit_sha": "abc123", "repo_path": str(repo_path), "author_email": "dev@example.com",
        "branch": "main", "source": "hook",
    })
    assert result["status"] == "SUCCESS"
    assert calls == {"commit_sha": "abc123", "repo_path": str(repo_path),
                     "author_email": "dev@example.com", "branch": "main"}
    db_session.expire_all()
    link = db_session.query(ProjectRepository).filter(ProjectRepository.repo_id == repo.id).one()
    assert link.hook_verified_at is not None


def test_worker_commit_handler_surfaces_git_errors(session_factory, monkeypatch):
    monkeypatch.setattr(ReconciliationService, "process_commit",
                        lambda self, db, **kw: {"status": "GIT_ERROR", "error": "bad object"})
    monkeypatch.setattr("app.services.job_worker.SessionLocal", session_factory)
    with pytest.raises(RuntimeError):
        job_worker._handle_process_commit({"commit_sha": "deadbeef", "repo_path": "/nowhere"})


def test_import_history_processes_last_n_commits_oldest_first(db_session, session_factory, tmp_path, monkeypatch):
    repo_path = _make_repo(tmp_path / "history", commits=3)
    repo = Repository(name="history", local_path=str(repo_path.resolve()), default_branch="main")
    db_session.add(repo)
    db_session.commit()
    all_shas = _git(repo_path, "log", "--reverse", "--format=%H").splitlines()

    seen = []
    monkeypatch.setattr(ReconciliationService, "process_commit",
                        lambda self, db, commit_sha, repo_path, **kw: seen.append(commit_sha) or {"status": "SUCCESS"})
    monkeypatch.setattr("app.services.job_worker.SessionLocal", session_factory)

    result = job_worker._handle_import_history({"repo_id": repo.id, "count": 2})
    assert seen == all_shas[-2:]
    assert result["processed"] == 2


def test_observer_queues_commits_instead_of_processing_inline(db_session, tmp_path, monkeypatch):
    from app.services.git_observer import git_observer

    repo_path = _make_repo(tmp_path / "observed", commits=3)
    shas = _git(repo_path, "log", "--reverse", "--format=%H").splitlines()
    repo = Repository(name="observed", local_path=str(repo_path.resolve()), default_branch="main",
                      last_processed_sha=shas[0])
    db_session.add(repo)
    db_session.commit()

    queued = []
    monkeypatch.setattr(job_worker, "enqueue", lambda db, job_type, payload, **kw: queued.append((job_type, payload["commit_sha"], kw.get("dedupe_key"))))
    monkeypatch.setattr(ReconciliationService, "process_commit",
                        lambda *a, **k: pytest.fail("observer must not process commits inline"))

    git_observer._check_repo(db_session, repo)
    assert queued == [("PROCESS_COMMIT", sha, f"commit:{sha}") for sha in shas[1:]]


def test_embed_tasks_handler_reads_json_criteria_and_embeds_every_task(db_session, session_factory, monkeypatch):
    """Found in the end-to-end smoke test: the handler used a non-existent Task.criteria_list
    and capped work at 50 tasks, so no task ever got an embedding."""
    project = Project(name="embed")
    db_session.add(project)
    db_session.flush()
    tasks = [
        Task(project_id=project.id, title=f"Task {i}", acceptance_criteria=json.dumps([f"crit {i}"]))
        for i in range(70)
    ]
    db_session.add_all(tasks)
    db_session.commit()

    seen_criteria = []

    def fake_batch(items):
        seen_criteria.extend(item["acceptance_criteria"] for item in items)
        return [b"\x00\x00\x80\x3f" for _ in items]

    monkeypatch.setattr(job_worker._embedding_engine, "embed_tasks_batch", fake_batch)
    monkeypatch.setattr("app.services.job_worker.SessionLocal", session_factory)

    result = job_worker._handle_embed_tasks({"task_ids": [t.id for t in tasks]})
    assert result["embedded_count"] == 70
    assert ["crit 0"] in seen_criteria
    db_session.expire_all()
    assert db_session.query(Task).filter(Task.embedding.is_(None)).count() == 0


# ----------------------------------------------------------------------------- events (D5)

def test_task_event_payload_has_canonical_fields(db_session):
    task = Task(title="t", status="IN_REVIEW", priority="HIGH", project_id=None)
    task.id = "task-1"
    data = task_event_data(task, previous_status="TO_DO")
    assert data["id"] == data["task_id"] == "task-1"
    assert data["status"] == data["new_status"] == "IN_REVIEW"
    assert data["previous_status"] == "TO_DO"


def test_event_bus_delivers_events_published_from_worker_threads():
    async def scenario():
        bus = EventBus()
        stream = bus.subscribe()
        assert (await stream.__anext__()).startswith("event: connected")
        threading.Thread(target=bus.publish, args=("task_updated", {"id": "t1"}, 7)).start()
        msg = await asyncio.wait_for(stream.__anext__(), timeout=2.0)  # well under the 15s heartbeat
        await stream.aclose()
        return msg

    msg = asyncio.run(scenario())
    assert "event: task_updated" in msg and "id: 7" in msg


def test_reconciliation_events_use_live_event_names(db_session):
    """Replay serves ActivityLog rows: their names must be ones the frontend subscribes to."""
    live_names = {"task_updated", "task_created", "task_deleted", "commit_processed",
                  "reconciliation_created", "review_needed", "review_rejected",
                  "job_queued", "job_progress", "job_finished", "job_failed"}
    source = Path(__file__).resolve().parents[2] / "app" / "services" / "reconciliation_service.py"
    text = source.read_text(encoding="utf-8")
    assert "TASK_AUTO_TRANSITIONED" not in text and "RECONCILIATION_FLAGGED" not in text
    for name in ("task_updated", "review_needed", "reconciliation_created"):
        assert name in live_names and f'"{name}"' in text


# ----------------------------------------------------------------------------- lexicon (D10)

def test_lexicon_keeps_distinctive_terms_and_drops_ubiquitous_ones():
    tasks = [
        CandidateTask(id=str(i), title=f"Acme {t}", description="", acceptance_criteria=[], status="TO_DO")
        for i, t in enumerate(["invoice export", "dashboard charts", "invoice email", "profile avatar"])
    ]
    lexicon = build_project_lexicon("CUSTOM", tasks)
    assert "avatar" in lexicon and "charts" in lexicon   # distinctive
    assert "acme" not in lexicon                          # in every task -> no signal
    assert "stripe" not in lexicon and "redis" not in lexicon  # no benchmark vendor words
