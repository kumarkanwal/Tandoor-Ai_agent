from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
)
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.routes.admin_panel import kitchen_order
from app.dependencies.database import get_session
from app.dependencies.staff_session import legacy_admin
from app.models import ChatSession, CustomerOrder, MenuItem, MenuPairing, SupportTicket
from app.services import admin as service
from app.services import admin_index, menu_images
from app.services import staff_auth as auth
from app.services.cart import CartError

router = APIRouter(
    prefix="/admin", tags=["admin"], dependencies=[Depends(legacy_admin)]
)
Database = Annotated[AsyncSession, Depends(get_session)]
Legacy = Annotated[auth.Principal, Depends(legacy_admin)]


def manage(actor, *, global_write=False):
    auth.authorize(actor, {"owner", "manager"})
    if global_write and actor.branch_id is not None:
        raise HTTPException(403, "Global changes require an all-branch account.")


async def check_order(db, actor, order_id):
    order = await db.get(CustomerOrder, order_id)
    if order is None:
        raise HTTPException(404, "Order not found.")
    auth.authorize(actor, {"owner", "manager", "kitchen"}, order.branch_id)
    if actor.role == "kitchen" and order.status not in {
        "placed",
        "accepted",
        "preparing",
        "ready",
    }:
        raise HTTPException(404, "Order not found.")
    return order


async def check_session(db, actor, session_id):
    session = await db.get(ChatSession, session_id)
    if session is None:
        raise HTTPException(404, "Conversation not found.")
    if actor.branch_id is not None and session.branch_id != actor.branch_id:
        raise HTTPException(403, "This branch is outside your access.")


@router.post("/menu-items/{item_id}/image")
async def upload_menu_image(
    item_id: int,
    db: Database,
    actor: Legacy,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File()],
):
    manage(actor, global_write=True)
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
    background.add_task(admin_index.reindex, item.menu_code)
    return {"menu_code": item.menu_code, "image_url": item.image_url}


@router.delete("/menu-items/{item_id}/image")
async def delete_menu_image(
    item_id: int, db: Database, actor: Legacy, background: BackgroundTasks
):
    manage(actor, global_write=True)
    item = await db.get(MenuItem, item_id)
    if item is None:
        raise HTTPException(404, "Menu item not found.")
    try:
        await menu_images.delete_image(db, item)
    except menu_images.ImageError as exc:
        raise HTTPException(422, str(exc)) from exc
    background.add_task(admin_index.reindex, item.menu_code)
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
    actor: Legacy,
    branch: str | None = None,
    status: str | None = None,
    date: date | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    rows = await service.list_orders(
        db,
        branch,
        status,
        date,
        limit,
        offset,
        branch_id=actor.branch_id,
        kitchen=actor.role == "kitchen",
    )
    return [kitchen_order(o) for o in rows] if actor.role == "kitchen" else rows


@router.get("/orders/{order_id}")
async def order(order_id: int, db: Database, actor: Legacy):
    if actor.branch_id is not None:
        await check_order(db, actor, order_id)
    result = await service.order_details(db, order_id)
    if result is None:
        raise HTTPException(404, "Order not found.")
    if actor.role == "kitchen":
        result["order"] = kitchen_order(result["order"])
    return result


@router.patch("/orders/{order_id}/status")
async def update_order(order_id: int, body: StatusIn, db: Database, actor: Legacy):
    if actor.branch_id is not None:
        await check_order(db, actor, order_id)
    if actor.role == "kitchen" and body.status not in {"preparing", "ready"}:
        raise HTTPException(403, "Kitchen may only start preparation or mark ready.")
    if body.status == "cancelled" and not (body.note or "").strip():
        raise HTTPException(422, "Cancellation requires a reason.")
    try:
        result = await service.update_status(db, order_id, body.status, body.note)
    except CartError as exc:
        raise HTTPException(409, str(exc)) from exc
    if result is None:
        raise HTTPException(404, "Order not found.")
    return kitchen_order(result) if actor.role == "kitchen" else result


@router.get("/tickets")
async def tickets(
    db: Database,
    actor: Legacy,
    status: str | None = None,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    manage(actor)
    return await service.list_tickets(
        db, status, limit, offset, branch_id=actor.branch_id
    )


@router.patch("/tickets/{ticket_id}")
async def update_ticket(ticket_id: int, body: TicketIn, db: Database, actor: Legacy):
    manage(actor)
    if actor.branch_id is not None:
        ticket = await db.get(SupportTicket, ticket_id)
        if ticket is None:
            raise HTTPException(404, "Ticket not found.")
        await check_session(db, actor, ticket.session_id)
    result = await service.update_ticket(db, ticket_id, body.status)
    if result is None:
        raise HTTPException(404, "Ticket not found.")
    return result


@router.get("/sessions/{session_id}/messages")
async def session_messages(session_id: UUID, db: Database, actor: Legacy):
    manage(actor)
    if actor.branch_id is not None:
        await check_session(db, actor, session_id)
    return await service.session_messages(db, session_id)


@router.get("/menu-pairings")
async def list_pairings(
    db: Database,
    actor: Legacy,
    limit: int = Query(100, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    manage(actor)
    return list(
        (
            await db.scalars(
                select(MenuPairing).order_by(MenuPairing.id).offset(offset).limit(limit)
            )
        ).all()
    )


@router.get("/menu-pairings/{pairing_id}")
async def get_pairing(pairing_id: int, db: Database, actor: Legacy):
    manage(actor)
    item = await db.get(MenuPairing, pairing_id)
    if item is None:
        raise HTTPException(404, "Pairing not found.")
    return item


@router.post("/menu-pairings", status_code=201)
async def create_pairing(
    body: PairingIn, db: Database, actor: Legacy, background: BackgroundTasks
):
    manage(actor, global_write=True)
    try:
        result = await service.save_pairing(db, MenuPairing(**body.model_dump()))
        await admin_index.queue_items(db, background, [result.menu_item_id])
        return result
    except CartError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.put("/menu-pairings/{pairing_id}")
async def update_pairing(
    pairing_id: int,
    body: PairingIn,
    db: Database,
    actor: Legacy,
    background: BackgroundTasks,
):
    manage(actor, global_write=True)
    item = await db.get(MenuPairing, pairing_id)
    if item is None:
        raise HTTPException(404, "Pairing not found.")
    old_source = item.menu_item_id
    for name, value in body.model_dump().items():
        setattr(item, name, value)
    try:
        result = await service.save_pairing(db, item)
        await admin_index.queue_items(db, background, [old_source, item.menu_item_id])
        return result
    except CartError as exc:
        await db.rollback()
        raise HTTPException(409, str(exc)) from exc


@router.delete("/menu-pairings/{pairing_id}", status_code=204)
async def delete_pairing(
    pairing_id: int, db: Database, actor: Legacy, background: BackgroundTasks
):
    manage(actor, global_write=True)
    item = await db.get(MenuPairing, pairing_id)
    if item is None:
        raise HTTPException(404, "Pairing not found.")
    source = item.menu_item_id
    await db.delete(item)
    await db.commit()
    await admin_index.queue_items(db, background, [source])
