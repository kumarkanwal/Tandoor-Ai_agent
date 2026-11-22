"""Load the inventory workbook into the database.

Usage:
    uv run python -m scripts.import_data
    uv run python -m scripts.import_data path/to/workbook.xlsx
"""

import asyncio
import sys
from pathlib import Path

from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.pipeline.importer import import_workbook

DEFAULT_WORKBOOK = (
    Path(__file__).resolve().parents[1]
    / "data"
    / "Urban_Tandoor_Two_Branch_Inventory_Dataset.xlsx"
)


async def main(path: Path) -> int:
    try:
        result = await import_workbook(get_session_factory(), path)
    finally:
        await dispose_engine()

    print(f"Batch {result.batch_id}: {result.status}")
    print(f"  source rows : {result.source_rows}")
    print(f"  saved       : {result.successful_records}")
    print(f"  rejected    : {result.rejected_records}")
    for issue in result.issues:
        print(f"  ! {issue}")
    return 0 if result.status == "completed" else 1


if __name__ == "__main__":
    workbook = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_WORKBOOK
    sys.exit(asyncio.run(main(workbook)))
