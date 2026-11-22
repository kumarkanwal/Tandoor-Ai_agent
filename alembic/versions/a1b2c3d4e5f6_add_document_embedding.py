"""add document embedding vector column

Revision ID: a1b2c3d4e5f6
Revises: 6ff07e4d3a35
Create Date: 2026-11-22
"""

from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector

from alembic import op

revision: str = "a1b2c3d4e5f6"
down_revision: str | None = "6ff07e4d3a35"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.add_column(
        "restaurant_document",
        sa.Column("embedding", Vector(1024), nullable=True),
    )
    op.execute(
        "CREATE INDEX ix_restaurant_document_embedding "
        "ON restaurant_document USING hnsw (embedding vector_cosine_ops)"
    )


def downgrade() -> None:
    op.drop_index("ix_restaurant_document_embedding", table_name="restaurant_document")
    op.drop_column("restaurant_document", "embedding")
