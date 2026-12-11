from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.database import get_session
from app.services.cart import CartError
from app.services.orders import track_order

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("/track")
async def track(
    order_number: str, phone: str, db: Annotated[AsyncSession, Depends(get_session)]
):
    try:
        return await track_order(db, order_number, phone)
    except CartError as exc:
        raise HTTPException(
            status_code=404, detail="Order not found with those details."
        ) from exc
