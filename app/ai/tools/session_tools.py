"""Tools scoped to a server-owned chat session."""

import re
from dataclasses import dataclass
from datetime import datetime
from math import ceil

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.retriever import search_documents
from app.core.config import Settings
from app.models import (
    Branch,
    ChatSession,
    Ingredient,
    MenuAvailability,
    MenuItem,
    MenuPairing,
    RecipeItem,
)
from app.services import cart, menu_cache


@dataclass
class ToolContext:
    session: ChatSession
    db: AsyncSession
    settings: Settings
    explicit_confirmation: bool = False
    confirmed_version: int | None = None
    confirmed_fingerprint: str | None = None
    clarify_only: bool = False


def available(query, branch_id):
    if branch_id is not None:
        query = query.join(
            MenuAvailability, MenuAvailability.menu_item_id == MenuItem.id
        ).where(
            MenuAvailability.branch_id == branch_id,
            MenuAvailability.is_available.is_(True),
        )
    return query.where(MenuItem.is_active.is_(True))


def describe(item: MenuItem) -> dict:
    return {
        "name": item.name,
        "code": item.menu_code,
        "price_pkr": item.price_pkr,
        "serves_persons": item.serves_persons,
        "prep_time_minutes": item.prep_time_minutes,
        "course": item.course,
        "spice_level": item.spice_level,
        "vegetarian": item.is_vegetarian,
        "image_url": item.image_url,
    }


async def search_menu(
    ctx: ToolContext,
    query: str,
    max_price_pkr: float | None = None,
    min_spice: int | None = None,
    vegetarian: bool | None = None,
    course: str | None = None,
):
    documents = await search_documents(
        ctx.db, query, limit=25, document_type="menu_item"
    )
    titles = [doc["title"] for doc in documents]
    if menu_cache.snapshot is not None:
        items = menu_cache.snapshot.for_branch(ctx.session.branch_id)
        items = [
            item
            for item in items
            if (
                max_price_pkr is None
                or item.price_pkr is not None
                and item.price_pkr <= max_price_pkr
            )
            and (
                min_spice is None
                or item.spice_level is not None
                and item.spice_level >= min_spice
            )
            and (vegetarian is None or item.is_vegetarian == vegetarian)
            and (not course or item.course == course)
        ]
        matched = [item for item in items if item.name in titles]
        matched.sort(key=lambda item: titles.index(item.name))
        if len(matched) < 3 and any(
            v is not None for v in (max_price_pkr, min_spice, vegetarian, course)
        ):
            matched.extend(item for item in items if item.name not in titles)
        return [describe(item) for item in matched[:25]]
    stmt = available(select(MenuItem), ctx.session.branch_id)
    if max_price_pkr is not None:
        stmt = stmt.where(MenuItem.price_pkr <= max_price_pkr)
    if min_spice is not None:
        stmt = stmt.where(MenuItem.spice_level >= min_spice)
    if vegetarian is not None:
        stmt = stmt.where(MenuItem.is_vegetarian == vegetarian)
    if course:
        stmt = stmt.where(MenuItem.course == course)
    items = list((await ctx.db.scalars(stmt)).all())
    matching = [item for item in items if item.name in titles]
    matching.sort(key=lambda item: titles.index(item.name))
    if len(matching) < 3 and any(
        v is not None for v in (max_price_pkr, min_spice, vegetarian, course)
    ):
        matching.extend(item for item in items if item.name not in titles)
    return [describe(item) for item in matching[:25]]


async def get_featured_items(ctx: ToolContext, course: str | None = None):
    if menu_cache.snapshot is not None:
        return [
            describe(item)
            for item in menu_cache.snapshot.for_branch(ctx.session.branch_id)
            if item.is_featured and (not course or item.course == course)
        ][:25]
    stmt = available(
        select(MenuItem).where(MenuItem.is_featured.is_(True)), ctx.session.branch_id
    )
    if course:
        stmt = stmt.where(MenuItem.course == course)
    return [describe(item) for item in (await ctx.db.scalars(stmt.limit(25))).all()]


async def get_menu_item(ctx: ToolContext, name: str):
    item = await cart.resolve_item(ctx.db, name, ctx.session.branch_id)
    names = (
        await ctx.db.scalars(
            select(Ingredient.name)
            .join(RecipeItem, RecipeItem.ingredient_id == Ingredient.id)
            .where(RecipeItem.menu_item_id == item.id)
        )
    ).all()
    return {
        **describe(item),
        "ingredients": list(names),
        "allergy_note": "Please confirm ingredients with staff.",
    }


async def get_pairings(ctx: ToolContext, item: str):
    if menu_cache.snapshot is not None:
        items = menu_cache.snapshot.for_branch(ctx.session.branch_id)
        choices = [
            entry
            for entry in items
            if item.casefold() in entry.name.casefold()
            or item.casefold() == entry.menu_code.casefold()
        ]
        exact = [
            entry
            for entry in choices
            if item.casefold() in (entry.name.casefold(), entry.menu_code.casefold())
        ]
        if len(exact) == 1:
            choices = exact
        if len(choices) != 1:
            raise cart.CartError("Please choose an available menu item.")
        by_id = {entry.id: entry for entry in items}
        return [
            describe(by_id[paired_id])
            for source_id, paired_id, _ in menu_cache.snapshot.pairings
            if source_id == choices[0].id and paired_id in by_id
        ]
    selected = await cart.resolve_item(ctx.db, item, ctx.session.branch_id)
    stmt = (
        select(MenuItem)
        .join(MenuPairing, MenuPairing.paired_item_id == MenuItem.id)
        .where(MenuPairing.menu_item_id == selected.id)
        .order_by(MenuPairing.priority)
    )
    return [
        describe(row)
        for row in (await ctx.db.scalars(available(stmt, ctx.session.branch_id))).all()
    ]


async def check_serving(
    ctx: ToolContext, item: str, quantity: int, party_size: int | None = None
):
    selected = await cart.resolve_item(ctx.db, item, ctx.session.branch_id)
    people = party_size or ctx.session.party_size
    if not people or people < 1 or quantity < 1:
        raise cart.CartError("Please provide the party size and a positive quantity.")
    return serving(selected.serves_persons, quantity, people)


def serving(portion, quantity, people):
    return {
        "serves": portion * quantity,
        "party_size": people,
        "enough": portion * quantity >= people,
        "suggested_quantity": ceil(people / portion),
    }


def normalize_order_type(value: str) -> str:
    normalized = re.sub(r"[\s-]+", "_", value.strip().casefold())
    aliases = {
        "dine_in": "dine_in",
        "dinein": "dine_in",
        "table": "dine_in",
        "table_par": "dine_in",
        "takeaway": "takeaway",
        "take_away": "takeaway",
        "pickup": "takeaway",
        "pick_up": "takeaway",
        "parcel": "takeaway",
        "le_jayenge": "takeaway",
        "delivery": "delivery",
        "home_delivery": "delivery",
        "deliver": "delivery",
        "ghar_par": "delivery",
    }
    try:
        return aliases[normalized]
    except KeyError as exc:
        raise cart.CartError("Choose dine_in, takeaway, or delivery.") from exc


def normalize_branch_code(value: str) -> str | None:
    normalized = re.sub(r"[^a-z0-9]+", " ", value.strip().casefold()).strip()
    aliases = {
        "pechs": "UTG-KHI-001",
        "pechs branch": "UTG-KHI-001",
        "branch pechs": "UTG-KHI-001",
        "utg khi 001": "UTG-KHI-001",
        "gulshan": "UTG-KHI-002",
        "gulshan branch": "UTG-KHI-002",
        "branch gulshan": "UTG-KHI-002",
        "gulshan e iqbal": "UTG-KHI-002",
        "gulshan e iqbal branch": "UTG-KHI-002",
        "utg khi 002": "UTG-KHI-002",
    }
    return aliases.get(normalized)


async def set_order_details(
    ctx: ToolContext,
    order_type: str | None = None,
    branch: str | None = None,
    party_size: int | None = None,
    scheduled_for: str | None = None,
):
    if order_type is not None:
        order_type = normalize_order_type(order_type)
    if party_size is not None and not 1 <= party_size <= 100:
        raise cart.CartError("Please provide a party size from 1 to 100.")
    parsed_time = None
    if scheduled_for:
        try:
            parsed_time = datetime.fromisoformat(scheduled_for)
            if parsed_time.tzinfo is None:
                raise ValueError
        except ValueError as exc:
            raise cart.CartError(
                "Please provide a scheduled time with a timezone."
            ) from exc
    branch_record = None
    if branch is not None:
        branch = branch.strip()
        if not branch:
            raise cart.CartError("Please choose one of the listed branches.")
        branch_code = normalize_branch_code(branch)
        branch_filter = (
            Branch.branch_code == branch_code
            if branch_code
            else (
                Branch.name.ilike(f"%{branch}%")
                | Branch.branch_code.ilike(f"%{branch}%")
            )
        )
        rows = list(
            (
                await ctx.db.scalars(
                    select(Branch).where(
                        Branch.is_active.is_(True),
                        branch_filter,
                    )
                )
            ).all()
        )
        if len(rows) != 1:
            raise cart.CartError("Please choose one of the listed branches.")
        branch_record = rows[0]
    changed = False
    for key, value in (
        ("order_type", order_type),
        ("party_size", party_size),
        ("scheduled_for", parsed_time),
        ("branch_id", branch_record.id if branch_record else None),
    ):
        if value is not None and getattr(ctx.session, key) != value:
            setattr(ctx.session, key, value)
            changed = True
    if changed:
        ctx.session.cart_version += 1
    await ctx.db.flush()
    return {
        "order_type": ctx.session.order_type,
        "branch_id": ctx.session.branch_id,
        "party_size": ctx.session.party_size,
        "scheduled_for": ctx.session.scheduled_for,
    }


async def add_to_cart(
    ctx: ToolContext, item: str, quantity: int, note: str | None = None
):
    if not ctx.session.order_type or not ctx.session.branch_id:
        if type(quantity) is not int or not 1 <= quantity <= 20:
            raise cart.CartError("Please choose a quantity from 1 to 20.")
        entry = {"item": item, "quantity": quantity, "note": note}
        if entry not in ctx.session.pending_items:
            ctx.session.pending_items = [*ctx.session.pending_items, entry]
        return {
            "pending": item,
            "missing": "order_type" if not ctx.session.order_type else "branch",
        }
    return await cart.change_cart(ctx.db, ctx.session, item, quantity, note, "add")


async def update_cart_item(
    ctx: ToolContext, item: str, quantity: int | None = None, note: str | None = None
):
    if quantity is None:
        from app.models import CartItem

        selected = await cart.resolve_item(ctx.db, item, active_only=False)
        current = await ctx.db.scalar(
            select(CartItem).where(
                CartItem.session_id == ctx.session.id,
                CartItem.menu_item_id == selected.id,
            )
        )
        if current is None or note is None:
            raise cart.CartError(
                "Choose an item in the cart and provide a quantity or note."
            )
        quantity = current.quantity
    return await cart.change_cart(ctx.db, ctx.session, item, quantity, note, "update")


async def remove_from_cart(ctx: ToolContext, item: str):
    return await cart.change_cart(ctx.db, ctx.session, item, 0, None, "update")


async def view_cart(ctx: ToolContext):
    return await cart.view_cart(ctx.db, ctx.session, ctx.settings)


async def record_suggestion(ctx: ToolContext, kind: str, accepted: bool):
    if kind not in {"pairing", "starter", "drink", "free_delivery"}:
        raise cart.CartError("Unknown suggestion type.")
    offered = dict(ctx.session.suggestions_offered or {})
    if kind in offered and not (accepted and offered[kind] is False):
        raise cart.CartError("This suggestion has already been offered.")
    offered[kind] = accepted
    ctx.session.suggestions_offered = offered
    await ctx.db.flush()
    return {"recorded": kind, "accepted": accepted}


async def set_customer_details(
    ctx: ToolContext,
    name: str | None = None,
    phone: str | None = None,
    delivery_address: str | None = None,
    landmark: str | None = None,
    special_instructions: str | None = None,
):
    from app.services import orders

    return await orders.set_customer_details(
        ctx.db,
        ctx.session,
        name,
        phone,
        delivery_address,
        landmark,
        special_instructions,
    )


async def review_order(ctx: ToolContext):
    from app.services import orders

    return await orders.review_order(ctx.db, ctx.session, ctx.settings)


async def place_order(ctx: ToolContext, confirmation_token: str):
    from app.services import orders

    if (
        ctx.session.review_version != ctx.confirmed_version
        or ctx.session.review_fingerprint != ctx.confirmed_fingerprint
    ):
        raise cart.CartError("The review changed; please confirm the latest bill.")
    return await orders.place_order(
        ctx.db, ctx.session, ctx.settings, confirmation_token, ctx.explicit_confirmation
    )


async def get_order_status(ctx: ToolContext, order_number: str, phone: str):
    from app.models import CustomerOrder
    from app.services.orders import mask_phone, normalize_phone

    phone = normalize_phone(phone)
    order = await ctx.db.scalar(
        select(CustomerOrder).where(
            CustomerOrder.order_number == order_number.strip().upper(),
            CustomerOrder.phone == phone,
        )
    )
    if not order:
        raise cart.CartError("Order not found with those details.")
    return {
        "order_number": order.order_number,
        "status": order.status,
        "phone": mask_phone(order.phone),
        "total": order.total_pkr,
    }


async def cancel_order(ctx: ToolContext, order_number: str, phone: str, reason: str):
    from app.services.orders import cancel_order as cancel

    return await cancel(ctx.db, ctx.session, order_number, phone, reason)


async def create_support_ticket(
    ctx: ToolContext, type: str, message: str, order_number: str | None = None
):
    from app.models import CustomerOrder, SupportTicket

    if type not in {"complaint", "feedback", "staff_help", "bulk_order"}:
        raise cart.CartError("Choose a valid support request type.")
    if not message.strip() or len(message) > 2000:
        raise cart.CartError("Please provide a short description for staff.")
    order_id = None
    if order_number:
        order = await ctx.db.scalar(
            select(CustomerOrder).where(
                CustomerOrder.order_number == order_number.strip().upper(),
                CustomerOrder.session_id == ctx.session.id,
            )
        )
        if not order:
            raise cart.CartError("That order was not found in this session.")
        order_id = order.id
    ticket = SupportTicket(
        session_id=ctx.session.id, order_id=order_id, type=type, message=message.strip()
    )
    ctx.db.add(ticket)
    await ctx.db.flush()
    return {
        "ticket_id": ticket.id,
        "status": ticket.status,
        "message": "Your request has been recorded for staff review.",
    }
