"""Add customer orders and complaints."""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "b2c3d4e5f6a7"
down_revision: str | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    timestamps = lambda: [
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    ]
    op.create_table(
        "customer_order",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(64), nullable=False, unique=True),
        sa.Column(
            "branch_id", sa.Integer(), sa.ForeignKey("branch.id"), nullable=False
        ),
        sa.Column("customer_name", sa.String(120), nullable=False),
        sa.Column("phone", sa.String(30), nullable=False),
        sa.Column("fulfillment", sa.String(20), nullable=False),
        sa.Column("address", sa.String(300)),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("total_pkr", sa.Numeric(14, 2), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "customer_order_item",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "order_id", sa.Integer(), sa.ForeignKey("customer_order.id"), nullable=False
        ),
        sa.Column(
            "menu_item_id", sa.Integer(), sa.ForeignKey("menu_item.id"), nullable=False
        ),
        sa.Column("item_name", sa.String(180), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_pkr", sa.Numeric(14, 2), nullable=False),
        *timestamps(),
    )
    op.create_table(
        "complaint",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("reference", sa.String(64), nullable=False, unique=True),
        sa.Column("description", sa.String(2000), nullable=False),
        sa.Column("contact", sa.String(120)),
        sa.Column("order_reference", sa.String(64)),
        sa.Column("status", sa.String(30), nullable=False),
        *timestamps(),
    )


def downgrade() -> None:
    op.drop_table("complaint")
    op.drop_table("customer_order_item")
    op.drop_table("customer_order")
