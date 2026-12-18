"""Populate conservative menu defaults and pair mains with available sides.

Run with ``uv run python -m scripts.seed_menu_attributes``.
Review the resulting attributes with restaurant staff before relying on them.
"""

import argparse
import asyncio

from sqlalchemy import delete, select

from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.models import Branch, MenuAvailability, MenuItem, MenuPairing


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


def pairing_codes(item):
    text = f"{item.name} {item.category}".casefold()
    sides = ["SIDE-RAITA", "SIDE-SALAD"]
    drinks = ["MENU032"]
    bread = ["MENU045", "MENU048"]
    if any(k in text for k in ("biryani", "pulao")):
        choices = sides + drinks
    elif any(k in text for k in ("pizza", "burger", "fast food")):
        choices = ["MENU065", *drinks]
    elif any(
        k in text
        for k in ("karahi", "handi", "nihari", "qorma", "korma", "daal", "dal ")
    ):
        choices = bread + sides
    elif any(k in text for k in ("chinese", "fried rice", "chow mein", "manchurian")):
        choices = ["MENU086", *drinks]
    elif any(k in text for k in ("bbq", "barbecue", "tikka", "boti", "kabab", "kebab")):
        choices = ["MENU045", *sides, *drinks]
    else:
        choices = sides + drinks
    return choices + (["MENU100"] if item.course == "main" else [])


async def main(raita_price=None, salad_price=None) -> None:
    try:
        async with get_session_factory()() as session, session.begin():
            items = list((await session.scalars(select(MenuItem))).all())
            for name, price in [("Raita", raita_price), ("Salad", salad_price)]:
                if price is None or any(
                    i.name.casefold() == name.casefold() for i in items
                ):
                    continue
                if price < 0:
                    raise ValueError("Invalid side price")
                side = MenuItem(
                    menu_code="SIDE-" + name.upper(),
                    name=name,
                    category="Sides",
                    price_pkr=price,
                )
                session.add(side)
                await session.flush()
                for branch in await session.scalars(
                    select(Branch).where(Branch.is_active.is_(True))
                ):
                    session.add(
                        MenuAvailability(
                            branch_id=branch.id, menu_item_id=side.id, is_available=True
                        )
                    )
                items.append(side)
            await session.execute(
                delete(MenuPairing).where(MenuPairing.reason == "Suggested side")
            )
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
            by_code = {i.menu_code: i for i in items if i.is_active}
            created = 0
            for item in by_code.values():
                if item.course not in {"main", "starter"}:
                    continue
                for priority, code in enumerate(pairing_codes(item)):
                    side = by_code.get(code)
                    if (
                        side
                        and side.id != item.id
                        and (item.id, side.id) not in existing
                    ):
                        session.add(
                            MenuPairing(
                                menu_item_id=item.id,
                                paired_item_id=side.id,
                                reason="Suggested side",
                                priority=priority,
                            )
                        )
                        created += 1
            print(
                f"Seeded {len(items)} items, {created} new pairings, {len(existing) + created} total"
            )
    finally:
        await dispose_engine()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--raita-price", type=int)
    parser.add_argument("--salad-price", type=int)
    asyncio.run(main(**vars(parser.parse_args())))
