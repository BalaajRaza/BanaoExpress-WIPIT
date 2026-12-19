"""baseline schema

Reproduces EXACTLY the schema that pre-Alembic WIPIT installs have:
the ORM models as of the last pre-Alembic release, plus the columns that the
legacy PRAGMA patch in database.py added at runtime
(tasks.project_id / blocked_by / blocks, reconciliations.stage1_score /
evidence_json, projects.settings_json).

Legacy databases are patched to this shape by `app.database._patch_legacy_schema`
and then stamped with this revision, so this file must never diverge from it.

Revision ID: 0001_baseline
Revises:
Create Date: 2026-11-16 23:09:00.000000

"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0001_baseline'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'repositories',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('local_path', sa.String(length=1024), nullable=False, unique=True),
        sa.Column('default_branch', sa.String(length=100)),
        sa.Column('last_processed_sha', sa.String(length=40), nullable=True),
        sa.Column('is_active', sa.Boolean()),
        sa.Column('created_at', sa.DateTime()),
        sa.Column('updated_at', sa.DateTime()),
    )

    op.create_table(
        'projects',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('archetype', sa.String(length=50)),
        sa.Column('repo_id', sa.String(length=36), sa.ForeignKey('repositories.id', ondelete='SET NULL'), nullable=True),
        sa.Column('default_branch', sa.String(length=100)),
        sa.Column('settings_json', sa.Text()),
        sa.Column('created_at', sa.DateTime()),
        sa.Column('updated_at', sa.DateTime()),
    )

    op.create_table(
        'users',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('email', sa.String(length=255), nullable=False, unique=True),
        sa.Column('role', sa.String(length=50), nullable=False),
        sa.Column('git_usernames', sa.Text()),
        sa.Column('is_active', sa.Boolean()),
        sa.Column('created_at', sa.DateTime()),
    )

    op.create_table(
        'tasks',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('repo_id', sa.String(length=36), sa.ForeignKey('repositories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('title', sa.String(length=500), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('acceptance_criteria', sa.Text()),
        sa.Column('status', sa.String(length=50)),
        sa.Column('assigned_to', sa.String(length=36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('priority', sa.String(length=50)),
        sa.Column('sort_order', sa.Integer()),
        sa.Column('blocked_by', sa.Text()),
        sa.Column('blocks', sa.Text()),
        sa.Column('embedding', sa.LargeBinary(), nullable=True),
        sa.Column('created_at', sa.DateTime()),
        sa.Column('updated_at', sa.DateTime()),
    )
    op.create_index('idx_tasks_repo_status', 'tasks', ['repo_id', 'status'])
    op.create_index('idx_tasks_project_status', 'tasks', ['project_id', 'status'])
    op.create_index('idx_tasks_assigned', 'tasks', ['assigned_to'])

    op.create_table(
        'commits',
        sa.Column('sha', sa.String(length=40), primary_key=True),
        sa.Column('repo_id', sa.String(length=36), sa.ForeignKey('repositories.id', ondelete='CASCADE'), nullable=False),
        sa.Column('author_name', sa.String(length=255), nullable=False),
        sa.Column('author_email', sa.String(length=255), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('branch', sa.String(length=100), nullable=False),
        sa.Column('committed_at', sa.DateTime(), nullable=False),
        sa.Column('diff_summary', sa.Text(), nullable=True),
        sa.Column('technical_tags', sa.Text()),
        sa.Column('scope', sa.String(length=50), nullable=True),
        sa.Column('progress_indicator', sa.String(length=50), nullable=True),
        sa.Column('processing_status', sa.String(length=50)),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('processed_at', sa.DateTime(), nullable=True),
    )
    op.create_index('idx_commits_repo', 'commits', ['repo_id'])
    op.create_index('idx_commits_author', 'commits', ['author_email'])
    op.create_index('idx_commits_processing', 'commits', ['processing_status'])

    op.create_table(
        'reconciliations',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('task_id', sa.String(length=36), sa.ForeignKey('tasks.id', ondelete='CASCADE'), nullable=False),
        sa.Column('commit_sha', sa.String(length=40), sa.ForeignKey('commits.sha', ondelete='CASCADE'), nullable=False),
        sa.Column('previous_status', sa.String(length=50), nullable=False),
        sa.Column('new_status', sa.String(length=50), nullable=False),
        sa.Column('confidence_score', sa.Float(), nullable=False),
        sa.Column('reasoning', sa.Text(), nullable=False),
        sa.Column('stage1_score', sa.Float()),
        sa.Column('evidence_json', sa.Text()),
        sa.Column('is_auto_applied', sa.Boolean()),
        sa.Column('is_approved', sa.Boolean(), nullable=True),
        sa.Column('reviewed_by', sa.String(length=36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('review_comment', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime()),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('task_id', 'commit_sha', name='uq_task_commit'),
    )
    op.create_index('idx_reconciliations_pending', 'reconciliations', ['is_approved'])


def downgrade() -> None:
    op.drop_table('reconciliations')
    op.drop_table('commits')
    op.drop_table('tasks')
    op.drop_table('users')
    op.drop_table('projects')
    op.drop_table('repositories')
