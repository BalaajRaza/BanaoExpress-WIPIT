"""schema repair for partially-migrated databases

Earlier revisions of 0002 crashed on SQLite batch operations (unnamed constraints),
and the old init_db silently fell back to `create_all`. Databases that went through
that path are stamped at head but are missing:
  - commits.author_user_id
  - tasks.repo_id being nullable

This revision is idempotent: it inspects the live schema and only applies what is missing.

Revision ID: 0006_schema_repair
Revises: 0005_team_intelligence
Create Date: 2026-11-17 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = '0006_schema_repair'
down_revision = '0005_team_intelligence'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


def _columns(table: str) -> dict:
    inspector = sa.inspect(op.get_bind())
    return {c["name"]: c for c in inspector.get_columns(table)}


def upgrade() -> None:
    commit_cols = _columns("commits")
    if "author_user_id" not in commit_cols:
        with op.batch_alter_table("commits", naming_convention=NAMING_CONVENTION) as batch_op:
            batch_op.add_column(sa.Column("author_user_id", sa.String(length=36), nullable=True))
            batch_op.create_foreign_key(
                "fk_commits_author_user_id_users", "users", ["author_user_id"], ["id"], ondelete="SET NULL"
            )

    task_cols = _columns("tasks")
    if task_cols.get("repo_id") and not task_cols["repo_id"]["nullable"]:
        with op.batch_alter_table("tasks", naming_convention=NAMING_CONVENTION) as batch_op:
            batch_op.alter_column("repo_id", existing_type=sa.String(length=36), nullable=True)


def downgrade() -> None:
    # Repairs are not reverted: the columns they produce are part of revision 0002's intended schema.
    pass
