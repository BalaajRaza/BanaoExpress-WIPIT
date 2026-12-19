"""planning v2: plans, phases, features; scheduling fields on tasks and proposals

Revision ID: 0012_planning
Revises: 0011_auth_user_fields
Create Date: 2026-11-18 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = '0012_planning'
down_revision = '0011_auth_user_fields'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}

SCHEDULE_COLUMNS = ('phase_id', 'feature_id', 'estimate_days', 'steps', 'planned_start', 'planned_end')


def _schedule_columns():
    return [
        sa.Column('phase_id', sa.String(36), nullable=True),
        sa.Column('feature_id', sa.String(36), nullable=True),
        sa.Column('estimate_days', sa.Float(), nullable=True),
        sa.Column('steps', sa.Text(), nullable=True),
        sa.Column('planned_start', sa.Date(), nullable=True),
        sa.Column('planned_end', sa.Date(), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        'project_plans',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('draft_id', sa.String(36), nullable=True),
        sa.Column('brief', sa.Text(), nullable=True),
        sa.Column('brief_status', sa.String(12), nullable=True),
        sa.Column('brief_engine', sa.Text(), nullable=True),
        sa.Column('start_date', sa.Date(), nullable=True),
        sa.Column('deadline', sa.Date(), nullable=True),
        sa.Column('working_days', sa.String(7), nullable=True),
        sa.Column('hours_per_day', sa.Float(), nullable=True),
        sa.Column('holidays', sa.Text(), nullable=True),
        sa.Column('timeline_source', sa.String(12), nullable=True),
        sa.Column('timeline_confirmed', sa.Boolean(), server_default='0', nullable=False),
        sa.Column('cloud_allowed', sa.Boolean(), server_default='1', nullable=False),
        sa.Column('features_engine', sa.Text(), nullable=True),
        sa.Column('coverage_notes', sa.Text(), nullable=True),
        sa.Column('schedule', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_project_plans_project_id', 'project_plans', ['project_id'])
    op.create_index('ix_project_plans_draft_id', 'project_plans', ['draft_id'])

    op.create_table(
        'plan_phases',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('project_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('project_id', sa.String(36), nullable=True),
        sa.Column('ordinal', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('goal', sa.Text(), nullable=True),
        sa.Column('duration_days', sa.Integer(), nullable=True),
        sa.Column('start_date', sa.Date(), nullable=True),
        sa.Column('end_date', sa.Date(), nullable=True),
        sa.Column('fixed_dates', sa.Boolean(), server_default='0', nullable=False),
        sa.Column('source', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_plan_phases_plan_id', 'plan_phases', ['plan_id'])
    op.create_index('ix_plan_phases_project_id', 'plan_phases', ['project_id'])

    op.create_table(
        'features',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('plan_id', sa.String(36), sa.ForeignKey('project_plans.id', ondelete='CASCADE'), nullable=False),
        sa.Column('phase_id', sa.String(36), sa.ForeignKey('plan_phases.id', ondelete='SET NULL'), nullable=True),
        sa.Column('project_id', sa.String(36), nullable=True),
        sa.Column('key', sa.String(20), nullable=False),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('user_value', sa.Text(), nullable=True),
        sa.Column('priority', sa.String(8), nullable=True),
        sa.Column('quality_notes', sa.Text(), nullable=True),
        sa.Column('sources', sa.Text(), nullable=True),
        sa.Column('depends_on', sa.Text(), nullable=True),
        sa.Column('status', sa.String(12), nullable=True),
        sa.Column('task_status', sa.String(12), nullable=True),
        sa.Column('task_error', sa.Text(), nullable=True),
        sa.Column('ordinal', sa.Integer(), nullable=True),
        sa.Column('decision_id', sa.String(36), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_features_plan_id', 'features', ['plan_id'])
    op.create_index('ix_features_project_id', 'features', ['project_id'])

    for table in ('tasks', 'task_proposals'):
        with op.batch_alter_table(table, naming_convention=NAMING_CONVENTION) as batch_op:
            for column in _schedule_columns():
                batch_op.add_column(column)


def downgrade() -> None:
    for table in ('task_proposals', 'tasks'):
        with op.batch_alter_table(table, naming_convention=NAMING_CONVENTION) as batch_op:
            for column in reversed(SCHEDULE_COLUMNS):
                batch_op.drop_column(column)
    op.drop_table('features')
    op.drop_table('plan_phases')
    op.drop_table('project_plans')
