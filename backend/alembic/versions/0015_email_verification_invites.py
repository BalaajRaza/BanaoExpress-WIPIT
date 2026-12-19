"""email verification codes; invitations by email for people without an account

Revision ID: 0015_email_verify_invites
Revises: 0014_github_identity
Create Date: 2026-12-03 04:00:00.000000
"""
from alembic import op
import sqlalchemy as sa

revision = '0015_email_verify_invites'
down_revision = '0014_github_identity'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


def upgrade() -> None:
    # Everyone who already has an account is treated as verified; only new sign-ups wait for a code.
    with op.batch_alter_table('users', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('email_verified', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table(
        'email_codes',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('user_id', sa.String(36), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('purpose', sa.String(20), nullable=False, server_default='SIGNUP'),
        sa.Column('code_hash', sa.String(128), nullable=False),
        sa.Column('attempts', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('expires_at', sa.DateTime(), nullable=False),
        sa.Column('consumed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_email_codes_user_id', 'email_codes', ['user_id'])
    with op.batch_alter_table('invitations', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.alter_column('invitee_id', existing_type=sa.String(36), nullable=True)
        batch_op.add_column(sa.Column('invitee_email', sa.String(255), nullable=True))
        batch_op.create_index('ix_invitations_invitee_email', ['invitee_email'])


def downgrade() -> None:
    op.execute("DELETE FROM invitations WHERE invitee_id IS NULL")
    with op.batch_alter_table('invitations', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_index('ix_invitations_invitee_email')
        batch_op.drop_column('invitee_email')
        batch_op.alter_column('invitee_id', existing_type=sa.String(36), nullable=False)
    op.drop_index('ix_email_codes_user_id', table_name='email_codes')
    op.drop_table('email_codes')
    with op.batch_alter_table('users', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('email_verified')
