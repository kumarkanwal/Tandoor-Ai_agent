"""Staff sessions, audit, settings and order notes."""

import sqlalchemy as sa

from alembic import op

revision = "a2b3c4d5e6f7"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def timestamps():
    return [
        sa.Column(c, sa.DateTime(timezone=True), nullable=False)
        for c in ("created_at", "updated_at")
    ]


def upgrade():
    op.create_table(
        "staff_user",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("email", sa.String(254), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(512), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("branch_id", sa.Integer, sa.ForeignKey("branch.id")),
        sa.Column("is_active", sa.Boolean, nullable=False),
        sa.Column("must_change_password", sa.Boolean, nullable=False),
        sa.Column("failed_attempts", sa.Integer, nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        *timestamps(),
    )
    op.create_table(
        "staff_session",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "staff_user_id", sa.Integer, sa.ForeignKey("staff_user.id"), nullable=False
        ),
        sa.Column("access_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("refresh_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("access_expires", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refresh_expires", sa.DateTime(timezone=True), nullable=False),
        *timestamps(),
    )
    op.create_index(
        "ix_staff_session_staff_user_id", "staff_session", ["staff_user_id"]
    )
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("staff_user_id", sa.Integer, sa.ForeignKey("staff_user.id")),
        sa.Column("action", sa.String(100), nullable=False),
        sa.Column("entity", sa.String(120), nullable=False),
        sa.Column("entity_id", sa.String(100)),
        sa.Column("details", sa.JSON, nullable=False),
        *timestamps(),
    )
    op.create_index("ix_audit_log_staff_user_id", "audit_log", ["staff_user_id"])
    op.create_table(
        "business_setting",
        sa.Column("key", sa.String(120), primary_key=True),
        sa.Column("value", sa.String(2000), nullable=False),
        sa.Column("updated_by", sa.Integer, sa.ForeignKey("staff_user.id")),
        *timestamps(),
    )
    op.create_table(
        "order_note",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column(
            "order_id", sa.Integer, sa.ForeignKey("customer_order.id"), nullable=False
        ),
        sa.Column("staff_user_id", sa.Integer, sa.ForeignKey("staff_user.id")),
        sa.Column("note", sa.String(2000), nullable=False),
        *timestamps(),
    )
    op.create_index("ix_order_note_order_id", "order_note", ["order_id"])
    op.add_column(
        "support_ticket",
        sa.Column("assigned_to", sa.Integer, sa.ForeignKey("staff_user.id")),
    )
    op.add_column(
        "customer",
        sa.Column("is_demo", sa.Boolean, nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "customer_order",
        sa.Column("is_demo", sa.Boolean, nullable=False, server_default=sa.false()),
    )


def downgrade():
    op.drop_column("support_ticket", "assigned_to")
    op.drop_column("customer_order", "is_demo")
    op.drop_column("customer", "is_demo")
    for table in (
        "order_note",
        "business_setting",
        "audit_log",
        "staff_session",
        "staff_user",
    ):
        op.drop_table(table)
