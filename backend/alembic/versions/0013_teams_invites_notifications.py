"""teams, invitations, notifications; project owner; draft owner

Revision ID: 0013_teams_invites
Revises: 0012_planning
Create Date: 2026-11-22 10:00:00.000000

Existing projects get their members copied into one team per role, and their first PM (if any) as owner.
"""
import uuid
from datetime import datetime, timezone

from alembic import op
import sqlalchemy as sa

revision = '0013_teams_invites'
down_revision = '0012_planning'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}
TEAM_NAMES = {"PM": "PM / PO", "BACKEND": "Backend", "FRONTEND": "Frontend", "FULLSTACK": "Full-stack",
              "DEVOPS": "DevOps", "QA": "Testing", "DESIGN": "Design"}


def upgrade() -> None:
    with op.batch_alter_table('projects', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('owner_id', sa.String(36), nullable=True))
    with op.batch_alter_table('project_drafts', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('created_by', sa.String(36), nullable=True))

    op.create_table(
        'teams',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(120), nullable=False),
        sa.Column('role', sa.String(20), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_teams_project_id', 'teams', ['project_id'])
    op.create_table(
        'team_members',
        sa.Column('team_id', sa.String(36), sa.ForeignKey('teams.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('added_by', sa.String(36), nullable=True),
        sa.Column('joined_at', sa.DateTime(), nullable=True),
    )
    op.create_table(
        'invitations',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=False),
        sa.Column('team_id', sa.String(36), sa.ForeignKey('teams.id', ondelete='CASCADE'), nullable=False),
        sa.Column('invitee_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('invited_by', sa.String(36), sa.ForeignKey('users.id', ondelete='SET NULL'), nullable=True),
        sa.Column('message', sa.Text(), nullable=True),
        sa.Column('status', sa.String(12), nullable=True),
        sa.Column('preferred_team_id', sa.String(36), nullable=True),
        sa.Column('response_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('responded_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_invitations_project_id', 'invitations', ['project_id'])
    op.create_index('ix_invitations_invitee_id', 'invitations', ['invitee_id'])
    op.create_table(
        'notifications',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('kind', sa.String(32), nullable=False),
        sa.Column('title', sa.String(300), nullable=False),
        sa.Column('body', sa.Text(), nullable=True),
        sa.Column('project_id', sa.String(36), nullable=True),
        sa.Column('data', sa.Text(), nullable=True),
        sa.Column('dedupe_key', sa.String(200), nullable=True),
        sa.Column('read_at', sa.DateTime(), nullable=True),
        sa.Column('resolved', sa.Boolean(), server_default='0', nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.UniqueConstraint('user_id', 'dedupe_key', name='uq_notifications_user_dedupe'),
    )
    op.create_index('ix_notifications_user_created', 'notifications', ['user_id', 'created_at'])

    # Existing projects: one team per role from current members; the first PM becomes the owner.
    conn = op.get_bind()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    projects = conn.execute(sa.text("SELECT id FROM projects")).fetchall()
    for (project_id,) in projects:
        members = conn.execute(sa.text(
            "SELECT user_id, project_role FROM project_members WHERE project_id = :p"), {"p": project_id}).fetchall()
        teams = {}
        for user_id, role in members:
            role = (role or "FULLSTACK").upper()
            role = role if role in TEAM_NAMES else "FULLSTACK"
            if role not in teams:
                teams[role] = str(uuid.uuid4())
                conn.execute(sa.text(
                    "INSERT INTO teams (id, project_id, name, role, created_at) VALUES (:id, :p, :n, :r, :t)"),
                    {"id": teams[role], "p": project_id, "n": TEAM_NAMES[role], "r": role, "t": now})
            conn.execute(sa.text(
                "INSERT OR IGNORE INTO team_members (team_id, user_id, joined_at) VALUES (:team, :u, :t)"),
                {"team": teams[role], "u": user_id, "t": now})
        if "PM" not in teams:
            conn.execute(sa.text(
                "INSERT INTO teams (id, project_id, name, role, created_at) VALUES (:id, :p, :n, 'PM', :t)"),
                {"id": str(uuid.uuid4()), "p": project_id, "n": TEAM_NAMES["PM"], "t": now})
        # Owner: the first PM member; otherwise the first person who signed up on this install (projects created
        # before sign-in existed had no creator recorded, and an ownerless project would be invisible to everyone).
        pm = next((u for u, r in members if (r or "").upper() == "PM"), None)
        if not pm:
            first = conn.execute(sa.text(
                "SELECT id FROM users WHERE hashed_password IS NOT NULL ORDER BY created_at LIMIT 1")).first()
            pm = first[0] if first else None
        if pm:
            conn.execute(sa.text("UPDATE projects SET owner_id = :u WHERE id = :p"), {"u": pm, "p": project_id})
            pm_team = conn.execute(sa.text(
                "SELECT id FROM teams WHERE project_id = :p AND role = 'PM'"), {"p": project_id}).first()
            conn.execute(sa.text(
                "INSERT OR IGNORE INTO team_members (team_id, user_id, joined_at) VALUES (:team, :u, :t)"),
                {"team": pm_team[0], "u": pm, "t": now})
            conn.execute(sa.text(
                "INSERT OR IGNORE INTO project_members (project_id, user_id, project_role, allocation_pct, joined_at) "
                "VALUES (:p, :u, 'PM', 100, :t)"), {"p": project_id, "u": pm, "t": now})


def downgrade() -> None:
    op.drop_table('notifications')
    op.drop_table('invitations')
    op.drop_table('team_members')
    op.drop_table('teams')
    with op.batch_alter_table('project_drafts', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('created_by')
    with op.batch_alter_table('projects', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('owner_id')
