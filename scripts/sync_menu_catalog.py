"""Fill menu prices + descriptions from the Menu Catalog workbook.

Create missing dishes and refresh existing dishes (matched by Menu_ID, e.g. MENU001).

Usage:
    uv run python -m scripts.sync_menu_catalog
    uv run python -m scripts.sync_menu_catalog path/to/catalog.xlsx
"""

import asyncio
import sys
from pathlib import Path

from sqlalchemy import select

from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.models import MenuItem
from app.pipeline.catalog import read_catalog
from scripts.menu_descriptions import DESCRIPTIONS, PLACEHOLDERS

DEFAULT_CATALOG = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "Urban_Tandoor_Complete_Menu_Catalog.xlsx"
)


async def main(path: Path) -> None:
    catalog = {item.menu_code: item for item in read_catalog(path)}
    try:
        async with get_session_factory()() as session, session.begin():
            menu_items = await session.scalars(
                select(MenuItem).where(MenuItem.menu_code.in_(catalog))
            )
            existing = {item.menu_code: item for item in menu_items}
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
    finally:
        await dispose_engine()

    print(f"Catalog items : {len(catalog)}")
    print(f"Updated in DB : {updated}")
    print(f"Created in DB : {len(catalog) - updated}")


if __name__ == "__main__":
    workbook = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CATALOG
    asyncio.run(main(workbook))
