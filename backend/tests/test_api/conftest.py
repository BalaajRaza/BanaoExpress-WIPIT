import os
os.environ["WIPIT_TESTING"] = "1"
import pytest
from pathlib import Path
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from fastapi.testclient import TestClient

from app.config import get_settings
from app.database import Base
from app.api.deps import get_db
from app.main import app

# Disable background git polling daemon during test runs
get_settings().git_observer.mode = "disabled"

TEST_DB_PATH = Path("./data/test_wipit.db")
TEST_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
# Set WIPIT_TEST_DATABASE_URL (e.g. postgresql+psycopg2://postgres:test@localhost:55432/wipit_test) to run the
# API suite against PostgreSQL instead of SQLite. Use a throwaway database: every table is dropped.
_PG_TEST_URL = os.environ.get("WIPIT_TEST_DATABASE_URL")
TEST_DB_URL = _PG_TEST_URL or f"sqlite:///{TEST_DB_PATH.resolve()}"

test_engine = (
    create_engine(TEST_DB_URL)
    if _PG_TEST_URL
    else create_engine(TEST_DB_URL, connect_args={"check_same_thread": False})
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="session", autouse=True)
def setup_test_database():
    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)
    if TEST_DB_PATH.exists():
        try:
            TEST_DB_PATH.unlink()
        except Exception:
            pass


@pytest.fixture(autouse=True)
def clean_tables():
    yield
    # Truncate tables after each test
    session = TestingSessionLocal()
    try:
        for table in reversed(Base.metadata.sorted_tables):
            session.execute(table.delete())
        session.commit()
    finally:
        session.close()


@pytest.fixture
def db_session():
    session = TestingSessionLocal()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def client():
    def override_get_db():
        session = TestingSessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app, raise_server_exceptions=True)
    yield test_client
    app.dependency_overrides.clear()
