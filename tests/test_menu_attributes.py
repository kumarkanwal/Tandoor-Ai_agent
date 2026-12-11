from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from app.ai.tools.menu import get_recipe
from app.models import MenuItem
from app.schemas.menu_item import MenuItemCreate, MenuItemUpdate
from scripts.seed_menu_attributes import defaults


async def test_recipe_tool_returns_names_only() -> None:
    session = AsyncMock()
    session.execute.return_value = [("Karahi", "Chicken")]
    assert await get_recipe(session, "karahi") == [
        {"item": "Karahi", "ingredient": "Chicken"}
    ]


def test_menu_attributes_are_validated() -> None:
    with pytest.raises(ValidationError):
        MenuItemCreate(menu_code="a", name="A", spice_level=4)
    with pytest.raises(ValidationError):
        MenuItemUpdate(serves_persons=None)
    assert defaults(MenuItem(menu_code="a", name="Raita"))["course"] == "side"


def test_featured_starters_and_pizza_are_distinguished() -> None:
    tikka = defaults(MenuItem(menu_code="t", name="Chicken Tikka", category="BBQ"))
    pizza = defaults(
        MenuItem(menu_code="p", name="Chicken Tikka Pizza", category="Pizza")
    )
    assert tikka["course"] == "starter"
    assert tikka["is_featured"] is True
    assert pizza["course"] == "main"
    assert pizza["is_featured"] is False
    assert defaults(MenuItem(menu_code="d", name="Lassi Sweet"))["course"] == "drink"
