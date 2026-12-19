"""documents and document sections (ingestion guardrails, improve02 §5)

Revision ID: 0008_documents
Revises: 0007_ai_decisions_trust
Create Date: 2026-11-17 16:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = '0008_documents'
down_revision = '0007_ai_decisions_trust'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'documents',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('project_id', sa.String(length=36), sa.ForeignKey('projects.id', ondelete='CASCADE'), nullable=True),
        sa.Column('draft_id', sa.String(length=36), nullable=True),
        sa.Column('filename', sa.String(length=255), nullable=True),
        sa.Column('source_kind', sa.String(length=20), nullable=True),
        sa.Column('mime_detected', sa.String(length=120), nullable=True),
        sa.Column('detected_label', sa.String(length=120), nullable=True),
        sa.Column('size_bytes', sa.Integer(), nullable=True),
        sa.Column('sha256', sa.String(length=64), nullable=True),
        sa.Column('status', sa.String(length=30), nullable=True),
        sa.Column('classification', sa.String(length=20), nullable=True),
        sa.Column('category', sa.String(length=30), nullable=True),
        sa.Column('use_as', sa.String(length=20), nullable=True),
        sa.Column('rejection_code', sa.String(length=40), nullable=True),
        sa.Column('rejection_message', sa.Text(), nullable=True),
        sa.Column('stats', sa.Text(), nullable=True),
        sa.Column('injection_flags', sa.Text(), nullable=True),
        sa.Column('decision_id', sa.String(length=36), sa.ForeignKey('ai_decisions.id', ondelete='SET NULL'), nullable=True),
        sa.Column('job_id', sa.String(length=36), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_documents_project', 'documents', ['project_id'])
    op.create_index('ix_documents_draft', 'documents', ['draft_id'])
    op.create_index('ix_documents_sha', 'documents', ['sha256'])

    op.create_table(
        'document_sections',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('document_id', sa.String(length=36), sa.ForeignKey('documents.id', ondelete='CASCADE'), nullable=False),
        sa.Column('ordinal', sa.Integer(), nullable=False),
        sa.Column('heading', sa.String(length=255), nullable=True),
        sa.Column('page_start', sa.Integer(), nullable=True),
        sa.Column('page_end', sa.Integer(), nullable=True),
        sa.Column('text', sa.Text(), nullable=False),
        sa.Column('char_count', sa.Integer(), nullable=True),
        sa.Column('role', sa.String(length=20), nullable=True),
        sa.Column('included', sa.Boolean(), nullable=True),
    )
    op.create_index('ix_document_sections_doc', 'document_sections', ['document_id', 'ordinal'])


def downgrade() -> None:
    op.drop_table('document_sections')
    op.drop_table('documents')
