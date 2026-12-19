"""requirements, open questions, task proposals, requirement-task links, task/project keys (improve02 §6)

Revision ID: 0009_requirements
Revises: 0008_documents
Create Date: 2026-11-17 18:00:00.000000

"""
import re

from alembic import op
import sqlalchemy as sa

revision = '0009_requirements'
down_revision = '0008_documents'
branch_labels = None
depends_on = None

NAMING_CONVENTION = {
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
}


def _project_key(name: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", name or "")
    if not words:
        return "WIP"
    key = "".join(w[0] for w in words[:4]).upper() if len(words) > 1 else words[0][:4].upper()
    return key if len(key) >= 2 else (words[0][:3].upper() or "WIP")


def upgrade() -> None:
    op.create_table(
        'requirements',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('draft_id', sa.String(36), nullable=True),
        sa.Column('key', sa.String(20), nullable=False),
        sa.Column('statement', sa.Text(), nullable=False),
        sa.Column('kind', sa.String(20), nullable=True),
        sa.Column('priority_hint', sa.String(12), nullable=True),
        sa.Column('module', sa.String(120), nullable=True),
        sa.Column('status', sa.String(12), nullable=True),
        sa.Column('merged_into_id', sa.String(36), nullable=True),
        sa.Column('document_id', sa.String(36), sa.ForeignKey('documents.id', ondelete='SET NULL'), nullable=True),
        sa.Column('section_id', sa.String(36), nullable=True),
        sa.Column('quote', sa.Text(), nullable=True),
        sa.Column('verification', sa.String(16), nullable=True),
        sa.Column('verification_ratio', sa.Float(), nullable=True),
        sa.Column('matched_span', sa.Text(), nullable=True),
        sa.Column('source_role', sa.String(16), nullable=True),
        sa.Column('extra_citations', sa.Text(), nullable=True),
        sa.Column('decision_id', sa.String(36), sa.ForeignKey('ai_decisions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_requirements_project', 'requirements', ['project_id'])
    op.create_index('ix_requirements_draft', 'requirements', ['draft_id'])

    op.create_table(
        'open_questions',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('draft_id', sa.String(36), nullable=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('why_it_matters', sa.Text(), nullable=True),
        sa.Column('severity', sa.String(12), nullable=True),
        sa.Column('status', sa.String(12), nullable=True),
        sa.Column('answer', sa.Text(), nullable=True),
        sa.Column('related_requirement_ids', sa.Text(), nullable=True),
        sa.Column('document_id', sa.String(36), nullable=True),
        sa.Column('section_id', sa.String(36), nullable=True),
        sa.Column('decision_id', sa.String(36), sa.ForeignKey('ai_decisions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_open_questions_project', 'open_questions', ['project_id'])
    op.create_index('ix_open_questions_draft', 'open_questions', ['draft_id'])

    op.create_table(
        'task_proposals',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('project_id', sa.String(36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('draft_id', sa.String(36), nullable=True),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('module', sa.String(120), nullable=True),
        sa.Column('requirement_keys', sa.Text(), nullable=True),
        sa.Column('acceptance_criteria', sa.Text(), nullable=True),
        sa.Column('skill_tags', sa.Text(), nullable=True),
        sa.Column('expected_paths', sa.Text(), nullable=True),
        sa.Column('size', sa.String(2), nullable=True),
        sa.Column('priority', sa.String(12), nullable=True),
        sa.Column('target_role', sa.String(20), nullable=True),
        sa.Column('depends_on', sa.Text(), nullable=True),
        sa.Column('split_rationale', sa.Text(), nullable=True),
        sa.Column('issues', sa.Text(), nullable=True),
        sa.Column('pm_added', sa.Boolean(), nullable=True),
        sa.Column('source', sa.String(16), nullable=True),
        sa.Column('assignee_ref', sa.String(255), nullable=True),
        sa.Column('assignee_name', sa.String(255), nullable=True),
        sa.Column('assignment_decision_id', sa.String(36), nullable=True),
        sa.Column('decision_id', sa.String(36), sa.ForeignKey('ai_decisions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('status', sa.String(12), nullable=True),
        sa.Column('task_id', sa.String(36), nullable=True),
        sa.Column('ordinal', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_task_proposals_project', 'task_proposals', ['project_id'])
    op.create_index('ix_task_proposals_draft', 'task_proposals', ['draft_id'])

    op.create_table(
        'requirement_task_links',
        sa.Column('requirement_id', sa.String(36), sa.ForeignKey('requirements.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('task_id', sa.String(36), sa.ForeignKey('tasks.id', ondelete='CASCADE'), primary_key=True),
    )

    with op.batch_alter_table('projects', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('key', sa.String(10), nullable=True))
    with op.batch_alter_table('tasks', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.add_column(sa.Column('key', sa.String(20), nullable=True))

    # Backfill project keys and task keys (<PROJECTKEY>-<n>, in creation order).
    conn = op.get_bind()
    for project_id, name in conn.execute(sa.text("SELECT id, name FROM projects")).fetchall():
        key = _project_key(name)
        conn.execute(sa.text("UPDATE projects SET key = :k WHERE id = :id"), {"k": key, "id": project_id})
        tasks = conn.execute(
            sa.text("SELECT id FROM tasks WHERE project_id = :p ORDER BY created_at, id"), {"p": project_id}
        ).fetchall()
        for n, (task_id,) in enumerate(tasks, start=1):
            conn.execute(sa.text("UPDATE tasks SET key = :k WHERE id = :id"), {"k": f"{key}-{n}", "id": task_id})


def downgrade() -> None:
    with op.batch_alter_table('tasks', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('key')
    with op.batch_alter_table('projects', naming_convention=NAMING_CONVENTION) as batch_op:
        batch_op.drop_column('key')
    op.drop_table('requirement_task_links')
    op.drop_table('task_proposals')
    op.drop_table('open_questions')
    op.drop_table('requirements')
