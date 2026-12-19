"""auth user fields: hashed_password, company_name, onboarding_completed

Revision ID: 0011_auth_user_fields
Revises: 0010_criteria_evidence
Create Date: 2026-11-17 21:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = '0011_auth_user_fields'
down_revision = '0010_criteria_evidence'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


def upgrade() -> None:
    with op.batch_alter_table('users', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('hashed_password', sa.String(255), nullable=True))
        batch_op.add_column(sa.Column('company_name', sa.String(255), nullable=True))
        batch_op.add_column(sa.Column('onboarding_completed', sa.Boolean(), server_default='0', nullable=False))


def downgrade() -> None:
    with op.batch_alter_table('users', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('onboarding_completed')
        batch_op.drop_column('company_name')
        batch_op.drop_column('hashed_password')
