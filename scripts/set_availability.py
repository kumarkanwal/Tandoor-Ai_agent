"""Set active menu item availability for the two demo branches.

Examples:
    uv run python -m scripts.set_availability --all
    uv run python -m scripts.set_availability --branch PECHS --item MENU001
    uv run python -m scripts.set_availability --branch Gulshan --item "Chicken Tikka" --unavailable
"""

import argparse
import asyncio
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.models import Branch, MenuAvailability, MenuItem

BRANCH_CODES = ("UTG-KHI-001", "UTG-KHI-002")


def parse_args(args: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--all",
        action="store_true",
        help="Mark every active item available at both branches (demo data).",
    )
    parser.add_argument(
        "--branch",
        help="Branch code or an unambiguous branch name (default: both branches).",
    )
    parser.add_argument(
        "--item",
        help="Menu code or an unambiguous active item name (default: every active item).",
    )
    parser.add_argument(
        "--unavailable",
        action="store_true",
        help="Mark the selected items unavailable instead.",
    )
    options = parser.parse_args(args)
    if options.all and (options.branch or options.item or options.unavailable):
        parser.error("--all cannot be combined with --branch, --item, or --unavailable")
    if not options.all and not (options.branch or options.item):
        parser.error("specify --all, --branch, or --item")
    if options.branch is not None and not options.branch.strip():
        parser.error("--branch cannot be blank")
    if options.item is not None and not options.item.strip():
        parser.error("--item cannot be blank")
    return options


def choose_one(records: list, query: str, code_field: str, label: str):
    needle = query.strip().casefold()
    exact = [
        record
        for record in records
        if needle in {record.name.casefold(), getattr(record, code_field).casefold()}
    ]
    matches = exact if exact else records
    if not matches:
        raise ValueError(f"No matching {label} found: {query}")
    if len(matches) != 1:
        choices = ", ".join(
            f"{record.name} ({getattr(record, code_field)})" for record in matches
        )
        raise ValueError(f"Ambiguous {label}; choose one: {choices}")
    return matches[0]


async def set_availability(
    db: AsyncSession, *, branch: str | None, item: str | None, available: bool
) -> tuple[int, int, int]:
    branch_query = select(Branch).where(Branch.branch_code.in_(BRANCH_CODES))
    if branch:
        branch_query = branch_query.where(
            or_(
                Branch.branch_code.ilike(f"%{branch.strip()}%"),
                Branch.name.ilike(f"%{branch.strip()}%"),
            )
        )
    branches = list((await db.scalars(branch_query)).all())
    if branch:
        branches = [choose_one(branches, branch, "branch_code", "branch")]
    elif {record.branch_code for record in branches} != set(BRANCH_CODES):
        raise ValueError(
            "Both PECHS and Gulshan branches must exist before updating both branches."
        )

    item_query = select(MenuItem).where(MenuItem.is_active.is_(True))
    if item:
        item_query = item_query.where(
            or_(
                MenuItem.menu_code.ilike(f"%{item.strip()}%"),
                MenuItem.name.ilike(f"%{item.strip()}%"),
            )
        )
    items = list((await db.scalars(item_query)).all())
    if item:
        items = [choose_one(items, item, "menu_code", "active item")]
    if not items:
        raise ValueError("No active menu items found.")

    now = datetime.now(UTC)
    rows = [
        {
            "branch_id": b.id,
            "menu_item_id": i.id,
            "is_available": available,
            "created_at": now,
            "updated_at": now,
        }
        for b in branches
        for i in items
    ]
    statement = insert(MenuAvailability).values(rows)
    statement = statement.on_conflict_do_update(
        index_elements=[MenuAvailability.branch_id, MenuAvailability.menu_item_id],
        set_={"is_available": available, "updated_at": now},
    )
    await db.execute(statement)
    return len(rows), len(branches), len(items)


async def run(options: argparse.Namespace) -> None:
    try:
        async with get_session_factory()() as db, db.begin():
            count, branches, items = await set_availability(
                db,
                branch=options.branch,
                item=options.item,
                available=not options.unavailable,
            )
        print(
            f"Marked {count} branch-item records {'available' if not options.unavailable else 'unavailable'} ({items} active items, {branches} branches)."
        )
    finally:
        await dispose_engine()


def main() -> None:
    options = parse_args()
    try:
        asyncio.run(run(options))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
