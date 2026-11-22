"""Read prices, descriptions and categories from the Menu Catalog workbook."""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from openpyxl import load_workbook

SHEET = "Menu_Items"


@dataclass(frozen=True)
class CatalogItem:
    menu_code: str
    name: str
    category: str | None
    description: str | None
    price_pkr: Decimal | None


def read_catalog(path: str | Path) -> list[CatalogItem]:
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        rows = workbook[SHEET].iter_rows(values_only=True)
        headers = [str(h).strip() if h else "" for h in next(rows)]
        items = []
        for values in rows:
            row = dict(zip(headers, values, strict=False))
            code = str(row.get("Menu_ID") or "").strip()
            if not code:
                continue
            price = row.get("Base_Price_PKR")
            items.append(
                CatalogItem(
                    menu_code=code,
                    name=str(row.get("Item_Name") or "").strip(),
                    category=row.get("Category"),
                    description=row.get("Description"),
                    price_pkr=Decimal(str(price)) if price not in (None, "") else None,
                )
            )
        return items
    finally:
        workbook.close()
