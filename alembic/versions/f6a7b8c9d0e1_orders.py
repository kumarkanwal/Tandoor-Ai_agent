"""Add customer identity and reviewed orders without removing legacy orders."""

import sqlalchemy as sa

from alembic import op

revision = "f6a7b8c9d0e1"
down_revision = "e5f6a7b8c9d0"
branch_labels = None
depends_on = None


def timestamps():
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]


def upgrade() -> None:
    op.create_table(
        "customer",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(13), nullable=False, unique=True),
        *timestamps(),
    )
    op.add_column(
        "chat_session",
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customer.id")),
    )
    op.add_column("chat_session", sa.Column("draft_name", sa.String(120)))
    op.add_column("chat_session", sa.Column("draft_phone", sa.String(13)))
    for name in ("delivery_address", "landmark", "special_instructions"):
        op.add_column("chat_session", sa.Column(name, sa.String()))
    op.add_column("chat_session", sa.Column("review_fingerprint", sa.String(64)))
    op.add_column("chat_session", sa.Column("review_version", sa.Integer()))
    for col in (
        sa.Column("session_id", sa.Uuid(), sa.ForeignKey("chat_session.id")),
        sa.Column("customer_id", sa.Integer(), sa.ForeignKey("customer.id")),
        sa.Column("order_number", sa.String(64)),
        sa.Column("order_type", sa.String(20)),
        sa.Column("party_size", sa.Integer()),
        sa.Column("landmark", sa.String()),
        sa.Column("scheduled_for", sa.DateTime(timezone=True)),
        sa.Column("special_instructions", sa.String()),
        sa.Column("payment_method", sa.String(30)),
        sa.Column("subtotal", sa.Numeric(14, 2)),
        sa.Column("gst_rate", sa.Numeric(8, 5)),
        sa.Column("gst_amount", sa.Numeric(14, 2)),
        sa.Column("delivery_fee", sa.Numeric(14, 2)),
        sa.Column("idempotency_key", sa.String(64)),
        sa.Column("placed_at", sa.DateTime(timezone=True)),
        sa.Column("cancelled_at", sa.DateTime(timezone=True)),
        sa.Column("cancel_reason", sa.String()),
    ):
        op.add_column("customer_order", col)
    op.create_unique_constraint(
        "uq_customer_order_number", "customer_order", ["order_number"]
    )
    op.create_unique_constraint(
        "uq_customer_order_idempotency", "customer_order", ["idempotency_key"]
    )
    op.create_index("ix_customer_order_session_id", "customer_order", ["session_id"])
    op.create_index("ix_customer_order_customer_id", "customer_order", ["customer_id"])
    op.create_index(
        "ix_customer_order_branch_status", "customer_order", ["branch_id", "status"]
    )
    op.create_table(
        "order_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "order_id", sa.Integer(), sa.ForeignKey("customer_order.id"), nullable=False
        ),
        sa.Column(
            "menu_item_id", sa.Integer(), sa.ForeignKey("menu_item.id"), nullable=False
        ),
        sa.Column("item_name", sa.String(180), nullable=False),
        sa.Column("unit_price", sa.Numeric(14, 2), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("note", sa.String()),
        sa.Column("line_total", sa.Numeric(14, 2), nullable=False),
        *timestamps(),
    )
    op.create_index("ix_order_item_order_id", "order_item", ["order_id"])
    op.create_index("ix_order_item_menu_item_id", "order_item", ["menu_item_id"])
    op.create_table(
        "order_status_history",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "order_id", sa.Integer(), sa.ForeignKey("customer_order.id"), nullable=False
        ),
        sa.Column("from_status", sa.String(30)),
        sa.Column("to_status", sa.String(30), nullable=False),
        sa.Column("changed_by", sa.String(20), nullable=False),
        sa.Column("note", sa.String()),
        *timestamps(),
    )
    op.create_index(
        "ix_order_status_history_order_id", "order_status_history", ["order_id"]
    )
    op.create_table(
        "branch_order_counter",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "branch_id", sa.Integer(), sa.ForeignKey("branch.id"), nullable=False
        ),
        sa.Column("last_number", sa.Integer(), nullable=False),
        sa.UniqueConstraint("branch_id", name="uq_order_counter_branch"),
        *timestamps(),
    )


def downgrade() -> None:
    op.drop_table("branch_order_counter")
    op.drop_index("ix_order_status_history_order_id", table_name="order_status_history")
    op.drop_table("order_status_history")
    op.drop_index("ix_order_item_menu_item_id", table_name="order_item")
    op.drop_index("ix_order_item_order_id", table_name="order_item")
    op.drop_table("order_item")
    for name in (
        "ix_customer_order_branch_status",
        "ix_customer_order_customer_id",
        "ix_customer_order_session_id",
    ):
        op.drop_index(name, table_name="customer_order")
    for name in (
        "cancel_reason",
        "cancelled_at",
        "placed_at",
        "idempotency_key",
        "delivery_fee",
        "gst_amount",
        "gst_rate",
        "subtotal",
        "payment_method",
        "special_instructions",
        "scheduled_for",
        "landmark",
        "party_size",
        "order_type",
        "order_number",
        "customer_id",
        "session_id",
    ):
        op.drop_column("customer_order", name)
    for name in (
        "review_version",
        "review_fingerprint",
        "special_instructions",
        "landmark",
        "delivery_address",
        "draft_phone",
        "draft_name",
        "customer_id",
    ):
        op.drop_column("chat_session", name)
    op.drop_table("customer")
