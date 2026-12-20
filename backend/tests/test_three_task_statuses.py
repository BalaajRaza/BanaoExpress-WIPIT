"""
The board has three columns: To Do, In Review, Done. BACKLOG and IN_PROGRESS are gone.

  * stored tasks and review history are converted (migration 0017),
  * old names sent by older clients or an AI answer are read as the new ones, other names are refused,
  * a commit that makes partial progress moves its task to In Review (not to a column that no longer exists),
  * Assisted mode applies that move by itself; finishing still needs the PM.
"""
import sqlite3

import pytest
from pydantic import ValidationError

from app.core import task_status
from app.core.confidence import suggest_status
from app.core.trust import gate_commit_match
from app.database import run_migrations
from app.schemas.task import TaskStatusUpdate, TaskUpdate
from tests.test_migrations import LEGACY_DDL, _make_engine


def test_stored_statuses_are_converted_by_the_migration(tmp_path):
    db_file = tmp_path / "old.db"
    con = sqlite3.connect(db_file)
    con.executescript(LEGACY_DDL)
    con.execute("INSERT INTO repositories (id, name, local_path) VALUES ('r', 'r', '/r')")
    for tid, status in (("t1", "BACKLOG"), ("t2", "IN_PROGRESS"), ("t3", "IN_REVIEW"), ("t4", "DONE"), ("t5", "TO_DO")):
        con.execute("INSERT INTO tasks (id, repo_id, title, status) VALUES (?, 'r', ?, ?)", (tid, tid, status))
    con.execute("INSERT INTO commits (sha, repo_id, author_name, author_email, message, branch, committed_at) "
                "VALUES ('c1', 'r', 'a', 'a@x', 'm', 'main', '2026-12-01')")
    con.execute("INSERT INTO commits (sha, repo_id, author_name, author_email, message, branch, committed_at) "
                "VALUES ('c2', 'r', 'a', 'a@x', 'm', 'main', '2026-12-01')")
    # approved history keeps its row; a pending BACKLOG -> TO_DO suggestion would now move nothing, so it goes
    con.execute("INSERT INTO reconciliations (id, task_id, commit_sha, previous_status, new_status, confidence_score, "
                "reasoning, is_approved) VALUES ('x1', 't2', 'c1', 'TO_DO', 'IN_PROGRESS', 0.9, 'r', 1)")
    con.execute("INSERT INTO reconciliations (id, task_id, commit_sha, previous_status, new_status, confidence_score, "
                "reasoning, is_approved) VALUES ('x2', 't1', 'c2', 'BACKLOG', 'TO_DO', 0.9, 'r', NULL)")
    con.commit()
    con.close()

    run_migrations(_make_engine(db_file), f"sqlite:///{db_file}", db_file)

    con = sqlite3.connect(db_file)
    statuses = dict(con.execute("SELECT id, status FROM tasks"))
    recons = {r[0]: r[1:] for r in con.execute("SELECT id, previous_status, new_status FROM reconciliations")}
    con.close()
    assert statuses == {"t1": "TO_DO", "t2": "IN_REVIEW", "t3": "IN_REVIEW", "t4": "DONE", "t5": "TO_DO"}
    assert recons == {"x1": ("TO_DO", "IN_REVIEW")}


@pytest.mark.parametrize("sent,stored", [
    ("IN_PROGRESS", "IN_REVIEW"), ("BACKLOG", "TO_DO"), ("in review", "IN_REVIEW"), ("TODO", "TO_DO"), ("DONE", "DONE"),
])
def test_old_names_are_read_as_the_three_statuses(sent, stored):
    assert TaskStatusUpdate(status=sent).status == stored
    assert TaskUpdate(status=sent).status == stored


def test_other_statuses_are_refused():
    with pytest.raises(ValidationError):
        TaskStatusUpdate(status="BLOCKED")
    assert task_status.STATUSES == ("TO_DO", "IN_REVIEW", "DONE")


def test_partial_progress_moves_a_task_to_in_review():
    assert suggest_status(related=True, all_criteria_addressed=False, any_progress=True,
                          on_default_branch=True, commit_message="add cart totals") == "IN_REVIEW"
    assert suggest_status(related=True, all_criteria_addressed=True, any_progress=True,
                          on_default_branch=False, commit_message="finish cart") == "IN_REVIEW"
    assert suggest_status(related=True, all_criteria_addressed=True, any_progress=True,
                          on_default_branch=True, commit_message="finish cart") == "DONE"


def _gate(level, recommended, current="TO_DO", default_branch=True):
    return gate_commit_match(trust_level=level, reconciler_action="AUTO_APPLY", recommended_status=recommended,
                             current_status=current, engine="LLM", on_default_branch=default_branch).action


def test_trust_levels_with_three_statuses():
    assert _gate("SHADOW", "IN_REVIEW") == "SUGGEST"
    assert _gate("ASSISTED", "IN_REVIEW") == "AUTO_APPLY"
    assert _gate("ASSISTED", "IN_PROGRESS") == "AUTO_APPLY"          # an old name from an AI answer
    assert _gate("ASSISTED", "IN_REVIEW", current="BACKLOG") == "AUTO_APPLY"
    assert _gate("ASSISTED", "DONE") == "SUGGEST"
    assert _gate("AUTONOMOUS", "IN_REVIEW", default_branch=False) == "AUTO_APPLY"
    assert _gate("AUTONOMOUS", "DONE") == "AUTO_APPLY"
    assert _gate("AUTONOMOUS", "DONE", default_branch=False) == "SUGGEST"
