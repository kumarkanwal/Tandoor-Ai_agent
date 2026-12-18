"""Index catalog aliases for cart resolution."""

import sqlalchemy as sa

from alembic import op

revision = "e1f2a3b4c5d6"
down_revision = "d0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "menu_alias",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "menu_code",
            sa.String(64),
            sa.ForeignKey("menu_item.menu_code", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("phrase", sa.String(200), nullable=False),
        sa.UniqueConstraint("menu_code", "phrase", name="uq_menu_alias"),
    )


def downgrade():
    op.drop_table("menu_alias")
