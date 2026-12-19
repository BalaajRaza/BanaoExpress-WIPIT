"""Cards with a suggestion waiting for approval belong in In Review

Revision ID: 0018_waiting_cards_in_review
Revises: 0017_three_task_statuses
Create Date: 2026-12-03

Suggestions used to leave the card in To Do until accepted, so the board and dashboard showed nothing in review
while the Reviews inbox was full. New suggestions now move the card; this moves the ones already waiting.
"""
from alembic import op

revision = "0018_waiting_cards_in_review"
down_revision = "0017_three_task_statuses"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "UPDATE tasks SET status = 'IN_REVIEW' WHERE status = 'TO_DO' AND id IN ("
        "SELECT task_id FROM reconciliations WHERE is_approved IS NULL AND new_status IN ('IN_REVIEW', 'DONE'))"
    )


def downgrade() -> None:
    pass  # which cards were moved by hand since can't be told apart
