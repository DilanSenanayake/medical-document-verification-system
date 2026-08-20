"""Resize reference_chunks.embedding to 384-d (FastEmbed bge-small)

Revision ID: 0002
Revises: 0001
Create Date: 2026-08-20
"""
from typing import Sequence, Union

from alembic import op

revision: str = "0002"
down_revision: Union[str, None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drop existing vectors (incompatible dimension) then alter type
    op.execute("UPDATE reference_chunks SET embedding = NULL")
    op.execute("ALTER TABLE reference_chunks ALTER COLUMN embedding TYPE vector(384)")


def downgrade() -> None:
    op.execute("UPDATE reference_chunks SET embedding = NULL")
    op.execute("ALTER TABLE reference_chunks ALTER COLUMN embedding TYPE vector(1536)")
