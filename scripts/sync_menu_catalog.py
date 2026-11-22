"""Fill menu prices + descriptions from the Menu Catalog workbook.

Only updates menu items that already exist (matched by Menu_ID, e.g. MENU001).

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

DEFAULT_CATALOG = (
    Path(__file__).resolve().parents[1] / "data" / "Urban_Tandoor_Complete_Menu_Catalog.xlsx"
)


async def main(path: Path) -> None:
    catalog = {item.menu_code: item for item in read_catalog(path)}
    try:
        async with get_session_factory()() as session, session.begin():
            menu_items = await session.scalars(
                select(MenuItem).where(MenuItem.menu_code.in_(catalog))
            )
            updated = 0
            for menu_item in menu_items:
                source = catalog[menu_item.menu_code]
                menu_item.price_pkr = source.price_pkr
                menu_item.description = source.description or menu_item.description
                menu_item.category = source.category or menu_item.category
                updated += 1
    finally:
        await dispose_engine()

    print(f"Catalog items : {len(catalog)}")
    print(f"Updated in DB : {updated}")
    print(f"Not in DB     : {len(catalog) - updated} (new items are not created)")


if __name__ == "__main__":
    workbook = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_CATALOG
    asyncio.run(main(workbook))
