"""Branch tools."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Branch


async def list_branches(session: AsyncSession) -> list[dict]:
    branches = await session.scalars(select(Branch).where(Branch.is_active.is_(True)))
    return [
        {
            "code": b.branch_code,
            "name": b.name,
            "address": b.address,
            "hours": b.operating_hours,
            "tables": b.table_count,
            "seats": b.seat_capacity,
        }
        for b in branches
    ]
