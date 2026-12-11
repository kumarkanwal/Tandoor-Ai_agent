"""Add optional menu image URLs."""

import sqlalchemy as sa

from alembic import op

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("menu_item", sa.Column("image_url", sa.String(500)))


def downgrade() -> None:
    op.drop_column("menu_item", "image_url")
