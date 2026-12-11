"""Minimal authenticated staff queue and order status updates."""

import secrets
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.dependencies.database import get_session
from app.models import Complaint, CustomerOrder, CustomerOrderItem
from app.services.cart import CartError
from app.services.orders import transition_order

router = APIRouter(prefix="/staff", tags=["staff"])


def require_staff(x_staff_key: Annotated[str | None, Header()] = None) -> None:
    key = get_settings().staff_api_key
    if not key or not key.get_secret_value():
        raise HTTPException(status_code=503, detail="Staff access is not configured.")
    if not x_staff_key or not secrets.compare_digest(
        x_staff_key, key.get_secret_value()
    ):
        raise HTTPException(status_code=401, detail="Invalid staff credentials.")


class StatusUpdate(BaseModel):
    status: Literal[
        "received", "preparing", "ready", "out_for_delivery", "completed", "cancelled"
    ]


@router.get("/orders", dependencies=[Depends(require_staff)])
async def orders(session: Annotated[AsyncSession, Depends(get_session)]):
    records = list(
        await session.scalars(
            select(CustomerOrder).order_by(CustomerOrder.id.desc()).limit(100)
        )
    )
    if not records:
        return []
    items = list(
        await session.scalars(
            select(CustomerOrderItem).where(
                CustomerOrderItem.order_id.in_([order.id for order in records])
            )
        )
    )
    return [
        {"order": order, "items": [item for item in items if item.order_id == order.id]}
        for order in records
    ]


@router.patch("/orders/{reference}", dependencies=[Depends(require_staff)])
async def update_order(
    reference: str,
    update: StatusUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
):
    order = await session.scalar(
        select(CustomerOrder).where(CustomerOrder.reference == reference.upper())
    )
    if not order:
        raise HTTPException(status_code=404, detail="Order not found.")
    if order.order_number:
        try:
            transition_order(session, order, update.status, "staff")
        except CartError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    else:
        order.status = update.status
    await session.commit()
    return {"reference": order.reference, "status": order.status}


@router.get("/complaints", dependencies=[Depends(require_staff)])
async def complaints(session: Annotated[AsyncSession, Depends(get_session)]):
    return list(
        await session.scalars(
            select(Complaint).order_by(Complaint.id.desc()).limit(100)
        )
    )
