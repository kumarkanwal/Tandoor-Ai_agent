from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Branch, MenuAvailability, MenuItem


async def list_items(db: AsyncSession, branch: str | None, course: str | None):
    stmt = select(MenuItem).where(MenuItem.is_active.is_(True))
    if branch:
        stmt = (
            stmt.join(MenuAvailability, MenuAvailability.menu_item_id == MenuItem.id)
            .join(Branch, Branch.id == MenuAvailability.branch_id)
            .where(
                Branch.is_active.is_(True),
                MenuAvailability.is_available.is_(True),
                (
                    Branch.name.ilike(f"%{branch}%")
                    | Branch.branch_code.ilike(f"%{branch}%")
                ),
            )
        )
    if course:
        stmt = stmt.where(MenuItem.course == course)
    return list((await db.scalars(stmt.order_by(MenuItem.name))).all())
