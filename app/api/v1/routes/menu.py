from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.database import get_session
from app.services.public_menu import get_menu

router = APIRouter(tags=["menu"])


@router.get("/menu")
async def menu(
    db: Annotated[AsyncSession, Depends(get_session)],
    branch: str | None = None,
    course: Literal["starter", "main", "side", "bread", "drink", "dessert"]
    | None = None,
):
    return await get_menu(db, branch, course)
