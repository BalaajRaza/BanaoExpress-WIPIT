import pytest
from app.models import Repository, Task, Commit, Reconciliation


@pytest.fixture
def seeded_data(db_session):
    repo = Repository(name="Recon Repo", local_path="/tmp/recon_repo")
    db_session.add(repo)
    db_session.commit()

    task = Task(repo_id=repo.id, title="Test Task", status="TO_DO")
    db_session.add(task)
    db_session.commit()

    commit = Commit(
        sha="abcdef1234567890abcdef1234567890abcdef12",
        repo_id=repo.id,
        author_name="Dev",
        author_email="dev@team.com",
        message="wip",
        branch="main",
        committed_at=task.created_at,
        diff_summary="Added code",
        processing_status="PROCESSED"
    )
    db_session.add(commit)
    db_session.commit()

    recon = Reconciliation(
        task_id=task.id,
        commit_sha=commit.sha,
        previous_status="TO_DO",
        new_status="IN_REVIEW",
        confidence_score=0.72,
        reasoning="Partial progress detected",
        is_auto_applied=False,
        is_approved=None  # Pending review
    )
    db_session.add(recon)
    db_session.commit()
    db_session.refresh(recon)

    return {"repo": repo, "task": task, "commit": commit, "recon": recon}


from app.api.reconciliations import list_pending_reviews, review_reconciliation
from app.schemas.reconciliation import ReconciliationReviewRequest
from app.api.tasks import get_task


def test_list_pending_reviews(db_session, seeded_data):
    pending = list_pending_reviews(project_id=None, db=db_session)
    assert len(pending) >= 1
    assert pending[0].id == seeded_data["recon"].id
    assert pending[0].task_title == "Test Task"


def test_approve_pending_review(db_session, seeded_data):
    recon_id = seeded_data["recon"].id
    review_req = ReconciliationReviewRequest(action="APPROVE", comment="Looks good")
    data = review_reconciliation(recon_id, review_req, db=db_session)
    assert data.is_approved is True

    # Verify task status was updated in DB
    task_res = get_task(seeded_data["task"].id, db=db_session)
    assert task_res["status"] == "IN_REVIEW"


def test_reject_pending_review(db_session, seeded_data):
    recon_id = seeded_data["recon"].id
    review_req = ReconciliationReviewRequest(action="REJECT", comment="Not related")
    data = review_reconciliation(recon_id, review_req, db=db_session)
    assert data.is_approved is False

    # Verify task status remains TO_DO
    task_res = get_task(seeded_data["task"].id, db=db_session)
    assert task_res["status"] == "TO_DO"
