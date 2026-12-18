import os
import logging
from pathlib import Path
from typing import Optional
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, declarative_base
from app.config import get_settings

logger = logging.getLogger("wipit.database")
settings = get_settings()


def _int_env(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


if settings.general.database_url:
    # Server database (PostgreSQL, e.g. Supabase). No local file, so no file backup before migrations.
    SQLALCHEMY_DATABASE_URL = settings.general.database_url
    db_path: Optional[Path] = None
    IS_SQLITE = SQLALCHEMY_DATABASE_URL.startswith("sqlite")
else:
    db_path = Path(settings.general.database_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    SQLALCHEMY_DATABASE_URL = f"sqlite:///{db_path.resolve()}"
    IS_SQLITE = True

if IS_SQLITE:
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        connect_args={"check_same_thread": False}
    )

    # Enable WAL (Write-Ahead Logging) and foreign key constraints for SQLite
    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()
else:
    # Pooled PostgreSQL. pre_ping drops connections the pooler (Supavisor) closed while idle; recycle stays under
    # its idle timeout. Size per process: keep pool_size + max_overflow, times the worker count, under the
    # database's connection limit.
    engine = create_engine(
        SQLALCHEMY_DATABASE_URL,
        pool_size=_int_env("WIPIT_DB_POOL_SIZE", 5),
        max_overflow=_int_env("WIPIT_DB_MAX_OVERFLOW", 5),
        pool_timeout=30,
        pool_recycle=_int_env("WIPIT_DB_POOL_RECYCLE", 300),
        pool_pre_ping=True,
        connect_args={"connect_timeout": 10, "application_name": "wipit-api"},
    )

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()


def get_db():
    """FastAPI dependency to yield a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


class DatabaseMigrationError(RuntimeError):
    """Raised when the schema cannot be brought to the current revision. The app must not start."""


MAX_DB_BACKUPS = 5

# Columns the pre-Alembic runtime PRAGMA patch used to add. Legacy databases are brought to
# exactly the 0001_baseline shape with these before being stamped.
_LEGACY_COLUMN_PATCHES = {
    "tasks": [
        ("project_id", "TEXT REFERENCES projects(id) ON DELETE CASCADE"),
        ("blocked_by", "TEXT DEFAULT '[]'"),
        ("blocks", "TEXT DEFAULT '[]'"),
    ],
    "reconciliations": [
        ("stage1_score", "REAL DEFAULT 0.0"),
        ("evidence_json", "TEXT DEFAULT '{}'"),
    ],
    "projects": [
        ("settings_json", "TEXT DEFAULT '{}'"),
    ],
}

_LEGACY_PROJECTS_DDL = """
CREATE TABLE projects (
    id VARCHAR(36) NOT NULL PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    description TEXT,
    archetype VARCHAR(50),
    repo_id VARCHAR(36) REFERENCES repositories(id) ON DELETE SET NULL,
    default_branch VARCHAR(100),
    settings_json TEXT DEFAULT '{}',
    created_at DATETIME,
    updated_at DATETIME
)
"""


def _table_names(conn) -> set:
    from sqlalchemy import inspect
    return set(inspect(conn).get_table_names())


def _patch_legacy_schema(conn) -> None:
    """Bring a pre-Alembic database to the exact 0001_baseline shape (idempotent)."""
    tables = _table_names(conn)
    if "projects" not in tables:
        conn.exec_driver_sql(_LEGACY_PROJECTS_DDL)
        logger.info("Legacy patch: created projects table.")
    for table, columns in _LEGACY_COLUMN_PATCHES.items():
        if table not in _table_names(conn):
            continue
        existing = {row[1] for row in conn.exec_driver_sql(f"PRAGMA table_info({table})").fetchall()}
        for col_name, col_ddl in columns:
            if col_name not in existing:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_ddl}")
                logger.info(f"Legacy patch: added {table}.{col_name}.")


def _backup_database(file_path: Path, reason: str) -> Optional[Path]:
    """Copy the SQLite file before a schema change and keep only the newest MAX_DB_BACKUPS copies."""
    import shutil
    from datetime import datetime, timezone

    if not file_path.exists() or file_path.stat().st_size == 0:
        return None
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    bak_path = file_path.with_name(f"{file_path.name}.bak-{ts}")
    shutil.copy2(file_path, bak_path)
    logger.info(f"Database backed up to {bak_path} ({reason}).")

    backups = sorted(file_path.parent.glob(f"{file_path.name}.bak-*"))
    for old in backups[:-MAX_DB_BACKUPS]:
        try:
            old.unlink()
        except OSError:
            pass
    return bak_path


def run_migrations(target_engine, database_url: str, file_path: Optional[Path] = None) -> None:
    """
    Bring the database at `database_url` to the latest Alembic revision.

    - Pre-Alembic databases are patched to the baseline shape, then stamped 0001_baseline.
    - A backup is taken only when there are pending migrations.
    - Any failure raises DatabaseMigrationError (no silent create_all fallback: a half-migrated
      schema is worse than a server that refuses to start with a clear message).
    """
    try:
        from alembic.config import Config
        from alembic import command
        from alembic.runtime.migration import MigrationContext
        from alembic.script import ScriptDirectory
    except ImportError as e:
        logger.warning(f"Alembic is not installed ({e}); ensuring tables via SQLAlchemy metadata.")
        import app.models  # noqa: F401
        Base.metadata.create_all(bind=target_engine)
        return

    alembic_ini_path = Path(__file__).resolve().parent.parent / "alembic.ini"
    alembic_cfg = Config(str(alembic_ini_path))
    alembic_cfg.set_main_option("script_location", str(alembic_ini_path.parent / "alembic"))
    # ConfigParser treats "%" as interpolation; URL-encoded passwords (e.g. %40) must be escaped.
    alembic_cfg.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    head_revision = ScriptDirectory.from_config(alembic_cfg).get_current_head()

    with target_engine.connect() as conn:
        tables = _table_names(conn)
        is_legacy = "repositories" in tables and "alembic_version" not in tables
        current_revision = None if is_legacy else MigrationContext.configure(conn).get_current_revision()

    if current_revision == head_revision:
        return

    backup_path = None
    if file_path is not None:
        try:
            backup_path = _backup_database(file_path, f"migrating {current_revision or 'legacy'} -> {head_revision}")
        except OSError as e:
            raise DatabaseMigrationError(f"Could not back up database before migrating: {e}") from e

    try:
        if is_legacy:
            logger.info("Pre-Alembic WIPIT database detected: patching to baseline and stamping 0001_baseline.")
            with target_engine.begin() as conn:
                _patch_legacy_schema(conn)
            command.stamp(alembic_cfg, "0001_baseline")
        command.upgrade(alembic_cfg, "head")
        logger.info(f"Database migrated to {head_revision}.")
    except Exception as e:
        hint = f" A backup was saved at {backup_path}." if backup_path else ""
        raise DatabaseMigrationError(f"Database migration failed: {e}.{hint}") from e


def init_db():
    """Migrate the database to the latest revision. Projects are only ever created by the PM."""
    run_migrations(engine, SQLALCHEMY_DATABASE_URL, db_path if IS_SQLITE else None)
