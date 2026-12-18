"""Fill menu prices + descriptions from the Menu Catalog workbook.

Create missing dishes and refresh existing dishes (matched by Menu_ID, e.g. MENU001).

Usage:
    uv run python -m scripts.sync_menu_catalog
    uv run python -m scripts.sync_menu_catalog path/to/catalog.xlsx
"""

import asyncio
import sys
from pathlib import Path

from openpyxl import load_workbook
from sqlalchemy import delete, select

from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.models import MenuAlias, MenuItem
from app.pipeline.catalog import read_catalog
from scripts.menu_descriptions import DESCRIPTIONS, PLACEHOLDERS

DEFAULT_CATALOG = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "Urban_Tandoor_Complete_Menu_Catalog.xlsx"
)


def read_aliases(path):
    book = load_workbook(path, read_only=True, data_only=True)
    try:
        if "Item_Aliases" not in book.sheetnames:
            return set()
        return {
            (str(code).strip(), " ".join(str(phrase).casefold().split()))
            for _, code, phrase, *_ in book["Item_Aliases"].iter_rows(
                min_row=2, values_only=True
            )
            if code and phrase
        }
    finally:
        book.close()


async def sync_aliases(session, path, codes):
    rows = read_aliases(path)
    if not rows:
        return 0
    await session.flush()
    await session.execute(delete(MenuAlias).where(MenuAlias.menu_code.in_(codes)))
    aliases = [
        MenuAlias(menu_code=code, phrase=phrase)
        for code, phrase in sorted(rows)
        if code in codes
    ]
    session.add_all(aliases)
    return len(aliases)


async def main(path: Path, *, aliases_only=False) -> None:
    catalog = {item.menu_code: item for item in read_catalog(path)}
    try:
        async with get_session_factory()() as session, session.begin():
            menu_items = await session.scalars(
                select(MenuItem).where(MenuItem.menu_code.in_(catalog))
            )
            existing = {item.menu_code: item for item in menu_items}
            if aliases_only:
                print("Aliases:", await sync_aliases(session, path, existing))
                return
            updated = len(existing)
            for code, source in catalog.items():
                item = existing.get(code)
                if item is None:
                    item = MenuItem(menu_code=code, name=source.name)
                    session.add(item)
                if source.price_pkr is not None:
                    item.price_pkr = source.price_pkr
                item.category = source.category or item.category
                description = (source.description or "").strip()
                if not description or description in PLACEHOLDERS:
                    description = DESCRIPTIONS.get(source.name, item.description)
                item.description = description
            print("Aliases:", await sync_aliases(session, path, catalog))
    finally:
        await dispose_engine()

    print(f"Catalog items : {len(catalog)}")
    print(f"Updated in DB : {updated}")
    print(f"Created in DB : {len(catalog) - updated}")


if __name__ == "__main__":
    paths = [arg for arg in sys.argv[1:] if arg != "--aliases-only"]
    asyncio.run(
        main(
            Path(paths[0]) if paths else DEFAULT_CATALOG,
            aliases_only="--aliases-only" in sys.argv,
        )
    )
