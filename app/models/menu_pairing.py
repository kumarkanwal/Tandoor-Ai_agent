from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlmodel import Field

from app.models.base import TimestampMixin


class MenuPairing(TimestampMixin, table=True):
    __tablename__ = "menu_pairing"
    __table_args__ = (
        UniqueConstraint("menu_item_id", "paired_item_id", name="uq_menu_pairing_items"),
        CheckConstraint("menu_item_id != paired_item_id", name="ck_menu_pairing_no_self"),
    )

    id: int | None = Field(default=None, primary_key=True)
    menu_item_id: int = Field(foreign_key="menu_item.id", index=True)
    paired_item_id: int = Field(foreign_key="menu_item.id", index=True)
    reason: str | None = Field(default=None)
    priority: int = Field(default=0, nullable=False)
