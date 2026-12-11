"""Add support tickets needed for post-acceptance cancellation."""

import sqlalchemy as sa

from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "support_ticket",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id", sa.Uuid(), sa.ForeignKey("chat_session.id"), nullable=False
        ),
        sa.Column("order_id", sa.Integer(), sa.ForeignKey("customer_order.id")),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_support_ticket_session_id", "support_ticket", ["session_id"])
    op.create_index("ix_support_ticket_order_id", "support_ticket", ["order_id"])


def downgrade() -> None:
    op.drop_index("ix_support_ticket_order_id", table_name="support_ticket")
    op.drop_index("ix_support_ticket_session_id", table_name="support_ticket")
    op.drop_table("support_ticket")
