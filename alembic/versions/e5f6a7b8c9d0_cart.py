"""Add carts and cart versioning."""

import sqlalchemy as sa

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "chat_session", sa.Column("scheduled_for", sa.DateTime(timezone=True))
    )
    op.add_column(
        "chat_session",
        sa.Column("cart_version", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "chat_session",
        sa.Column(
            "suggestions_offered", sa.JSON(), server_default="{}", nullable=False
        ),
    )
    op.create_table(
        "cart_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id", sa.Uuid(), sa.ForeignKey("chat_session.id"), nullable=False
        ),
        sa.Column(
            "menu_item_id", sa.Integer(), sa.ForeignKey("menu_item.id"), nullable=False
        ),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("note", sa.String()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("session_id", "menu_item_id", name="uq_cart_session_item"),
        sa.CheckConstraint("quantity BETWEEN 1 AND 20", name="ck_cart_quantity"),
    )
    op.create_index("ix_cart_item_session_id", "cart_item", ["session_id"])
    op.create_index("ix_cart_item_menu_item_id", "cart_item", ["menu_item_id"])


def downgrade() -> None:
    op.drop_index("ix_cart_item_menu_item_id", table_name="cart_item")
    op.drop_index("ix_cart_item_session_id", table_name="cart_item")
    op.drop_table("cart_item")
    op.drop_column("chat_session", "suggestions_offered")
    op.drop_column("chat_session", "cart_version")
    op.drop_column("chat_session", "scheduled_for")
