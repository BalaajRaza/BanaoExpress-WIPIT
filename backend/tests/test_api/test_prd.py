import json
import pytest
from unittest.mock import MagicMock, patch
from app.models import Repository, User


@pytest.fixture
def prd_repo_and_user(db_session):
    repo = Repository(name="PRD Test Repo", local_path="/tmp/prd_repo")
    user = User(name="David Miller", email="david@test.com", role="BACKEND")
    db_session.add(repo)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(repo)
    db_session.refresh(user)
    return repo, user


import json
import asyncio
import pytest
from unittest.mock import MagicMock, patch
from app.models import Repository, User
from app.api.prd import parse_prd_document, commit_prd_tasks
from app.schemas.prd import PRDCommitRequest, PRDCommitTaskItem
from app.api.tasks import list_tasks


@pytest.fixture
def prd_repo_and_user(db_session):
    repo = Repository(name="PRD Test Repo", local_path="/tmp/prd_repo")
    user = User(name="David Miller", email="david@test.com", role="BACKEND")
    db_session.add(repo)
    db_session.add(user)
    db_session.commit()
    db_session.refresh(repo)
    db_session.refresh(user)
    return repo, user


REALISTIC_PRD_BODY = """
## Security Requirements
The system shall encrypt all sensitive customer data at rest using AES-256 with keys rotated every ninety days.
Users must be able to view an audit log of every access to their records, including timestamp and actor.
The service must expose a REST endpoint that accepts payment requests with an idempotency key header.
Duplicate requests with the same idempotency key must return the original response without charging twice.
Acceptance criteria: encryption keys are never written to logs; audit entries are immutable; the payment
endpoint responds within 300 milliseconds at the 95th percentile under normal load.
Administrators should be able to revoke a compromised key, which must re-encrypt affected records in the
background without downtime for end users of the application.
"""


def test_parse_and_commit_prd_pipeline(db_session, prd_repo_and_user):
    repo, user = prd_repo_and_user

    # 1. Test Parse PRD (text input)
    prd_text = """
    # Project Vault

    ## Core Features
    - Build AES-256 encryption service for sensitive data
    - Implement authentication token validator
    """
    mock_parser = MagicMock()
    mock_parser.parse_prd.return_value = {
        "project_name": "Project Vault",
        "project_summary": "Core encryption service",
        "detected_modules": ["Security"],
        "tasks": [
            {
                "temp_id": "temp-1",
                "title": "Build AES-256 encryption service",
                "description": "Sensitive data encryption",
                "priority": "HIGH",
                "target_role": "BACKEND",
                "acceptance_criteria": ["AES-256 implemented", "Tests pass"]
            }
        ]
    }

    with patch("app.api.prd.PRDParser", return_value=mock_parser), \
         patch("app.core.embeddings.EmbeddingEngine.embed_task", return_value=None):
        parse_data = parse_prd_document(
            repo_id=repo.id,
            file=None,
            raw_text=prd_text + REALISTIC_PRD_BODY,
            document_title="Project Vault Spec",
            db=db_session
        )
        assert "Project Vault" in parse_data.project_name
        assert len(parse_data.tasks) >= 1

        # Check that backend role matched our user
        first_task = parse_data.tasks[0]
        assert first_task.title != ""
        assert len(first_task.acceptance_criteria) >= 1

        # 2. Test Commit PRD Tasks
        commit_payload = PRDCommitRequest(
            repo_id=repo.id,
            tasks=[
                PRDCommitTaskItem(
                    title="Build AES-256 encryption service",
                    description="Core encryption engine",
                    priority="HIGH",
                    assigned_to=user.id,
                    acceptance_criteria=["Ciphertext generated correctly", "Salt used for key derivation"],
                    status="TO_DO"
                )
            ]
        )
        commit_data = commit_prd_tasks(
            repo_id=repo.id,
            payload=commit_payload,
            db=db_session
        )
    assert commit_data.created_tasks_count == 1
    assert len(commit_data.task_ids) == 1

    # 3. Verify task exists on the Kanban board via list_tasks
    tasks_list = list_tasks(repo_id=repo.id, db=db_session)
    assert len(tasks_list) == 1
    assert tasks_list[0].title == "Build AES-256 encryption service"
    assert tasks_list[0].assigned_to == user.id
    assert tasks_list[0].status == "TO_DO"


def test_parse_prd_standalone(db_session):
    from app.api.prd import parse_prd_standalone

    mock_parser = MagicMock()
    mock_parser.parse_prd.return_value = {
        "project_name": "Standalone Fintech",
        "project_summary": "Autonomous ledger system",
        "detected_modules": ["Ledger", "API"],
        "tasks": [
            {
                "temp_id": "temp-1",
                "title": "Idempotent payment webhook",
                "description": "Handle double charges safely",
                "priority": "CRITICAL",
                "target_role": "BACKEND",
                "acceptance_criteria": ["Idempotency-Key validated"]
            }
        ]
    }

    candidate_roster = json.dumps([
        {"name": "Alice Backend", "email": "alice@bank.local", "role": "BACKEND"}
    ])

    with patch("app.api.prd.PRDParser", return_value=mock_parser):
        resp = parse_prd_standalone(
            file=None,
            raw_text="# Payments Spec" + REALISTIC_PRD_BODY,
            document_title="Payments Spec",
            archetype="FINTECH",
            intent=None,
            project_id=None,
            candidate_roster=candidate_roster,
            db=db_session
        )

        assert resp.project_name == "Standalone Fintech"
        assert len(resp.tasks) == 1
        assert resp.tasks[0].title == "Idempotent payment webhook"
        assert resp.tasks[0].assigned_to == "alice@bank.local"
        assert resp.tasks[0].assigned_user_name == "Alice Backend"




def test_prd_parse_rejects_images_and_short_text_before_any_model_call(db_session):
    """F1/F2: the legacy parse endpoint runs the same deterministic guardrails."""
    import io
    from unittest.mock import MagicMock
    from fastapi import HTTPException, UploadFile
    from app.api.prd import parse_prd_standalone

    jpeg = UploadFile(filename="requirements.txt", file=io.BytesIO(bytes([0xFF, 0xD8, 0xFF, 0xE0]) + bytes(2000)))
    parser = MagicMock()
    with patch("app.api.prd.PRDParser", return_value=parser):
        for kwargs in ({"file": jpeg, "raw_text": None}, {"file": None, "raw_text": "Build a payments thing"}):
            with pytest.raises(HTTPException) as exc:
                parse_prd_standalone(document_title=None, archetype=None, intent=None, project_id=None,
                                     candidate_roster=None, db=db_session, **kwargs)
            assert exc.value.status_code == 422
            assert exc.value.detail["code"] in ("UNSUPPORTED_TYPE", "TOO_SHORT")
    parser.parse_prd.assert_not_called()
