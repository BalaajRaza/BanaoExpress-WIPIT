"""
A suggestion waiting for approval puts its card in In Review (it used to stay in To Do, so the board and dashboard
showed nothing in review while the Reviews inbox was full). Only an approval moves it to Done; rejecting sends it
back. Also: the commit-detail endpoint returns the real diff (it failed with a server error: missing import).
"""
import sqlite3

from app.database import run_migrations
from app.models import Reconciliation, Task
from app.services.decision_resolution import resolve_decision
from tests.test_api.test_wp1_trust import _git, _process, board  # noqa: F401  (fixture)
from tests.test_migrations import LEGACY_DDL, _make_engine


def _second_commit(repo):
    from pathlib import Path
    path = Path(repo.local_path)
    (path / "mail.py").write_text("def send_reset(): pass\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "send the reset email")
    return _git(path, "rev-parse", "HEAD")


def _recons(db, task):
    return db.query(Reconciliation).filter(Reconciliation.task_id == task.id).all()


def test_second_commit_is_still_recorded_and_card_returns_only_after_all_are_rejected(db_session, board):  # noqa: F811
    repo, task, sha = board("SHADOW")
    _process(db_session, repo, sha)
    _process(db_session, repo, _second_commit(repo))
    first, second = _recons(db_session, task)
    assert {r.previous_status for r in (first, second)} == {"TO_DO"}

    resolve_decision(db_session, first.decision_id, "REJECT")
    db_session.expire_all()
    assert db_session.get(Task, task.id).status == "IN_REVIEW"   # one is still waiting
    resolve_decision(db_session, second.decision_id, "REJECT")
    db_session.expire_all()
    assert db_session.get(Task, task.id).status == "TO_DO"


def test_approving_keeps_history_and_an_older_suggestion_never_reopens_done(db_session, board):  # noqa: F811
    repo, task, sha = board("SHADOW")
    _process(db_session, repo, sha)
    _process(db_session, repo, _second_commit(repo), recommended="DONE")
    older, finishing = sorted(_recons(db_session, task), key=lambda r: r.new_status == "DONE")

    resolve_decision(db_session, finishing.decision_id, "ACCEPT")
    db_session.expire_all()
    assert db_session.get(Task, task.id).status == "DONE"
    resolve_decision(db_session, older.decision_id, "ACCEPT")
    db_session.expire_all()
    assert db_session.get(Task, task.id).status == "DONE"


def test_cards_already_waiting_are_moved_by_the_migration(tmp_path):
    db_file = tmp_path / "old.db"
    con = sqlite3.connect(db_file)
    con.executescript(LEGACY_DDL)
    con.execute("INSERT INTO repositories (id, name, local_path) VALUES ('r', 'r', '/r')")
    for tid in ("waiting", "rejected", "untouched"):
        con.execute("INSERT INTO tasks (id, repo_id, title, status) VALUES (?, 'r', ?, 'TO_DO')", (tid, tid))
    for sha in ("c1", "c2"):
        con.execute("INSERT INTO commits (sha, repo_id, author_name, author_email, message, branch, committed_at) "
                    "VALUES (?, 'r', 'a', 'a@x', 'm', 'main', '2026-12-01')", (sha,))
    for rid, tid, sha, approved in (("x1", "waiting", "c1", None), ("x2", "rejected", "c2", 0)):
        con.execute("INSERT INTO reconciliations (id, task_id, commit_sha, previous_status, new_status, "
                    "confidence_score, reasoning, is_approved) VALUES (?, ?, ?, 'TO_DO', 'DONE', 0.7, 'r', ?)",
                    (rid, tid, sha, approved))
    con.commit()
    con.close()

    run_migrations(_make_engine(db_file), f"sqlite:///{db_file}", db_file)

    con = sqlite3.connect(db_file)
    statuses = dict(con.execute("SELECT id, status FROM tasks"))
    con.close()
    assert statuses == {"waiting": "IN_REVIEW", "rejected": "TO_DO", "untouched": "TO_DO"}


def test_commit_detail_returns_the_diff(db_session, board, client):  # noqa: F811
    repo, task, sha = board("SHADOW")
    _process(db_session, repo, sha)

    res = client.get(f"/api/v1/commits/{sha}")
    assert res.status_code == 200
    body = res.json()
    assert "+def reset(): pass" in body["diff"] and body["diff_error"] is None
    assert [f["path"] for f in body["changed_files"]] == ["reset.py"]
    assert body["reconciliations"][0]["is_approved"] is None
