"""per-criterion evidence across commits + task expected paths (improve02 §8.3)

Revision ID: 0010_criteria_evidence
Revises: 0009_requirements
Create Date: 2026-11-17 20:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = '0010_criteria_evidence'
down_revision = '0009_requirements'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


def upgrade() -> None:
    with op.batch_alter_table('tasks', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('expected_paths', sa.Text(), nullable=True))

    op.create_table(
        'task_criteria_evidence',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('task_id', sa.String(36), sa.ForeignKey('tasks.id', ondelete='CASCADE'), nullable=False),
        sa.Column('criterion_index', sa.Integer(), nullable=False),
        sa.Column('criterion', sa.Text(), nullable=False),
        sa.Column('verdict', sa.String(16), nullable=False),
        sa.Column('commit_sha', sa.String(40), nullable=False),
        sa.Column('file', sa.String(1024), nullable=True),
        sa.Column('hunk_header', sa.String(255), nullable=True),
        sa.Column('decision_id', sa.String(36), sa.ForeignKey('ai_decisions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_task_criteria_evidence_task', 'task_criteria_evidence', ['task_id', 'criterion_index'])


def downgrade() -> None:
    op.drop_table('task_criteria_evidence')
    with op.batch_alter_table('tasks', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('expected_paths')
