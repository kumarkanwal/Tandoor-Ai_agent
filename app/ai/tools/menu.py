"""Menu tools: exact data straight from the database."""

from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Branch, Ingredient, MenuAvailability, MenuItem, RecipeItem

MAX_RESULTS = 25


def _match_item(name: str):
    pattern = f"%{name.strip()}%"
    return or_(MenuItem.name.ilike(pattern), MenuItem.menu_code.ilike(pattern))


async def find_menu_items(
    session: AsyncSession,
    name: str | None = None,
    category: str | None = None,
    max_price_pkr: float | None = None,
) -> list[dict]:
    statement = select(MenuItem).where(MenuItem.is_active.is_(True))
    if name:
        statement = statement.where(_match_item(name))
    if category:
        statement = statement.where(MenuItem.category.ilike(f"%{category}%"))
    if max_price_pkr is not None:
        statement = statement.where(MenuItem.price_pkr <= Decimal(str(max_price_pkr)))

    items = await session.scalars(statement.order_by(MenuItem.name).limit(MAX_RESULTS))
    return [
        {
            "code": i.menu_code,
            "name": i.name,
            "category": i.category,
            "price_pkr": float(i.price_pkr) if i.price_pkr is not None else None,
            "description": i.description,
        }
        for i in items
    ]


async def check_availability(
    session: AsyncSession, item_name: str, branch: str | None = None
) -> list[dict]:
    statement = (
        select(MenuItem.name, Branch.name, Branch.branch_code, MenuAvailability.is_available)
        .join(MenuAvailability, MenuAvailability.menu_item_id == MenuItem.id)
        .join(Branch, Branch.id == MenuAvailability.branch_id)
        .where(_match_item(item_name))
    )
    if branch:
        pattern = f"%{branch}%"
        statement = statement.where(
            or_(Branch.name.ilike(pattern), Branch.branch_code.ilike(pattern))
        )

    rows = await session.execute(statement.limit(MAX_RESULTS))
    return [
        {"item": item, "branch": f"{b_name} ({b_code})", "available": available}
        for item, b_name, b_code, available in rows
    ]


async def get_recipe(session: AsyncSession, item_name: str) -> list[dict]:
    statement = (
        select(MenuItem.name, Ingredient.name, RecipeItem.quantity_per_portion, Ingredient.unit)
        .join(RecipeItem, RecipeItem.menu_item_id == MenuItem.id)
        .join(Ingredient, Ingredient.id == RecipeItem.ingredient_id)
        .where(_match_item(item_name))
        .limit(60)
    )
    rows = await session.execute(statement)
    return [
        {"item": item, "ingredient": ing, "qty_per_portion": float(qty), "unit": unit}
        for item, ing, qty, unit in rows
    ]
