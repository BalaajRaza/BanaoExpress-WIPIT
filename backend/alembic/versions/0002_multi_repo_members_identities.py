"""multi repo, project members, git identities, activity log

Revision ID: 0002_multi_repo_members_identities
Revises: 0001_baseline
Create Date: 2026-11-16 23:10:00.000000

"""
import json
import uuid
from datetime import datetime, timezone
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = '0002_multi_repo_members_identities'
down_revision = '0001_baseline'
branch_labels = None
depends_on = None

# Legacy tables were created without constraint names; batch mode needs names to rebuild them.
NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


def upgrade() -> None:
    # 1. Create project_repositories table
    op.create_table(
        'project_repositories',
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('repo_id', sa.String(length=36), sa.ForeignKey('repositories.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('is_primary', sa.Boolean(), default=True),
        sa.Column('tracked_branches', sa.Text(), default='[]'),
        sa.Column('hook_installed', sa.Boolean(), default=False),
        sa.Column('hook_verified_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )

    # 2. Create git_identities table
    op.create_table(
        'git_identities',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('identity_type', sa.String(length=20), nullable=False),
        sa.Column('identity_value', sa.String(length=255), nullable=False),
        sa.Column('is_primary', sa.Boolean(), default=False),
        sa.UniqueConstraint('identity_type', 'identity_value', name='uq_git_identity'),
    )

    # 3. Create project_members table
    op.create_table(
        'project_members',
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('project_role', sa.String(length=50), default='FULLSTACK'),
        sa.Column('allocation_pct', sa.Integer(), default=100),
        sa.Column('capacity_pts_per_week', sa.Integer(), nullable=True),
        sa.Column('joined_at', sa.DateTime(), nullable=True),
    )

    # 4. Create activity_log table
    op.create_table(
        'activity_log',
        sa.Column('event_id', sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('event_type', sa.String(length=50), nullable=False),
        sa.Column('entity_type', sa.String(length=30), nullable=False),
        sa.Column('entity_id', sa.String(length=64), nullable=False),
        sa.Column('actor', sa.String(length=50), default='SYSTEM'),
        sa.Column('data', sa.Text(), default='{}'),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_activity_log_project_id', 'activity_log', ['project_id'])
    op.create_index('ix_activity_log_created_at', 'activity_log', ['created_at'])

    # 5. Add author_user_id to commits table in batch mode
    # (SQLite batch mode requires every constraint to be named.)
    with op.batch_alter_table('commits', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('author_user_id', sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            'fk_commits_author_user_id_users', 'users', ['author_user_id'], ['id'], ondelete='SET NULL'
        )

    # 6. Alter tasks table in batch mode to make repo_id nullable
    with op.batch_alter_table('tasks', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.alter_column('repo_id', existing_type=sa.String(length=36), nullable=True)

    # 7. Data backfills
    conn = op.get_bind()

    # Backfill project_repositories from existing projects.repo_id
    projects = conn.execute(sa.text("SELECT id, repo_id, default_branch FROM projects WHERE repo_id IS NOT NULL")).fetchall()
    now_str = datetime.now(timezone.utc).isoformat()
    for p_id, r_id, def_br in projects:
        branches_json = json.dumps([def_br or "main"])
        conn.execute(
            sa.text("""
                INSERT OR IGNORE INTO project_repositories (project_id, repo_id, is_primary, tracked_branches, hook_installed, created_at)
                VALUES (:pid, :rid, 1, :tb, 1, :cat)
            """),
            {"pid": p_id, "rid": r_id, "tb": branches_json, "cat": now_str}
        )

    # Backfill git_identities from existing users (email + git_usernames)
    users = conn.execute(sa.text("SELECT id, name, email, role, git_usernames FROM users")).fetchall()
    for u_id, u_name, u_email, u_role, u_git in users:
        if u_email:
            conn.execute(
                sa.text("""
                    INSERT OR IGNORE INTO git_identities (id, user_id, identity_type, identity_value, is_primary)
                    VALUES (:id, :uid, 'EMAIL', :val, 1)
                """),
                {"id": str(uuid.uuid4()), "uid": u_id, "val": u_email.strip().lower()}
            )
        if u_name:
            conn.execute(
                sa.text("""
                    INSERT OR IGNORE INTO git_identities (id, user_id, identity_type, identity_value, is_primary)
                    VALUES (:id, :uid, 'NAME', :val, 0)
                """),
                {"id": str(uuid.uuid4()), "uid": u_id, "val": u_name.strip().lower()}
            )
        if u_git:
            try:
                aliases = json.loads(u_git) if isinstance(u_git, str) else u_git
                if isinstance(aliases, list):
                    for alias in aliases:
                        if alias and alias.strip():
                            conn.execute(
                                sa.text("""
                                    INSERT OR IGNORE INTO git_identities (id, user_id, identity_type, identity_value, is_primary)
                                    VALUES (:id, :uid, 'USERNAME', :val, 0)
                                """),
                                {"id": str(uuid.uuid4()), "uid": u_id, "val": alias.strip().lower()}
                            )
            except Exception:
                pass

    # Backfill project_members: every existing user is assigned to every existing project
    all_projs = conn.execute(sa.text("SELECT id FROM projects")).fetchall()
    for (p_id,) in all_projs:
        for u_id, u_name, u_email, u_role, u_git in users:
            conn.execute(
                sa.text("""
                    INSERT OR IGNORE INTO project_members (project_id, user_id, project_role, allocation_pct, capacity_pts_per_week, joined_at)
                    VALUES (:pid, :uid, :role, 100, 10, :jat)
                """),
                {"pid": p_id, "uid": u_id, "role": u_role or "FULLSTACK", "jat": now_str}
            )

    # Backfill orphan tasks to the project linked to their repo, or first project
    if all_projs:
        fallback_proj_id = all_projs[0][0]
        orphan_tasks = conn.execute(sa.text("SELECT id, repo_id FROM tasks WHERE project_id IS NULL")).fetchall()
        for t_id, r_id in orphan_tasks:
            target_pid = fallback_proj_id
            if r_id:
                matched_p = conn.execute(sa.text("SELECT project_id FROM project_repositories WHERE repo_id = :rid"), {"rid": r_id}).fetchone()
                if matched_p:
                    target_pid = matched_p[0]
            conn.execute(sa.text("UPDATE tasks SET project_id = :pid WHERE id = :tid"), {"pid": target_pid, "tid": t_id})


def downgrade() -> None:
    with op.batch_alter_table('commits') as batch_op:
        batch_op.drop_column('author_user_id')

    op.drop_table('activity_log')
    op.drop_table('project_members')
    op.drop_table('git_identities')
    op.drop_table('project_repositories')
