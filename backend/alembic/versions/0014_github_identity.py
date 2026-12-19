"""GitHub accounts, identity sources, repository remote url, ignored authors

Revision ID: 0014_github_identity
Revises: 0013_teams_invites
Create Date: 2026-11-22 15:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = '0014_github_identity'
down_revision = '0013_teams_invites'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


def upgrade() -> None:
    with op.batch_alter_table('git_identities', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('source', sa.String(20), nullable=True, server_default='AUTO'))
    with op.batch_alter_table('repositories', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('remote_url', sa.String(1024), nullable=True))
    op.create_table(
        'github_accounts',
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('github_id', sa.String(20), nullable=False, unique=True),
        sa.Column('login', sa.String(100), nullable=False, unique=True),
        sa.Column('name', sa.String(255), nullable=True),
        sa.Column('avatar_url', sa.String(500), nullable=True),
        sa.Column('connected_at', sa.DateTime(), nullable=True),
    )
    op.create_table(
        'ignored_authors',
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('email', sa.String(255), primary_key=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('ignored_authors')
    op.drop_table('github_accounts')
    with op.batch_alter_table('repositories', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('remote_url')
    with op.batch_alter_table('git_identities', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('source')
