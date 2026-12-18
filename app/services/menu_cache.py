"""Process-local, atomically replaced menu snapshot for read-only browsing."""

from dataclasses import dataclass

from sqlalchemy import select

from app.database.session import get_session_factory
from app.models import MenuAlias, MenuAvailability, MenuItem, MenuPairing


@dataclass(frozen=True)
class MenuSnapshot:
    items: tuple[MenuItem, ...]
    available: frozenset[tuple[int, int]]
    pairings: tuple[tuple[int, int, int], ...]

    aliases: tuple[tuple[str, str], ...] = ()

    def for_branch(self, branch_id: int | None) -> list[MenuItem]:
        return [
            item
            for item in self.items
            if branch_id is None or (branch_id, item.id) in self.available
        ]


snapshot: MenuSnapshot | None = None
generation = 0


async def refresh() -> None:
    global snapshot
    starting_generation = generation
    async with get_session_factory()() as db:
        items = tuple(
            (
                await db.scalars(select(MenuItem).where(MenuItem.is_active.is_(True)))
            ).all()
        )
        rows = (
            await db.execute(
                select(MenuAvailability.branch_id, MenuAvailability.menu_item_id).where(
                    MenuAvailability.is_available.is_(True)
                )
            )
        ).all()
        pairs = (
            await db.execute(
                select(
                    MenuPairing.menu_item_id,
                    MenuPairing.paired_item_id,
                    MenuPairing.priority,
                ).order_by(MenuPairing.priority)
            )
        ).all()
        aliases = tuple(
            (row.menu_code, row.phrase)
            for row in (await db.scalars(select(MenuAlias))).all()
        )
        if starting_generation == generation:
            snapshot = MenuSnapshot(
                items,
                frozenset(tuple(row) for row in rows),
                tuple(tuple(row) for row in pairs),
                aliases,
            )


def invalidate() -> None:
    global snapshot, generation
    generation += 1
    snapshot = None
