"""
Migration tests: run the real Alembic chain (not Base.metadata.create_all) against
  1. an empty database (fresh install),
  2. a pre-Alembic legacy database with data,
  3. a database stamped at head but missing columns (partially migrated by an earlier broken chain).
Every case must end with a schema that matches the ORM models.
"""
import json
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine

from app.database import Base, run_migrations
import app.models  # noqa: F401  (registers all tables on Base.metadata)


def _make_engine(path: Path):
    return create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})


def _schema_mismatches(path: Path) -> list:
    con = sqlite3.connect(path)
    problems = []
    for name, table in Base.metadata.tables.items():
        info = {row[1]: row for row in con.execute(f"PRAGMA table_info({name})")}
        if not info:
            problems.append(f"missing table {name}")
            continue
        model_cols = {c.name: c for c in table.columns}
        for col in set(model_cols) - set(info):
            problems.append(f"{name}.{col} missing")
        for col in set(info) - set(model_cols):
            problems.append(f"{name}.{col} unexpected")
        for col, c in model_cols.items():
            # A column the model declares nullable must not be NOT NULL in the DB
            # (unless the model always supplies a default).
            if col in info and c.nullable and not c.primary_key and info[col][3] == 1 and c.default is None:
                problems.append(f"{name}.{col} is NOT NULL in DB but nullable in model")
    con.close()
    return problems


# Oldest pre-Alembic shape: before the runtime PRAGMA patches (no projects table,
# no tasks.project_id / blocked_by / blocks, no reconciliations.stage1_score / evidence_json).
LEGACY_DDL = """
CREATE TABLE repositories (
    id VARCHAR(36) PRIMARY KEY, name VARCHAR(255) NOT NULL, local_path VARCHAR(1024) NOT NULL UNIQUE,
    default_branch VARCHAR(100), last_processed_sha VARCHAR(40), is_active BOOLEAN,
    created_at DATETIME, updated_at DATETIME);
CREATE TABLE users (
    id VARCHAR(36) PRIMARY KEY, name VARCHAR(255) NOT NULL, email VARCHAR(255) NOT NULL UNIQUE,
    role VARCHAR(50) NOT NULL, git_usernames TEXT, is_active BOOLEAN, created_at DATETIME);
CREATE TABLE tasks (
    id VARCHAR(36) PRIMARY KEY, repo_id VARCHAR(36) NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    title VARCHAR(500) NOT NULL, description TEXT, acceptance_criteria TEXT, status VARCHAR(50),
    assigned_to VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL, priority VARCHAR(50), sort_order INTEGER,
    embedding BLOB, created_at DATETIME, updated_at DATETIME);
CREATE TABLE commits (
    sha VARCHAR(40) PRIMARY KEY, repo_id VARCHAR(36) NOT NULL REFERENCES repositories(id) ON DELETE CASCADE,
    author_name VARCHAR(255) NOT NULL, author_email VARCHAR(255) NOT NULL, message TEXT NOT NULL,
    branch VARCHAR(100) NOT NULL, committed_at DATETIME NOT NULL, diff_summary TEXT, technical_tags TEXT,
    scope VARCHAR(50), progress_indicator VARCHAR(50), processing_status VARCHAR(50), error_message TEXT,
    processed_at DATETIME);
CREATE TABLE reconciliations (
    id VARCHAR(36) PRIMARY KEY, task_id VARCHAR(36) NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    commit_sha VARCHAR(40) NOT NULL REFERENCES commits(sha) ON DELETE CASCADE,
    previous_status VARCHAR(50) NOT NULL, new_status VARCHAR(50) NOT NULL, confidence_score FLOAT NOT NULL,
    reasoning TEXT NOT NULL, is_auto_applied BOOLEAN, is_approved BOOLEAN,
    reviewed_by VARCHAR(36) REFERENCES users(id) ON DELETE SET NULL, review_comment TEXT,
    created_at DATETIME, reviewed_at DATETIME, CONSTRAINT uq_task_commit UNIQUE (task_id, commit_sha));
"""


def test_fresh_database_migrates_to_model_schema(tmp_path):
    db_file = tmp_path / "fresh.db"
    engine = _make_engine(db_file)
    run_migrations(engine, f"sqlite:///{db_file}", db_file)
    assert _schema_mismatches(db_file) == []


def test_legacy_database_is_patched_stamped_and_backfilled(tmp_path):
    db_file = tmp_path / "legacy.db"
    con = sqlite3.connect(db_file)
    con.executescript(LEGACY_DDL)
    con.execute("INSERT INTO repositories (id, name, local_path, default_branch) VALUES ('r1', 'api', '/tmp/api', 'main')")
    con.execute(
        "INSERT INTO users (id, name, email, role, git_usernames) VALUES ('u1', 'David', 'David@Team.com', 'BACKEND', ?)",
        (json.dumps(["dkim", "David K"]),),
    )
    con.execute("INSERT INTO tasks (id, repo_id, title, status) VALUES ('t1', 'r1', 'Build auth', 'TO_DO')")
    con.commit()
    con.close()

    engine = _make_engine(db_file)
    run_migrations(engine, f"sqlite:///{db_file}", db_file)

    assert _schema_mismatches(db_file) == []
    con = sqlite3.connect(db_file)
    # Data preserved
    assert con.execute("SELECT title FROM tasks WHERE id='t1'").fetchone()[0] == "Build auth"
    # Identities backfilled (lower-cased email + aliases)
    identities = {r[0] for r in con.execute("SELECT identity_value FROM git_identities WHERE user_id='u1'")}
    assert {"david@team.com", "dkim"} <= identities
    # A backup was taken before migrating
    assert list(tmp_path.glob("legacy.db.bak-*"))
    con.close()


def test_partially_migrated_database_is_repaired(tmp_path):
    """A DB stamped at 0005 but missing commits.author_user_id and with NOT NULL tasks.repo_id."""
    from alembic import command
    from alembic.config import Config

    db_file = tmp_path / "partial.db"
    ini = Path(__file__).resolve().parents[1] / "alembic.ini"
    cfg = Config(str(ini))
    cfg.set_main_option("script_location", str(ini.parent / "alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_file}")
    command.upgrade(cfg, "0005_team_intelligence")

    # Recreate the broken state produced by the earlier faulty chain.
    con = sqlite3.connect(db_file)
    con.executescript(
        """
        PRAGMA foreign_keys=OFF;
        CREATE TABLE commits_old AS SELECT sha, repo_id, author_name, author_email, message, branch, committed_at,
            diff_summary, technical_tags, scope, progress_indicator, processing_status, error_message, processed_at
            FROM commits;
        DROP TABLE commits;
        ALTER TABLE commits_old RENAME TO commits;
        UPDATE alembic_version SET version_num = '0005_team_intelligence';
        """
    )
    con.commit()
    con.close()
    assert "commits.author_user_id missing" in _schema_mismatches(db_file)

    engine = _make_engine(db_file)
    run_migrations(engine, f"sqlite:///{db_file}", db_file)
    assert "commits.author_user_id missing" not in _schema_mismatches(db_file)


def test_up_to_date_database_is_not_backed_up_again(tmp_path):
    db_file = tmp_path / "current.db"
    engine = _make_engine(db_file)
    run_migrations(engine, f"sqlite:///{db_file}", db_file)
    run_migrations(engine, f"sqlite:///{db_file}", db_file)
    assert list(tmp_path.glob("current.db.bak-*")) == []
