from uuid import UUID

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlmodel import Field

from app.models.base import TimestampMixin


class CartItem(TimestampMixin, table=True):
    __tablename__ = "cart_item"
    __table_args__ = (
        UniqueConstraint("session_id", "menu_item_id", name="uq_cart_session_item"),
        CheckConstraint("quantity BETWEEN 1 AND 20", name="ck_cart_quantity"),
    )
    id: int | None = Field(default=None, primary_key=True)
    session_id: UUID = Field(foreign_key="chat_session.id", index=True)
    menu_item_id: int = Field(foreign_key="menu_item.id", index=True)
    quantity: int
    note: str | None = Field(default=None)
