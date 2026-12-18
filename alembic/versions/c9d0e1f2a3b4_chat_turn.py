"""Persist idempotent message responses."""

import sqlalchemy as sa

from alembic import op

revision = "c9d0e1f2a3b4"
down_revision = "b8c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "chat_turn",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("session_id", sa.Uuid, sa.ForeignKey("chat_session.id"), nullable=False),
        sa.Column("client_message_id", sa.String(64), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("response", sa.JSON, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "client_message_id"),
    )
    op.create_index("ix_chat_turn_session_id", "chat_turn", ["session_id"])


def downgrade():
    op.drop_index("ix_chat_turn_session_id", table_name="chat_turn")
    op.drop_table("chat_turn")
