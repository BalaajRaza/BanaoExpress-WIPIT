"""Tasks have three statuses: TO_DO, IN_REVIEW, DONE (BACKLOG -> TO_DO, IN_PROGRESS -> IN_REVIEW)

Revision ID: 0017_three_task_statuses
Revises: 0016_repo_access_token
Create Date: 2026-12-03 18:00:00.000000
"""
from alembic import op

revision = '0017_three_task_statuses'
down_revision = '0016_repo_access_token'
branch_labels = None
depends_on = None

_MAP = (("BACKLOG", "TO_DO"), ("IN_PROGRESS", "IN_REVIEW"))


def upgrade() -> None:
    for old, new in _MAP:
        op.execute(f"UPDATE tasks SET status = '{new}' WHERE status = '{old}'")
        op.execute(f"UPDATE reconciliations SET new_status = '{new}' WHERE new_status = '{old}'")
        op.execute(f"UPDATE reconciliations SET previous_status = '{new}' WHERE previous_status = '{old}'")
    # A suggestion that now moves a task nowhere (TO_DO -> TO_DO) is noise: drop the pending ones.
    op.execute("DELETE FROM reconciliations WHERE is_approved IS NULL AND previous_status = new_status")


def downgrade() -> None:
    # The finer statuses can't be recovered; the three remaining ones are valid in the old schema too.
    pass
