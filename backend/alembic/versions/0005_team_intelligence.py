"""add team intelligence, user profile enrichment, skills, domains, and module ownership

Revision ID: 0005_team_intelligence
Revises: 0004_project_drafts
Create Date: 2026-11-17 01:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0005_team_intelligence'
down_revision = '0004_project_drafts'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 1. Enrich users table with profile fields
    with op.batch_alter_table('users') as batch_op:
        batch_op.add_column(sa.Column('title', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('seniority', sa.String(length=20), nullable=True))
        batch_op.add_column(sa.Column('years_experience', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('timezone', sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column('notes', sa.Text(), nullable=True))

    # 2. Create skills table
    op.create_table(
        'skills',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('name', sa.String(length=100), unique=True, nullable=False),
        sa.Column('category', sa.String(length=50), server_default='LANGUAGE', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )

    # 3. Create user_skills join table
    op.create_table(
        'user_skills',
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('skill_id', sa.String(length=36), sa.ForeignKey('skills.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('proficiency', sa.Integer(), server_default='1', nullable=False),
        sa.Column('source', sa.String(length=20), server_default='MANUAL', nullable=False),
        sa.Column('confirmed', sa.Boolean(), server_default='1', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )

    # 4. Create user_domains table
    op.create_table(
        'user_domains',
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('domain', sa.String(length=100), primary_key=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
    )

    # 5. Create member_module_ownership table
    op.create_table(
        'member_module_ownership',
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('path_prefix', sa.String(length=255), primary_key=True),
        sa.Column('share', sa.Float(), server_default='0.0', nullable=False),
        sa.Column('commits_count', sa.Integer(), server_default='0', nullable=False),
        sa.Column('lines_changed', sa.Integer(), server_default='0', nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
    )
    with op.batch_alter_table('member_module_ownership') as batch_op:
        batch_op.create_index('idx_module_ownership_lookup', ['project_id', 'path_prefix'])


def downgrade() -> None:
    op.drop_table('member_module_ownership')
    op.drop_table('user_domains')
    op.drop_table('user_skills')
    op.drop_table('skills')
    with op.batch_alter_table('users') as batch_op:
        batch_op.drop_column('notes')
        batch_op.drop_column('timezone')
        batch_op.drop_column('years_experience')
        batch_op.drop_column('seniority')
        batch_op.drop_column('title')
