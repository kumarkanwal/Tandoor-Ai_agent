"""Staff dashboard endpoints."""

import asyncio
import csv
import io
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.database.session import get_session_factory
from app.dependencies.database import get_session
from app.dependencies.staff_session import Staff
from app.models import (
    AuditLog,
    Branch,
    BusinessSetting,
    ChatMessage,
    ChatSession,
    CustomerOrder,
    MenuAvailability,
    MenuItem,
    MenuPairing,
    OrderItem,
    OrderNote,
    OrderStatusHistory,
    StaffSession,
    StaffUser,
    SupportTicket,
)
from app.schemas.menu_item import MenuItemCreate, MenuItemUpdate
from app.services import admin_index, business_settings, menu_cache, menu_images
from app.services import staff_auth as auth
from app.services.admin_reports import PKT, summarize
from app.services.cart import CartError
from app.services.orders import transition_order

router = APIRouter(prefix="/admin/panel", tags=["staff dashboard"])
DB = Annotated[AsyncSession, Depends(get_session)]
MANAGE = {"owner", "manager"}
ALL = {"owner", "manager", "kitchen"}


def scoped(actor, branch=None, roles=MANAGE):
    auth.authorize(actor, roles, branch)
    return actor.branch_id if actor.branch_id is not None else branch


def restrict(stmt, column, branch):
    return stmt.where(column == branch) if branch is not None else stmt


def kitchen_order(o):
    return {
        k: getattr(o, k)
        for k in (
            "id",
            "order_number",
            "reference",
            "branch_id",
            "order_type",
            "fulfillment",
            "status",
            "placed_at",
            "party_size",
            "special_instructions",
            "is_demo",
        )
    }


async def find_order(db, id, actor, roles=ALL, lock=False):
    q = select(CustomerOrder).where(CustomerOrder.id == id)
    if actor.role == "kitchen":
        q = q.where(
            CustomerOrder.status.in_(["placed", "accepted", "preparing", "ready"])
        )
    if lock:
        q = q.with_for_update()
    o = await db.scalar(q)
    if not o:
        raise HTTPException(404, "Order not found.")
    auth.authorize(actor, roles, o.branch_id)
    return o


def record(db, actor, action, entity, id=None, details=None):
    auth.audit(db, actor, action, entity, id, details)


async def changed(db, actor, action, entity, id=None, details=None):
    record(db, actor, action, entity, id, details)
    await db.commit()


async def menu_changed(db, actor, action, id, code, background):
    await changed(db, actor, action, "menu", id)
    menu_cache.invalidate()
    await menu_cache.refresh()
    if code:
        background.add_task(admin_index.reindex, code)


@router.get("/branches")
async def branches(db: DB, actor: Staff):
    auth.authorize(actor, ALL)
    return list(
        await db.scalars(
            restrict(
                select(Branch).where(Branch.is_active.is_(True)),
                Branch.id,
                actor.branch_id,
            )
        )
    )


@router.get("/orders")
async def orders(
    db: DB,
    actor: Staff,
    branch: int | None = None,
    status: str | None = None,
    type: str | None = None,
    start: date | None = None,
    end: date | None = None,
    search: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    live: bool = False,
):
    b = scoped(actor, branch, ALL)
    q = restrict(select(CustomerOrder), CustomerOrder.branch_id, b)
    if live:
        q = q.where(
            CustomerOrder.status.in_(
                [
                    "placed",
                    "accepted",
                    "preparing",
                    "ready",
                    "served",
                    "picked_up",
                    "out_for_delivery",
                    "delivered",
                ]
            )
        )
    if actor.role == "kitchen":
        q = q.where(
            CustomerOrder.status.in_(["placed", "accepted", "preparing", "ready"])
        )
    if status:
        q = q.where(CustomerOrder.status == status)
    if type:
        q = q.where(CustomerOrder.order_type == type)
    if start:
        q = q.where(
            CustomerOrder.placed_at >= datetime.combine(start, datetime.min.time(), PKT)
        )
    if end:
        q = q.where(
            CustomerOrder.placed_at
            < datetime.combine(end + timedelta(days=1), datetime.min.time(), PKT)
        )
    if search:
        q = q.where(
            or_(
                CustomerOrder.order_number.ilike("%" + search[:100] + "%"),
                CustomerOrder.phone.ilike("%" + search[:100] + "%"),
            )
        )
    q = (
        q.order_by(
            CustomerOrder.is_demo.asc(),
            func.coalesce(CustomerOrder.placed_at, CustomerOrder.created_at).desc(),
            CustomerOrder.id.desc(),
        )
        if live
        else q.order_by(
            func.coalesce(CustomerOrder.placed_at, CustomerOrder.created_at).desc(),
            CustomerOrder.id.desc(),
        )
    )
    rows = list(await db.scalars(q.limit(limit)))
    return [kitchen_order(o) for o in rows] if actor.role == "kitchen" else rows


@router.get("/orders/stream")
async def stream(request: Request, db: DB, actor: Staff, branch: int | None = None):
    b = scoped(actor, branch, ALL)

    async def events():
        last = None
        while not await request.is_disconnected():
            async with get_session_factory()() as session:
                try:
                    await auth.authenticate(session, request)
                except HTTPException:
                    return
                rows = list(
                    await session.execute(
                        restrict(
                            select(
                                CustomerOrder.id,
                                CustomerOrder.status,
                                CustomerOrder.updated_at,
                            ),
                            CustomerOrder.branch_id,
                            b,
                        )
                        .order_by(CustomerOrder.id.desc())
                        .limit(100)
                    )
                )
                signature = str(rows)
                if signature != last:
                    yield (
                        "event: orders\ndata: " + json.dumps({"changed": True}) + "\n\n"
                    )
                    last = signature
                else:
                    yield ": heartbeat\n\n"
            await asyncio.sleep(5)

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/orders/{id}")
async def order_detail(id: int, db: DB, actor: Staff):
    o = await find_order(db, id, actor)
    return {
        "order": kitchen_order(o) if actor.role == "kitchen" else o,
        "lines": list(
            await db.scalars(select(OrderItem).where(OrderItem.order_id == id))
        ),
        "history": list(
            await db.scalars(
                select(OrderStatusHistory)
                .where(OrderStatusHistory.order_id == id)
                .order_by(OrderStatusHistory.id)
            )
        ),
        "notes": []
        if actor.role == "kitchen"
        else list(
            await db.scalars(
                select(OrderNote).where(OrderNote.order_id == id).order_by(OrderNote.id)
            )
        ),
    }


class StatusBody(BaseModel):
    status: str = Field(max_length=30)
    note: str | None = Field(default=None, max_length=2000)


@router.patch("/orders/{id}/status")
async def status(id: int, body: StatusBody, db: DB, actor: Staff):
    o = await find_order(db, id, actor, lock=True)
    if actor.role == "kitchen" and body.status not in {"preparing", "ready"}:
        raise HTTPException(403, "Kitchen may only start preparation or mark ready.")
    if body.status == "cancelled" and not (body.note or "").strip():
        raise HTTPException(422, "Cancellation requires a reason.")
    try:
        transition_order(db, o, body.status, "staff", body.note)
    except CartError as exc:
        raise HTTPException(409, str(exc)) from exc
    await changed(db, actor, "status", "order", id, {"status": body.status})
    return kitchen_order(o) if actor.role == "kitchen" else o


class NoteBody(BaseModel):
    note: str = Field(min_length=1, max_length=2000)


@router.post("/orders/{id}/notes")
async def note(id: int, body: NoteBody, db: DB, actor: Staff):
    await find_order(db, id, actor, MANAGE)
    db.add(OrderNote(order_id=id, staff_user_id=actor.id, note=body.note))
    await changed(db, actor, "note", "order", id)
    return {"ok": True}


@router.get("/menu")
async def menu(db: DB, actor: Staff, branch: int | None = None):
    b = scoped(actor, branch)
    items = list(await db.scalars(select(MenuItem).order_by(MenuItem.menu_code)))
    avail = list(
        await db.scalars(
            restrict(select(MenuAvailability), MenuAvailability.branch_id, b)
        )
    )
    pairs = list(await db.scalars(select(MenuPairing)))
    return {"items": items, "availability": avail, "pairings": pairs}


@router.post("/menu")
async def create_menu(
    body: MenuItemCreate, db: DB, actor: Staff, background: BackgroundTasks
):
    scoped(actor)
    if actor.branch_id is not None:
        raise HTTPException(403, "Global menu changes require an all-branch account.")
    if await db.scalar(select(MenuItem.id).where(MenuItem.menu_code == body.menu_code)):
        raise HTTPException(409, "Menu code already exists.")
    item = MenuItem(**body.model_dump())
    db.add(item)
    await db.flush()
    for b in await db.scalars(select(Branch).where(Branch.is_active.is_(True))):
        db.add(
            MenuAvailability(branch_id=b.id, menu_item_id=item.id, is_available=True)
        )
    await menu_changed(db, actor, "create", item.id, item.menu_code, background)
    return item


@router.patch("/menu/{id}")
async def update_menu(
    id: int, body: MenuItemUpdate, db: DB, actor: Staff, background: BackgroundTasks
):
    scoped(actor)
    if actor.branch_id is not None:
        raise HTTPException(403, "Global menu changes require an all-branch account.")
    item = await db.get(MenuItem, id)
    if not item:
        raise HTTPException(404, "Dish not found.")
    fields = body.model_dump(exclude_unset=True)
    if "menu_code" in fields:
        raise HTTPException(422, "Menu codes cannot be changed.")
    for k, v in fields.items():
        setattr(item, k, v)
    await menu_changed(db, actor, "update", id, item.menu_code, background)
    return item


@router.delete("/menu/{id}")
async def delete_menu(id: int, db: DB, actor: Staff, background: BackgroundTasks):
    return await update_menu(id, MenuItemUpdate(is_active=False), db, actor, background)


@router.post("/menu/{id}/image")
async def image(
    id: int,
    db: DB,
    actor: Staff,
    background: BackgroundTasks,
    file: Annotated[UploadFile, File()],
):
    scoped(actor)
    if actor.branch_id is not None:
        raise HTTPException(403, "Global menu changes require an all-branch account.")
    item = await db.get(MenuItem, id)
    if not item:
        raise HTTPException(404, "Dish not found.")
    try:
        await menu_images.save_image(
            db, item, await file.read(menu_images.MAX_BYTES + 1)
        )
    except menu_images.ImageError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        await file.close()
    await menu_changed(db, actor, "image", id, item.menu_code, background)
    return {"image_url": item.image_url}


class Availability(BaseModel):
    branch_id: int = Field(gt=0)
    item_ids: list[int] = Field(default_factory=list, max_length=500)
    category: str | None = Field(default=None, max_length=120)
    available: bool


@router.post("/availability")
async def availability(
    body: Availability, db: DB, actor: Staff, background: BackgroundTasks
):
    scoped(actor, body.branch_id)
    if not await db.get(Branch, body.branch_id):
        raise HTTPException(404, "Branch not found.")
    q = select(MenuItem)
    if body.item_ids:
        q = q.where(MenuItem.id.in_(body.item_ids))
    elif body.category:
        q = q.where(MenuItem.category == body.category)
    else:
        raise HTTPException(422, "Select dishes or a category.")
    items = list(await db.scalars(q))
    for item in items:
        row = await db.scalar(
            select(MenuAvailability).where(
                MenuAvailability.branch_id == body.branch_id,
                MenuAvailability.menu_item_id == item.id,
            )
        )
        if row:
            row.is_available = body.available
        else:
            db.add(
                MenuAvailability(
                    branch_id=body.branch_id,
                    menu_item_id=item.id,
                    is_available=body.available,
                )
            )
    await changed(
        db,
        actor,
        "availability",
        "branch",
        body.branch_id,
        {"items": [i.id for i in items], "available": body.available},
    )
    menu_cache.invalidate()
    await menu_cache.refresh()
    for item in items:
        background.add_task(admin_index.reindex, item.menu_code)
    return {"updated": len(items)}


class PairBody(BaseModel):
    menu_item_id: int = Field(gt=0)
    paired_item_id: int = Field(gt=0)
    priority: int = 0


@router.post("/pairings")
async def pair(body: PairBody, db: DB, actor: Staff, background: BackgroundTasks):
    scoped(actor)
    if actor.branch_id is not None:
        raise HTTPException(403, "Global pairings require an all-branch account.")
    if (
        body.menu_item_id == body.paired_item_id
        or not await db.get(MenuItem, body.menu_item_id)
        or not await db.get(MenuItem, body.paired_item_id)
    ):
        raise HTTPException(422, "Select two different dishes.")
    exists = await db.scalar(
        select(MenuPairing).where(
            MenuPairing.menu_item_id == body.menu_item_id,
            MenuPairing.paired_item_id == body.paired_item_id,
        )
    )
    if exists:
        raise HTTPException(409, "Pairing already exists.")
    row = MenuPairing(**body.model_dump(), reason="Staff selection")
    db.add(row)
    await db.flush()
    await changed(db, actor, "create", "pairing", row.id)
    await admin_index.queue_items(db, background, [row.menu_item_id])
    menu_cache.invalidate()
    await menu_cache.refresh()
    return row


@router.delete("/pairings/{id}")
async def unpair(id: int, db: DB, actor: Staff, background: BackgroundTasks):
    scoped(actor)
    if actor.branch_id is not None:
        raise HTTPException(403, "Global pairings require an all-branch account.")
    row = await db.get(MenuPairing, id)
    if not row:
        raise HTTPException(404, "Pairing not found.")
    source = row.menu_item_id
    await db.delete(row)
    await changed(db, actor, "delete", "pairing", id)
    await admin_index.queue_items(db, background, [source])
    menu_cache.invalidate()
    await menu_cache.refresh()
    return {"ok": True}


@router.get("/reports")
async def reports(
    db: DB,
    actor: Staff,
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
    branch: int | None = None,
):
    b = scoped(actor, branch)
    if end < start or (end - start).days > 365:
        raise HTTPException(422, "Choose a range of up to 366 days.")
    previous = start - timedelta(days=(end - start).days + 1)
    q = restrict(
        select(CustomerOrder).where(
            CustomerOrder.placed_at
            >= datetime.combine(previous, datetime.min.time(), PKT),
            CustomerOrder.placed_at
            < datetime.combine(end + timedelta(days=1), datetime.min.time(), PKT),
        ),
        CustomerOrder.branch_id,
        b,
    )
    orders = list(await db.scalars(q))
    lines = (
        list(
            await db.scalars(
                select(OrderItem).where(OrderItem.order_id.in_([o.id for o in orders]))
            )
        )
        if orders
        else []
    )
    result = summarize(orders, lines, start, end)
    sessions = (
        select(func.count())
        .select_from(ChatSession)
        .where(
            ChatSession.status == "active",
            ChatSession.last_activity_at > datetime.now(UTC) - timedelta(minutes=15),
        )
    )
    result["active_chats"] = await db.scalar(
        restrict(sessions, ChatSession.branch_id, b)
    )
    msgq = restrict(
        select(ChatMessage.session_id, ChatMessage.created_at)
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(
            ChatMessage.role == "user",
            ChatMessage.created_at >= datetime.combine(start, datetime.min.time(), PKT),
            ChatMessage.created_at
            < datetime.combine(end + timedelta(days=1), datetime.min.time(), PKT),
        ),
        ChatSession.branch_id,
        b,
    )
    daily = {}
    for sid, when in await db.execute(msgq):
        daily.setdefault(str(when.astimezone(PKT).date()), set()).add(sid)
    for row in result["by_day"]:
        row["active_chats"] = len(daily.get(row["day"], set()))
    prior_now = datetime.now(UTC) - timedelta(days=1)
    prior_q = restrict(
        select(func.count(func.distinct(ChatMessage.session_id)))
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .where(
            ChatMessage.role == "user",
            ChatMessage.created_at >= prior_now - timedelta(minutes=15),
            ChatMessage.created_at < prior_now,
        ),
        ChatSession.branch_id,
        b,
    )
    result["previous_active_chats"] = await db.scalar(prior_q)

    return result


@router.get("/orders.csv")
async def export(
    db: DB,
    actor: Staff,
    start: Annotated[date, Query(alias="from")],
    end: Annotated[date, Query(alias="to")],
    branch: int | None = None,
):
    b = scoped(actor, branch)
    if end < start or (end - start).days > 365:
        raise HTTPException(422, "Choose a range of up to 366 days.")
    rows = await db.scalars(
        restrict(
            select(CustomerOrder).where(
                CustomerOrder.placed_at
                >= datetime.combine(start, datetime.min.time(), PKT),
                CustomerOrder.placed_at
                < datetime.combine(end + timedelta(days=1), datetime.min.time(), PKT),
            ),
            CustomerOrder.branch_id,
            b,
        )
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Order", "Branch", "Date", "Type", "Status", "Total", "Demo"])

    def safe(v):
        s = str(v or "")
        return "'" + s if s.startswith(("=", "+", "-", "@", "\t", "\r")) else s

    for o in rows:
        writer.writerow(
            [
                safe(o.order_number),
                o.branch_id,
                o.placed_at,
                o.order_type,
                o.status,
                o.total_pkr,
                o.is_demo,
            ]
        )
    return Response(
        buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="orders.csv"'},
    )


@router.get("/customers")
async def customers(db: DB, actor: Staff, branch: int | None = None):
    b = scoped(actor, branch)
    q = restrict(
        select(CustomerOrder).where(CustomerOrder.customer_id.is_not(None)),
        CustomerOrder.branch_id,
        b,
    )
    groups = {}
    for o in await db.scalars(q.order_by(CustomerOrder.id.desc())):
        g = groups.setdefault(
            o.customer_id,
            {
                "id": o.customer_id,
                "name": o.customer_name,
                "phone": o.phone if actor.role in MANAGE else "",
                "count": 0,
                "total": Decimal(0),
                "last": o.placed_at,
            },
        )
        g["count"] += 1
        if o.status != "cancelled":
            g["total"] += o.total_pkr
    return list(groups.values())


@router.get("/customers/{id}")
async def customer(id: int, db: DB, actor: Staff, branch: int | None = None):
    b = scoped(actor, branch)
    rows = list(
        await db.scalars(
            restrict(
                select(CustomerOrder).where(CustomerOrder.customer_id == id),
                CustomerOrder.branch_id,
                b,
            ).order_by(CustomerOrder.id.desc())
        )
    )
    if not rows:
        raise HTTPException(404, "Customer not found.")
    lines = list(
        await db.scalars(
            select(OrderItem).where(OrderItem.order_id.in_([o.id for o in rows]))
        )
    )
    counts = {}
    for l in lines:
        counts[l.item_name] = counts.get(l.item_name, 0) + l.quantity
    return {
        "orders": rows,
        "favourites": sorted(counts.items(), key=lambda x: -x[1])[:5],
    }


@router.get("/conversations")
async def conversations(db: DB, actor: Staff, branch: int | None = None):
    b = scoped(actor, branch)
    return list(
        await db.scalars(
            restrict(select(ChatSession), ChatSession.branch_id, b)
            .order_by(ChatSession.created_at.desc())
            .limit(200)
        )
    )


@router.get("/conversations/{id}")
async def conversation(id: UUID, db: DB, actor: Staff):
    s = await db.get(ChatSession, id)
    if not s:
        raise HTTPException(404, "Conversation not found.")
    scoped(actor, s.branch_id)
    if actor.branch_id and not s.branch_id:
        raise HTTPException(403, "Unassigned conversation.")
    return list(
        await db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == id)
            .order_by(ChatMessage.created_at, ChatMessage.id)
        )
    )


@router.get("/tickets")
async def tickets(db: DB, actor: Staff, branch: int | None = None):
    b = scoped(actor, branch)
    q = select(SupportTicket).join(
        ChatSession, ChatSession.id == SupportTicket.session_id
    )
    return list(
        await db.scalars(
            restrict(q, ChatSession.branch_id, b).order_by(SupportTicket.id.desc())
        )
    )


class TicketBody(BaseModel):
    status: Literal["open", "resolved"] | None = None
    assigned_to: int | None = None


@router.patch("/tickets/{id}")
async def ticket(id: int, body: TicketBody, db: DB, actor: Staff):
    row = await db.get(SupportTicket, id)
    if not row:
        raise HTTPException(404, "Ticket not found.")
    s = await db.get(ChatSession, row.session_id)
    if actor.branch_id and s.branch_id != actor.branch_id:
        raise HTTPException(403, "Outside branch.")
    scoped(actor)
    if body.status is not None:
        row.status = body.status
    if "assigned_to" in body.model_fields_set:
        if body.assigned_to is not None:
            assignee = await db.get(StaffUser, body.assigned_to)
            if (
                not assignee
                or not assignee.is_active
                or assignee.role not in MANAGE
                or (
                    assignee.branch_id is not None and assignee.branch_id != s.branch_id
                )
            ):
                raise HTTPException(422, "Choose a manager for this branch.")
        row.assigned_to = body.assigned_to
    await changed(
        db, actor, "update", "ticket", id, body.model_dump(exclude_unset=True)
    )
    return row


def owner(actor):
    auth.authorize(actor, {"owner"})


@router.get("/staff")
async def staff(db: DB, actor: Staff):
    owner(actor)
    return [
        auth.public_user(u) | {"is_active": u.is_active}
        for u in await db.scalars(select(StaffUser).order_by(StaffUser.id))
    ]


class StaffBody(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=254)
    role: Literal["owner", "manager", "kitchen"]
    branch_id: int | None = None
    is_active: bool = True


async def validate_staff(db, role, branch):
    if role == "kitchen" and branch is None:
        raise HTTPException(422, "Kitchen staff need a branch.")
    if role == "owner" and branch is not None:
        raise HTTPException(422, "Owners cover all branches.")
    if branch is not None and not await db.get(Branch, branch):
        raise HTTPException(422, "Unknown branch.")


@router.post("/staff")
async def create_staff(body: StaffBody, db: DB, actor: Staff):
    import secrets

    owner(actor)
    await validate_staff(db, body.role, body.branch_id)
    email = body.email.strip().lower()
    if "@" not in email:
        raise HTTPException(422, "Invalid email.")
    if await db.scalar(select(StaffUser.id).where(StaffUser.email == email)):
        raise HTTPException(409, "Email already exists.")
    password = secrets.token_urlsafe(24)
    user = StaffUser(
        **(body.model_dump() | {"email": email}),
        password_hash=await auth.hash_password(password),
    )
    db.add(user)
    await db.flush()
    await changed(db, actor, "create", "staff", user.id)
    return {"user": auth.public_user(user), "temporary_password": password}


@router.patch("/staff/{id}")
async def edit_staff(id: int, body: StaffBody, db: DB, actor: Staff):
    owner(actor)
    user = await db.get(StaffUser, id)
    if not user:
        raise HTTPException(404, "Staff not found.")
    if id == actor.id and (body.role != "owner" or not body.is_active):
        raise HTTPException(422, "Cannot deactivate or demote your own account.")
    await validate_staff(db, body.role, body.branch_id)
    for k, v in body.model_dump(exclude={"email"}).items():
        setattr(user, k, v)
    await db.execute(delete(StaffSession).where(StaffSession.staff_user_id == id))
    await changed(db, actor, "update", "staff", id)
    return auth.public_user(user)


@router.post("/staff/{id}/reset")
async def reset(id: int, db: DB, actor: Staff):
    import secrets

    owner(actor)
    user = await db.get(StaffUser, id)
    if not user:
        raise HTTPException(404, "Staff not found.")
    password = secrets.token_urlsafe(24)
    user.password_hash = await auth.hash_password(password)
    user.must_change_password = True
    user.failed_attempts = 0
    user.locked_until = None
    await db.execute(delete(StaffSession).where(StaffSession.staff_user_id == id))
    await changed(db, actor, "reset_password", "staff", id)
    return {"temporary_password": password}


@router.get("/settings")
async def settings(db: DB, actor: Staff):
    owner(actor)
    config = get_settings()
    values = {k: str(getattr(config, k.lower())) for k in business_settings.NUMERIC}
    values["GREETING"] = business_settings.GREETING
    return values | {s.key: s.value for s in await db.scalars(select(BusinessSetting))}


class SettingBody(BaseModel):
    value: str = Field(min_length=1, max_length=2000)


@router.put("/settings/{key}")
async def setting(key: str, body: SettingBody, db: DB, actor: Staff):
    owner(actor)
    business_settings.validate(key, body.value)
    row = await db.get(BusinessSetting, key)
    if not row:
        row = BusinessSetting(key=key, value=body.value)
        db.add(row)
    row.value = body.value
    row.updated_by = actor.id
    await changed(db, actor, "update", "setting", key)
    await business_settings.refresh(db)
    return {"key": key, "value": body.value}


@router.get("/audit")
async def audit_log(
    db: DB, actor: Staff, entity: str | None = None, action: str | None = None
):
    owner(actor)
    q = select(AuditLog)
    if entity:
        q = q.where(AuditLog.entity == entity)
    if action:
        q = q.where(AuditLog.action == action)
    return list(await db.scalars(q.order_by(AuditLog.id.desc()).limit(500)))


@router.get("/assignees")
async def assignees(db: DB, actor: Staff):
    scoped(actor)
    q = select(StaffUser).where(
        StaffUser.is_active.is_(True), StaffUser.role.in_(MANAGE)
    )
    if actor.branch_id is not None:
        q = q.where(
            or_(StaffUser.branch_id.is_(None), StaffUser.branch_id == actor.branch_id)
        )
    return [
        {"id": u.id, "name": u.name, "branch_id": u.branch_id}
        for u in await db.scalars(q)
    ]


@router.put("/pairings/{id}")
async def edit_pairing(
    id: int, body: PairBody, db: DB, actor: Staff, background: BackgroundTasks
):
    scoped(actor)
    if actor.branch_id is not None:
        raise HTTPException(403, "Global pairings require an all-branch account.")
    row = await db.get(MenuPairing, id)
    if not row:
        raise HTTPException(404, "Pairing not found.")
    if (
        body.menu_item_id == body.paired_item_id
        or not await db.get(MenuItem, body.menu_item_id)
        or not await db.get(MenuItem, body.paired_item_id)
    ):
        raise HTTPException(422, "Select two different dishes.")
    duplicate = await db.scalar(
        select(MenuPairing.id).where(
            MenuPairing.menu_item_id == body.menu_item_id,
            MenuPairing.paired_item_id == body.paired_item_id,
            MenuPairing.id != id,
        )
    )
    if duplicate:
        raise HTTPException(409, "Pairing already exists.")
    old_source = row.menu_item_id
    for k, v in body.model_dump().items():
        setattr(row, k, v)
    await changed(db, actor, "update", "pairing", id)
    await admin_index.queue_items(db, background, [old_source, row.menu_item_id])
    menu_cache.invalidate()
    await menu_cache.refresh()
    return row
