"""create jobs table for background async work pipeline

Revision ID: 0003_jobs
Revises: 0002_multi_repo_members_identities
Create Date: 2026-11-17 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0003_jobs'
down_revision = '0002_multi_repo_members_identities'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'jobs',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('job_type', sa.String(length=50), nullable=False),
        sa.Column('project_id', sa.String(length=36), nullable=True),
        sa.Column('dedupe_key', sa.String(length=128), nullable=True),
        sa.Column('payload', sa.Text(), server_default='{}'),
        sa.Column('status', sa.String(length=20), server_default='QUEUED', nullable=False),
        sa.Column('progress', sa.Float(), server_default='0.0', nullable=False),
        sa.Column('progress_message', sa.String(length=255), nullable=True),
        sa.Column('result', sa.Text(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('attempts', sa.Integer(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
    )
    with op.batch_alter_table('jobs') as batch_op:
        batch_op.create_index('idx_jobs_status', ['status'])
        batch_op.create_index('idx_jobs_project_id', ['project_id'])
        batch_op.create_index('idx_jobs_dedupe_key', ['dedupe_key'], unique=True)
        batch_op.create_index('idx_jobs_created_at', ['created_at'])


def downgrade() -> None:
    op.drop_table('jobs')
