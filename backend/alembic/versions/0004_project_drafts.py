"""create project_drafts table for resumable onboarding

Revision ID: 0004_project_drafts
Revises: 0003_jobs
Create Date: 2026-11-17 00:30:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0004_project_drafts'
down_revision = '0003_jobs'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'project_drafts',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('current_step', sa.Integer(), server_default='1', nullable=False),
        sa.Column('data', sa.Text(), server_default='{}', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    with op.batch_alter_table('project_drafts') as batch_op:
        batch_op.create_index('idx_project_drafts_updated_at', ['updated_at'])


def downgrade() -> None:
    op.drop_table('project_drafts')
