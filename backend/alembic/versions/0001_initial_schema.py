"""Initial schema — all tables

Revision ID: 0001
Revises:
Create Date: 2026-08-20
"""
from typing import Sequence, Union
import uuid

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

EMBEDDING_DIM = 1536


def upgrade() -> None:
    # Enable pgvector extension
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # users
    op.create_table(
        "users",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # documents
    op.create_table(
        "documents",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.Enum("primary", "reference", name="documentkind"), nullable=False),
        sa.Column("filename", sa.String(512), nullable=False),
        sa.Column("storage_path", sa.String(1024), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("uploaded_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_documents_user_id", "documents", ["user_id"])

    # jobs
    op.create_table(
        "jobs",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("primary_document_id", sa.UUID(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("reference_document_id", sa.UUID(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.Enum("pending", "running", "done", "failed", name="jobstatus"), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_jobs_user_id", "jobs", ["user_id"])

    # job_stages
    op.create_table(
        "job_stages",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("job_id", sa.UUID(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("stage_name", sa.String(100), nullable=False),
        sa.Column("status", sa.Enum("pending", "running", "done", "failed", name="stagestatus"), nullable=False, server_default="pending"),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
    )
    op.create_index("ix_job_stages_job_id", "job_stages", ["job_id"])

    # reference_chunks
    op.create_table(
        "reference_chunks",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("reference_document_id", sa.UUID(), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding", Vector(EMBEDDING_DIM), nullable=True),
        sa.Column("section_label", sa.String(512), nullable=True),
        sa.Column("page_number", sa.Integer(), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=True),
    )
    op.create_index("ix_reference_chunks_doc_id", "reference_chunks", ["reference_document_id"])

    # extracted_entities
    op.create_table(
        "extracted_entities",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("job_id", sa.UUID(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("drug_name", sa.String(255), nullable=False),
        sa.Column("dose", sa.String(100), nullable=True),
        sa.Column("unit", sa.String(50), nullable=True),
        sa.Column("route", sa.String(100), nullable=True),
        sa.Column("frequency", sa.String(100), nullable=True),
        sa.Column("duration", sa.String(100), nullable=True),
        sa.Column("indication", sa.String(512), nullable=True),
        sa.Column("source_page", sa.Integer(), nullable=True),
    )
    op.create_index("ix_extracted_entities_job_id", "extracted_entities", ["job_id"])

    # verifications
    op.create_table(
        "verifications",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("entity_id", sa.UUID(), sa.ForeignKey("extracted_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.Enum("supported", "contradicted", "unsupported", name="verificationstatus"), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("cited_chunk_id", sa.UUID(), sa.ForeignKey("reference_chunks.id", ondelete="SET NULL"), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
    )
    op.create_index("ix_verifications_entity_id", "verifications", ["entity_id"], unique=True)

    # summaries
    op.create_table(
        "summaries",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("job_id", sa.UUID(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("summary_text", sa.Text(), nullable=False),
    )
    op.create_index("ix_summaries_job_id", "summaries", ["job_id"])

    # critical_points
    op.create_table(
        "critical_points",
        sa.Column("id", sa.UUID(), primary_key=True, default=uuid.uuid4),
        sa.Column("job_id", sa.UUID(), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source_excerpt", sa.Text(), nullable=False),
    )
    op.create_index("ix_critical_points_job_id", "critical_points", ["job_id"])


def downgrade() -> None:
    op.drop_table("critical_points")
    op.drop_table("summaries")
    op.drop_table("verifications")
    op.drop_table("extracted_entities")
    op.drop_table("reference_chunks")
    op.drop_table("job_stages")
    op.drop_table("jobs")
    op.drop_table("documents")
    op.drop_table("users")
    op.execute("DROP TYPE IF EXISTS verificationstatus")
    op.execute("DROP TYPE IF EXISTS stagestatus")
    op.execute("DROP TYPE IF EXISTS jobstatus")
    op.execute("DROP TYPE IF EXISTS documentkind")
    op.execute("DROP EXTENSION IF EXISTS vector")
