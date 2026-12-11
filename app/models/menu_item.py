from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, Numeric
from sqlmodel import Field, Relationship

from app.models.base import TimestampMixin

if TYPE_CHECKING:
    from app.models.menu_availability import MenuAvailability
    from app.models.recipe_item import RecipeItem


class MenuItem(TimestampMixin, table=True):
    __tablename__ = "menu_item"
    __table_args__ = (
        CheckConstraint("serves_persons >= 1", name="ck_menu_item_serves"),
        CheckConstraint("spice_level BETWEEN 0 AND 3", name="ck_menu_item_spice"),
        CheckConstraint("prep_time_minutes >= 0", name="ck_menu_item_prep_time"),
        CheckConstraint(
            "course IN ('starter', 'main', 'side', 'bread', 'drink', 'dessert')",
            name="ck_menu_item_course",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    menu_code: str = Field(max_length=64, unique=True, nullable=False)
    name: str = Field(max_length=180, nullable=False)
    category: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None)
    price_pkr: Decimal | None = Field(
        default=None,
        ge=0,
        sa_type=Numeric(14, 2),
    )
    is_active: bool = Field(default=True, nullable=False)
    serves_persons: int = Field(default=1, nullable=False)
    prep_time_minutes: int | None = Field(default=None)
    course: str | None = Field(default=None, max_length=16)
    spice_level: int | None = Field(default=None)
    is_vegetarian: bool = Field(default=False, nullable=False)
    is_featured: bool = Field(default=False, nullable=False)
    image_url: str | None = Field(default=None, max_length=500)

    recipe_items: list["RecipeItem"] = Relationship(back_populates="menu_item")
    availability_records: list["MenuAvailability"] = Relationship(
        back_populates="menu_item"
    )
