from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies.database import get_session
from app.dependencies.staff_session import legacy_admin
from app.models import MenuItem, MenuPairing
from app.services import admin as service
from app.services import menu_images
from app.services.cart import CartError

router = APIRouter(
    prefix="/admin", tags=["admin"], dependencies=[Depends(legacy_admin)]
)
Database = Annotated[AsyncSession, Depends(get_session)]


@router.post("/menu-items/{item_id}/image")
async def upload_menu_image(
    item_id: int, db: Database, file: Annotated[UploadFile, File()]
):
    item = await db.get(MenuItem, item_id)
    if item is None:
        raise HTTPException(404, "Menu item not found.")
    data = await file.read(menu_images.MAX_BYTES + 1)
    try:
        await menu_images.save_image(db, item, data)
    except menu_images.ImageError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        await file.close()
    return {"menu_code": item.menu_code, "image_url": item.image_url}


@router.delete("/menu-items/{item_id}/image")
async def delete_menu_image(item_id: int, db: Database):
    item = await db.get(MenuItem, item_id)
    if item is None:
        raise HTTPException(404, "Menu item not found.")
    try:
        await menu_images.delete_image(db, item)
    except menu_images.ImageError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"menu_code": item.menu_code, "image_url": None}


class StatusIn(BaseModel):
    status: Literal[
        "accepted",
        "preparing",
        "ready",
        "served",
        "picked_up",
        "out_for_delivery",
        "delivered",
        "completed",
        "cancelled",
    ]
    note: str | None = Field(default=None, max_length=2000)


class TicketIn(BaseModel):
    status: Literal["open", "resolved"]


class PairingIn(BaseModel):
    menu_item_id: int = Field(gt=0)
    paired_item_id: int = Field(gt=0)
    reason: str | None = Field(default=None, max_length=500)
    priority: int = 0


@router.get("/orders")
async def orders(
    db: Database,
    branch: str | None = None,
    status: str | None = None,
    date: date | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return await service.list_orders(db, branch, status, date, limit, offset)


@router.get("/orders/{order_id}")
async def order(order_id: int, db: Database):
    result = await service.order_details(db, order_id)
    if result is None:
        raise HTTPException(404, "Order not found.")
    return result


@router.patch("/orders/{order_id}/status")
async def update_order(order_id: int, body: StatusIn, db: Database):
    try:
        result = await service.update_status(db, order_id, body.status, body.note)
    except CartError as exc:
        raise HTTPException(409, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Order not found.")
    return result


@router.get("/tickets")
async def tickets(
    db: Database,
    status: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    return await service.list_tickets(db, status, limit, offset)


@router.patch("/tickets/{ticket_id}")
async def update_ticket(ticket_id: int, body: TicketIn, db: Database):
    result = await service.update_ticket(db, ticket_id, body.status)
    if result is None:
        raise HTTPException(404, "Ticket not found.")
    return result


@router.get("/sessions/{session_id}/messages")
async def session_messages(session_id: UUID, db: Database):
    return await service.session_messages(db, session_id)


@router.get("/menu-pairings")
async def list_pairings(
    db: Database, limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0)
):
    return list(
        (
            await db.scalars(
                select(MenuPairing).order_by(MenuPairing.id).offset(offset).limit(limit)
            )
        ).all()
    )


@router.get("/menu-pairings/{pairing_id}")
async def get_pairing(pairing_id: int, db: Database):
    item = await db.get(MenuPairing, pairing_id)
    if item is None:
        raise HTTPException(404, "Pairing not found.")
    return item


@router.post("/menu-pairings", status_code=201)
async def create_pairing(body: PairingIn, db: Database):
    try:
        return await service.save_pairing(db, MenuPairing(**body.model_dump()))
    except CartError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.put("/menu-pairings/{pairing_id}")
async def update_pairing(pairing_id: int, body: PairingIn, db: Database):
    item = await db.get(MenuPairing, pairing_id)
    if item is None:
        raise HTTPException(404, "Pairing not found.")
    for name, value in body.model_dump().items():
        setattr(item, name, value)
    try:
        return await service.save_pairing(db, item)
    except CartError as exc:
        await db.rollback()
        raise HTTPException(409, str(exc)) from exc


@router.delete("/menu-pairings/{pairing_id}", status_code=204)
async def delete_pairing(pairing_id: int, db: Database):
    item = await db.get(MenuPairing, pairing_id)
    if item is None:
        raise HTTPException(404, "Pairing not found.")
    await db.delete(item)
    await db.commit()
