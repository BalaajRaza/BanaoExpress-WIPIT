"""Alembic migrations on PostgreSQL (Supabase in production).

Skipped unless WIPIT_TEST_PG_MIGRATIONS_URL points at a THROWAWAY database: the public schema is dropped. Local run:
    docker run -d --name wipit-pgtest -e POSTGRES_PASSWORD=test -p 55432:5432 postgres:16-alpine
    WIPIT_TEST_PG_MIGRATIONS_URL=postgresql+psycopg2://postgres:test@localhost:55432/postgres python -m pytest tests/test_migrations_postgres.py
"""
import os

import pytest
from sqlalchemy import create_engine, inspect, text

PG_URL = os.environ.get("WIPIT_TEST_PG_MIGRATIONS_URL")
pytestmark = pytest.mark.skipif(not PG_URL, reason="WIPIT_TEST_PG_MIGRATIONS_URL not set")


def test_all_migrations_apply_and_commit_on_postgres():
    from alembic.script import ScriptDirectory
    from alembic.config import Config
    from app.database import run_migrations
    from pathlib import Path

    engine = create_engine(PG_URL)
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))

    run_migrations(engine, PG_URL, None)
    run_migrations(engine, PG_URL, None)  # second run is a no-op

    ini = Path(__file__).resolve().parent.parent / "alembic.ini"
    cfg = Config(str(ini))
    cfg.set_main_option("script_location", str(ini.parent / "alembic"))
    head = ScriptDirectory.from_config(cfg).get_current_head()

    # Fresh connection: before the fix the migrations ran inside a transaction nobody committed and vanished.
    with create_engine(PG_URL).connect() as c:
        assert c.execute(text("SELECT version_num FROM alembic_version")).scalar() == head
        tables = set(inspect(c).get_table_names())
    for expected in ("projects", "tasks", "commits", "requirements", "project_plans", "users", "jobs", "ai_decisions"):
        assert expected in tables
