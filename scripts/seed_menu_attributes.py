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
    if any(
        word in text.split()
        for word in (
            "drink",
            "beverage",
            "beverages",
            "water",
            "juice",
            "lassi",
            "cola",
            "shake",
            "tea",
            "chai",
            "coffee",
            "margarita",
            "lime",
        )
    ):
        course, minutes = "drink", 5
    elif (
        any(word in text for word in ("dessert", "ice cream", "kheer", "gulab jamun"))
        or item.name.lower().strip() == "halwa"
    ):
        course, minutes = "dessert", 10
    elif any(word in text for word in ("naan", "roti", "bread", "paratha")):
        course, minutes = "bread", 10
    elif any(word in text for word in ("raita", "salad", "chutney", "sauce")):
        course, minutes = "side", 5
    elif (
        any(word in text for word in ("tikka", "boti"))
        and "pizza" not in text
        and "handi" not in text
    ):
        course, minutes = "starter", 25
    elif any(word in text for word in ("starter", "appetizer", "soup")):
        course, minutes = "starter", 20
    else:
        course, minutes = "main", 30
    if item.category == "Breakfast" and course == "main":
        minutes = 12
    if "fries" in text:
        course, minutes = "side", 10
    if "wings" in text or "nuggets" in text:
        course, minutes = "starter", 15
    if "chinese" in text and course == "main":
        minutes = 20
    vegetarian_terms = (
        "mushroom pasta",
        "arrabbiata",
        "aloo",
        "plain paratha",
        "puri",
        "pancakes",
        "masala fries",
        "french fries",
        "daal",
        "vegetable",
        "veggie",
        "palak paneer",
        "chana masala",
        "margherita",
        "four cheese",
        "plain naan",
        "garlic naan",
        "butter naan",
        "tandoori roti",
        "raita",
        "salad",
    )
    meat_terms = (
        "chicken",
        "beef",
        "mutton",
        "fish",
        "boti",
        "tikka",
        "meat",
        "pepperoni",
    )
    vegetarian = (
        course in {"drink", "dessert"} or any(word in text for word in vegetarian_terms)
    ) and not any(word in text for word in meat_terms)
    serves = (
        4
        if "family platter" in text
        else 2
        if any(word in text for word in ("full", "karahi", "platter", "1.5l"))
        else 1
    )
    spice = (
        0
        if course in {"drink", "dessert", "bread"}
        or item.category == "Breakfast"
        and "chana" not in text
        or "plain french" in text
        else 3
        if any(
            word in text
            for word in ("achari", "bihari", "kung pao", "chilli", "jalfrezi")
        )
        else 1
        if any(
            word in text
            for word in ("malai", "reshmi", "white karahi", "raita", "salad")
        )
        else 2
    )
    return {
        "course": course,
        "prep_time_minutes": minutes,
        "serves_persons": serves,
        "spice_level": spice,
        "is_vegetarian": vegetarian,
        "is_featured": course == "starter"
        and any(word in text for word in ("tikka", "boti")),
    }


async def main() -> None:
    try:
        async with get_session_factory()() as session, session.begin():
            items = list((await session.scalars(select(MenuItem))).all())
            for item in items:
                for field, value in defaults(item).items():
                    setattr(item, field, value)
            existing = set(
                (
                    await session.execute(
                        select(MenuPairing.menu_item_id, MenuPairing.paired_item_id)
                    )
                ).all()
            )
            groups = ("raita", "salad", "naan", "drink", "dessert")
            created = 0
            pairings = []
            for group in groups:
                matches = sorted(
                    (
                        i
                        for i in items
                        if i.is_active
                        and (group in i.name.lower() or i.course == group)
                    ),
                    key=lambda i: (
                        i.name not in {"Plain Naan", "Soft Drink Can", "Kheer"},
                        i.name,
                    ),
                )
                if matches:
                    pairings.append(matches[0])
            for item in items:
                if item.is_active and item.course in {"main", "starter"}:
                    choices = (
                        [side for side in pairings if side.course == "drink"]
                        if item.category == "Fast Food"
                        else pairings
                    )
                    for priority, side in enumerate(choices):
                        if item.id != side.id and (item.id, side.id) not in existing:
                            created += 1
                            session.add(
                                MenuPairing(
                                    menu_item_id=item.id,
                                    paired_item_id=side.id,
                                    reason="Suggested side",
                                    priority=priority,
                                )
                            )
            print(
                f"Seeded {len(items)} items, {created} new pairings, {len(existing) + created} total"
            )
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
