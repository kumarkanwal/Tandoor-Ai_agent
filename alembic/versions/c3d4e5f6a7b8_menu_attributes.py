"""Add menu attributes and pairings.

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
"""

import sqlalchemy as sa

from alembic import op

revision = "c3d4e5f6a7b8"
down_revision = "b2c3d4e5f6a7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("menu_item", sa.Column("serves_persons", sa.Integer(), nullable=False, server_default="1"))
    op.add_column("menu_item", sa.Column("prep_time_minutes", sa.Integer()))
    op.add_column("menu_item", sa.Column("course", sa.String(16)))
    op.add_column("menu_item", sa.Column("spice_level", sa.Integer()))
    op.add_column("menu_item", sa.Column("is_vegetarian", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("menu_item", sa.Column("is_featured", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.create_check_constraint("ck_menu_item_serves", "menu_item", "serves_persons >= 1")
    op.create_check_constraint("ck_menu_item_prep_time", "menu_item", "prep_time_minutes >= 0")
    op.create_check_constraint("ck_menu_item_spice", "menu_item", "spice_level BETWEEN 0 AND 3")
    op.create_check_constraint("ck_menu_item_course", "menu_item", "course IN ('starter', 'main', 'side', 'bread', 'drink', 'dessert')")
    op.create_table(
        "menu_pairing",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("menu_item_id", sa.Integer(), sa.ForeignKey("menu_item.id"), nullable=False),
        sa.Column("paired_item_id", sa.Integer(), sa.ForeignKey("menu_item.id"), nullable=False),
        sa.Column("reason", sa.String(), nullable=True),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("menu_item_id", "paired_item_id", name="uq_menu_pairing_items"),
        sa.CheckConstraint("menu_item_id != paired_item_id", name="ck_menu_pairing_no_self"),
    )
    op.create_index("ix_menu_pairing_menu_item_id", "menu_pairing", ["menu_item_id"])
    op.create_index("ix_menu_pairing_paired_item_id", "menu_pairing", ["paired_item_id"])


def downgrade() -> None:
    op.drop_index("ix_menu_pairing_paired_item_id", table_name="menu_pairing")
    op.drop_index("ix_menu_pairing_menu_item_id", table_name="menu_pairing")
    op.drop_table("menu_pairing")
    for name in ("ck_menu_item_course", "ck_menu_item_spice", "ck_menu_item_prep_time", "ck_menu_item_serves"):
        op.drop_constraint(name, "menu_item", type_="check")
    for column in ("is_featured", "is_vegetarian", "spice_level", "course", "prep_time_minutes", "serves_persons"):
        op.drop_column("menu_item", column)
