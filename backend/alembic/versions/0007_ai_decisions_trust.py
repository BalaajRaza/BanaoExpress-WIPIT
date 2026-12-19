"""AI decisions (explainability records) and per-project trust levels

- ai_decisions table (improve02 §4.1)
- reconciliations.decision_id
- Existing projects get trust_level=ASSISTED (closest to their previous autonomous behaviour
  that still requires approval for DONE). New projects default to SHADOW in application code.

Revision ID: 0007_ai_decisions_trust
Revises: 0006_schema_repair
Create Date: 2026-11-17 14:00:00.000000

"""
import json

from alembic import op
import sqlalchemy as sa

revision = '0007_ai_decisions_trust'
down_revision = '0006_schema_repair'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


def upgrade() -> None:
    op.create_table(
        'ai_decisions',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('draft_id', sa.String(length=36), nullable=True),
        sa.Column('kind', sa.String(length=40), nullable=False),
        sa.Column('subject_type', sa.String(length=30), nullable=True),
        sa.Column('subject_id', sa.String(length=64), nullable=True),
        sa.Column('inputs', sa.Text(), nullable=True),
        sa.Column('sources', sa.Text(), nullable=True),
        sa.Column('signals', sa.Text(), nullable=True),
        sa.Column('output', sa.Text(), nullable=True),
        sa.Column('alternatives', sa.Text(), nullable=True),
        sa.Column('confidence', sa.Float(), nullable=True),
        sa.Column('confidence_method', sa.String(length=40), nullable=True),
        sa.Column('calibration', sa.Text(), nullable=True),
        sa.Column('engine', sa.String(length=20), nullable=True),
        sa.Column('provider', sa.String(length=60), nullable=True),
        sa.Column('model', sa.String(length=100), nullable=True),
        sa.Column('prompt_id', sa.String(length=60), nullable=True),
        sa.Column('prompt_version', sa.String(length=20), nullable=True),
        sa.Column('data_egress', sa.Boolean(), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=True),
        sa.Column('human_actor', sa.String(length=36), nullable=True),
        sa.Column('human_note', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('resolved_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_ai_decisions_project_kind', 'ai_decisions', ['project_id', 'kind'])
    op.create_index('ix_ai_decisions_subject', 'ai_decisions', ['subject_type', 'subject_id'])
    op.create_index('ix_ai_decisions_status', 'ai_decisions', ['status'])
    op.create_index('ix_ai_decisions_draft', 'ai_decisions', ['draft_id'])
    op.create_index('ix_ai_decisions_created', 'ai_decisions', ['created_at'])

    with op.batch_alter_table('reconciliations', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('decision_id', sa.String(length=36), nullable=True))
        batch_op.create_foreign_key(
            'fk_reconciliations_decision_id_ai_decisions', 'ai_decisions', ['decision_id'], ['id'], ondelete='SET NULL'
        )

    # Existing projects -> ASSISTED (unless they already chose a level).
    conn = op.get_bind()
    for project_id, settings_json in conn.execute(sa.text("SELECT id, settings_json FROM projects")).fetchall():
        try:
            settings = json.loads(settings_json) if settings_json else {}
            if not isinstance(settings, dict):
                settings = {}
        except (TypeError, ValueError):
            settings = {}
        if "trust_level" not in settings:
            settings["trust_level"] = "ASSISTED"
            conn.execute(
                sa.text("UPDATE projects SET settings_json = :s WHERE id = :id"),
                {"s": json.dumps(settings), "id": project_id},
            )


def downgrade() -> None:
    with op.batch_alter_table('reconciliations', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_constraint('fk_reconciliations_decision_id_ai_decisions', type_='foreignkey')
        batch_op.drop_column('decision_id')
    op.drop_table('ai_decisions')
