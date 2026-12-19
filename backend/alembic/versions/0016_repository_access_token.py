"""repositories.access_token_enc: an encrypted read-only token for private repositories connected by URL

Revision ID: 0016_repo_access_token
Revises: 0015_email_verify_invites
Create Date: 2026-12-03 12:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = '0016_repo_access_token'
down_revision = '0015_email_verify_invites'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('repositories') as batch_op:
        batch_op.add_column(sa.Column('access_token_enc', sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('repositories') as batch_op:
        batch_op.drop_column('access_token_enc')
