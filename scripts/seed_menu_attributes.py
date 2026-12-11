"""Populate conservative menu defaults and pair mains with available sides.

Run with ``uv run python -m scripts.seed_menu_attributes``.
Review the resulting attributes with restaurant staff before relying on them.
"""

import asyncio

from sqlalchemy import select

from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.models import MenuItem, MenuPairing


def defaults(item: MenuItem) -> dict:
    text = f"{item.name} {item.category or ''}".lower()
    if any(word in text for word in ("drink", "beverage", "water", "juice", "lassi", "cola")):
        course, minutes = "drink", 5
    elif any(word in text for word in ("dessert", "sweet", "ice cream", "kheer")):
        course, minutes = "dessert", 10
    elif any(word in text for word in ("naan", "roti", "bread", "paratha")):
        course, minutes = "bread", 10
    elif any(word in text for word in ("raita", "salad", "chutney", "sauce")):
        course, minutes = "side", 5
    elif any(word in text for word in ("starter", "appetizer", "soup")):
        course, minutes = "starter", 20
    else:
        course, minutes = "main", 30
    return {"course": course, "prep_time_minutes": minutes}


async def main() -> None:
    try:
        async with get_session_factory()() as session, session.begin():
            items = list((await session.scalars(select(MenuItem))).all())
            for item in items:
                for field, value in defaults(item).items():
                    if getattr(item, field) is None:
                        setattr(item, field, value)
            existing = set((await session.execute(select(MenuPairing.menu_item_id, MenuPairing.paired_item_id))).all())
            sides = sorted((i for i in items if i.is_active and i.course == "side"), key=lambda i: i.name)
            for item in items:
                if item.is_active and item.course == "main":
                    for priority, side in enumerate(sides[:2]):
                        if (item.id, side.id) not in existing:
                            session.add(MenuPairing(menu_item_id=item.id, paired_item_id=side.id, reason="Suggested side", priority=priority))
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
