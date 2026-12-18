from sqlalchemy import UniqueConstraint
from sqlmodel import Field

from app.models.base import TimestampMixin


class MenuAlias(TimestampMixin, table=True):
    __tablename__ = "menu_alias"
    __table_args__ = (UniqueConstraint("menu_code", "phrase", name="uq_menu_alias"),)
    id: int | None = Field(default=None, primary_key=True)
    menu_code: str = Field(
        foreign_key="menu_item.menu_code", ondelete="CASCADE", max_length=64
    )
    phrase: str = Field(max_length=200)
