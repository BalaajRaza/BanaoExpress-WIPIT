"""Sign in with Google: remember which Google account belongs to which user

Revision ID: 0019_google_sign_in
Revises: 0018_waiting_cards_in_review
Create Date: 2026-12-11
"""
import sqlalchemy as sa
from alembic import op

revision = "0019_google_sign_in"
down_revision = "0018_waiting_cards_in_review"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("google_sub", sa.String(64), nullable=True))
        batch.create_index("ix_users_google_sub", ["google_sub"], unique=True)


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_index("ix_users_google_sub")
        batch.drop_column("google_sub")
