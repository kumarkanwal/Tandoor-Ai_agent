"""Preserve requested dishes while order details are collected."""

import sqlalchemy as sa

from alembic import op

revision = "d0e1f2a3b4c5"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("chat_session", sa.Column("pending_items", sa.JSON, nullable=False, server_default=sa.text("'[]'::json")))


def downgrade():
    op.drop_column("chat_session", "pending_items")
