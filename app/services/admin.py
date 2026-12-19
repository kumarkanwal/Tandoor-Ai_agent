"""Operations for staff order, ticket and pairing management."""

from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Branch,
    ChatMessage,
    ChatSession,
    CustomerOrder,
    MenuPairing,
    OrderItem,
    OrderStatusHistory,
    SupportTicket,
)
from app.services.cart import CartError
from app.services.orders import transition_order


async def list_orders(
    db: AsyncSession,
    branch: str | None,
    status: str | None,
    day: date | None,
    limit: int,
    offset: int,
    branch_id: int | None = None,
    kitchen: bool = False,
):
    stmt = select(CustomerOrder)
    if branch_id is not None:
        stmt = stmt.where(CustomerOrder.branch_id == branch_id)
    if kitchen:
        stmt = stmt.where(
            CustomerOrder.status.in_(["placed", "accepted", "preparing", "ready"])
        )
    if branch:
        stmt = stmt.join(Branch, Branch.id == CustomerOrder.branch_id).where(
            (Branch.branch_code.ilike(f"%{branch}%"))
            | (Branch.name.ilike(f"%{branch}%"))
        )
    if status:
        stmt = stmt.where(CustomerOrder.status == status)
    if day:
        start = datetime.combine(day, time.min, tzinfo=UTC)
        stmt = stmt.where(
            CustomerOrder.placed_at >= start,
            CustomerOrder.placed_at < start + timedelta(days=1),
        )
    return list(
        (
            await db.scalars(
                stmt.order_by(CustomerOrder.id.desc()).offset(offset).limit(limit)
            )
        ).all()
    )


async def order_details(db: AsyncSession, order_id: int):
    order = await db.get(CustomerOrder, order_id)
    if not order:
        return None
    items = list(
        (
            await db.scalars(select(OrderItem).where(OrderItem.order_id == order_id))
        ).all()
    )
    history = list(
        (
            await db.scalars(
                select(OrderStatusHistory)
                .where(OrderStatusHistory.order_id == order_id)
                .order_by(OrderStatusHistory.id)
            )
        ).all()
    )
    return {"order": order, "lines": items, "history": history}


async def update_status(db: AsyncSession, order_id: int, status: str, note: str | None):
    order = await db.scalar(
        select(CustomerOrder).where(CustomerOrder.id == order_id).with_for_update()
    )
    if order is None:
        return None
    transition_order(db, order, status, "staff", note)
    await db.commit()
    return order


async def list_tickets(
    db: AsyncSession,
    status: str | None,
    limit: int,
    offset: int,
    branch_id: int | None = None,
):
    stmt = select(SupportTicket)
    if branch_id is not None:
        stmt = stmt.join(ChatSession, ChatSession.id == SupportTicket.session_id).where(
            ChatSession.branch_id == branch_id
        )
    if status:
        stmt = stmt.where(SupportTicket.status == status)
    return list(
        (
            await db.scalars(
                stmt.order_by(SupportTicket.id.desc()).offset(offset).limit(limit)
            )
        ).all()
    )


async def update_ticket(db: AsyncSession, ticket_id: int, status: str):
    ticket = await db.get(SupportTicket, ticket_id)
    if ticket is None:
        return None
    ticket.status = status
    await db.commit()
    return ticket


async def session_messages(db: AsyncSession, session_id: UUID):
    return list(
        (
            await db.scalars(
                select(ChatMessage)
                .where(ChatMessage.session_id == session_id)
                .order_by(ChatMessage.created_at, ChatMessage.id)
            )
        ).all()
    )


async def save_pairing(db: AsyncSession, pairing: MenuPairing):
    if pairing.menu_item_id == pairing.paired_item_id:
        raise CartError("An item cannot be paired with itself.")
    try:
        db.add(pairing)
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise CartError(
            "Pairing already exists or references an unknown item."
        ) from exc
    return pairing
