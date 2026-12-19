"""Review and place orders using server-owned prices and confirmation state."""

import hashlib
import hmac
import json
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.models import (
    Branch,
    BranchOrderCounter,
    CartItem,
    ChatSession,
    Customer,
    CustomerOrder,
    MenuAvailability,
    MenuItem,
    OrderItem,
    OrderStatusHistory,
    SupportTicket,
)
from app.services.cart import CartError, view_cart


class DeliveryMinimumError(CartError):
    def __init__(self, minimum):
        super().__init__("Delivery minimum not met.")
        self.minimum = minimum


def normalize_phone(phone: str) -> str:
    compact = re.sub(r"[\s-]", "", phone)
    if re.fullmatch(r"03\d{9}", compact):
        compact = "+92" + compact[1:]
    if not re.fullmatch(r"\+923\d{9}", compact):
        raise CartError("Please enter a valid phone number, for example 03XX-XXXXXXX.")
    return compact


def mask_phone(phone: str) -> str:
    return phone[:3] + "******" + phone[-4:]


def mask_phone_in_text(text: str) -> str:
    pattern = r"(?<!\d)(?:\+92|0)3(?:[\s-]?\d){9}(?!\d)"

    def mask(match: re.Match) -> str:
        try:
            return mask_phone(normalize_phone(match.group()))
        except CartError:
            return "[phone hidden]"

    return re.sub(pattern, mask, text)


def confirmation_token(session: ChatSession, settings: Settings) -> str:
    if (
        not settings.order_token_secret
        or not session.review_fingerprint
        or session.review_version is None
    ):
        raise CartError("Order review is unavailable; please review again.")
    message = f"{session.id}:{session.review_version}:{session.review_fingerprint}"
    return hmac.new(
        settings.order_token_secret.get_secret_value().encode(),
        message.encode(),
        hashlib.sha256,
    ).hexdigest()


async def set_customer_details(
    db: AsyncSession,
    session: ChatSession,
    name: str | None = None,
    phone: str | None = None,
    delivery_address: str | None = None,
    landmark: str | None = None,
    special_instructions: str | None = None,
) -> dict:
    if name is not None and (not name.strip() or len(name.strip()) > 120):
        raise CartError("Please provide a name of up to 120 characters.")
    normalized = normalize_phone(phone) if phone is not None else None
    for value in (delivery_address, landmark, special_instructions):
        if value is not None and len(value) > 500:
            raise CartError("Please keep details within 500 characters.")
    for key, value in (
        ("draft_name", name.strip() if name is not None else None),
        ("draft_phone", normalized),
        ("delivery_address", delivery_address),
        ("landmark", landmark),
        ("special_instructions", special_instructions),
    ):
        if value is not None and getattr(session, key) != value:
            setattr(session, key, value)
            session.cart_version += 1
    if session.draft_name and session.draft_phone:
        stmt = insert(Customer).values(
            name=session.draft_name, phone=session.draft_phone
        )
        stmt = stmt.on_conflict_do_update(
            index_elements=[Customer.phone], set_={"name": session.draft_name}
        ).returning(Customer.id)
        session.customer_id = await db.scalar(stmt)
    await db.flush()
    return {
        "name_known": bool(session.draft_name),
        "phone_known": bool(session.draft_phone),
        "address_known": bool(session.delivery_address),
        "landmark_known": bool(session.landmark),
    }


async def current_review(
    db: AsyncSession, session: ChatSession, settings: Settings
) -> dict:
    # Lock and refresh catalog prices before calculating the bill. Locks remain
    # held until the outer chat transaction commits or rolls back.
    await db.execute(
        select(MenuItem)
        .join(CartItem, CartItem.menu_item_id == MenuItem.id)
        .where(CartItem.session_id == session.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    missing = []
    if not session.branch_id:
        missing.append("branch")
    if not session.order_type:
        missing.append("order type")
    if session.order_type == "dine_in" and not session.party_size:
        missing.append("party size")
    if not session.customer_id:
        missing.append("name and phone")
    if session.order_type == "delivery":
        if not session.delivery_address:
            missing.append("delivery address")
        if not session.landmark:
            missing.append("landmark")
    cart = await view_cart(db, session, settings)
    if not cart["lines"]:
        missing.append("cart items")
    if missing:
        return {"missing_fields": missing, "cart": cart}
    if cart["bill"]["delivery_shortfall"] > 0:
        raise DeliveryMinimumError(
            cart["bill"]["subtotal"] + cart["bill"]["delivery_shortfall"]
        )
    ids = [line["menu_item_id"] for line in cart["lines"]]
    available = (
        await db.execute(
            select(MenuItem.id, MenuAvailability.is_available)
            .join(MenuAvailability, MenuAvailability.menu_item_id == MenuItem.id)
            .where(
                MenuItem.id.in_(ids),
                MenuItem.is_active.is_(True),
                MenuAvailability.branch_id == session.branch_id,
            )
            .with_for_update()
        )
    ).all()
    if {row.id for row in available if row.is_available} != set(ids):
        raise CartError(
            "An item is no longer available at this branch; please update your cart."
        )
    return {
        "cart": cart,
        "branch_id": session.branch_id,
        "order_type": session.order_type,
        "party_size": session.party_size,
        "customer_id": session.customer_id,
        "delivery_address": session.delivery_address,
        "landmark": session.landmark,
        "scheduled_for": session.scheduled_for,
        "special_instructions": session.special_instructions,
    }


def fingerprint(review: dict) -> str:
    value = json.dumps(review, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(value.encode()).hexdigest()


async def review_order(
    db: AsyncSession, session: ChatSession, settings: Settings
) -> dict:
    review = await current_review(db, session, settings)
    if "missing_fields" in review:
        return review
    session.review_fingerprint = fingerprint(review)
    session.review_version = session.cart_version
    session.stage = "review"
    await db.flush()
    return {**review, "confirmation_token": confirmation_token(session, settings)}


async def place_order(
    db: AsyncSession,
    session: ChatSession,
    settings: Settings,
    token: str,
    explicit_confirmation: bool,
) -> dict:
    if not explicit_confirmation:
        raise CartError("Please explicitly confirm the reviewed order first.")
    key = hashlib.sha256(token.encode()).hexdigest()
    existing = await db.scalar(
        select(CustomerOrder).where(
            CustomerOrder.idempotency_key == key, CustomerOrder.session_id == session.id
        )
    )
    if existing:
        return {
            "order_number": existing.order_number,
            "status": existing.status,
            "total": existing.total_pkr,
            "payment_method": existing.payment_method,
        }
    if (
        session.stage != "review"
        or session.review_version != session.cart_version
        or not hmac.compare_digest(confirmation_token(session, settings), token)
    ):
        raise CartError("The cart changed; please review the order again.")
    review = await current_review(db, session, settings)
    if "missing_fields" in review:
        raise CartError("The order details changed; please review again.")
    if fingerprint(review) != session.review_fingerprint:
        session.review_fingerprint = fingerprint(review)
        session.review_version = session.cart_version
        session.stage = "review"
        await db.flush()
        return {
            **review,
            "review_required": True,
            "confirmation_token": confirmation_token(session, settings),
        }
    branch = await db.get(Branch, session.branch_id)
    customer = await db.get(Customer, session.customer_id)
    if branch is None or customer is None:
        raise CartError("Please review your branch and contact details again.")
    stmt = insert(BranchOrderCounter).values(branch_id=branch.id, last_number=1)
    stmt = stmt.on_conflict_do_update(
        index_elements=[BranchOrderCounter.branch_id],
        set_={"last_number": BranchOrderCounter.last_number + 1},
    ).returning(BranchOrderCounter.last_number)
    number = await db.scalar(stmt)
    branch_text = (branch.name + " " + branch.branch_code).upper()
    prefix = (
        "PECHS"
        if "PECHS" in branch_text or branch.branch_code.endswith("001")
        else "GULSHAN"
        if "GULSHAN" in branch_text or branch.branch_code.endswith("002")
        else f"BRANCH{branch.id}"
    )
    order_number = f"UTG-{prefix}-{number:06d}"
    bill = review["cart"]["bill"]
    order = CustomerOrder(
        reference=order_number,
        order_number=order_number,
        session_id=session.id,
        customer_id=customer.id,
        branch_id=branch.id,
        customer_name=customer.name,
        phone=customer.phone,
        fulfillment=session.order_type,
        order_type=session.order_type,
        address=session.delivery_address,
        landmark=session.landmark,
        party_size=session.party_size,
        scheduled_for=session.scheduled_for,
        special_instructions=session.special_instructions,
        payment_method="cash_on_delivery"
        if session.order_type == "delivery"
        else "pay_at_counter",
        status="placed",
        subtotal=bill["subtotal"],
        gst_rate=bill["gst_rate"],
        gst_amount=bill["gst_amount"],
        delivery_fee=bill["delivery_fee"],
        total_pkr=bill["total"],
        idempotency_key=key,
        placed_at=datetime.now(UTC),
    )
    db.add(order)
    await db.flush()
    for line in review["cart"]["lines"]:
        db.add(
            OrderItem(
                order_id=order.id,
                menu_item_id=line["menu_item_id"],
                item_name=line["name"],
                unit_price=line["unit_price"],
                quantity=line["quantity"],
                note=line["note"],
                line_total=line["line_total"],
            )
        )
    db.add(
        OrderStatusHistory(
            order_id=order.id, from_status=None, to_status="placed", changed_by="bot"
        )
    )
    for row in (
        await db.scalars(select(CartItem).where(CartItem.session_id == session.id))
    ).all():
        await db.delete(row)
    session.stage = "ordered"
    await db.flush()
    return {
        "order_number": order_number,
        "status": "placed",
        "total": bill["total"],
        "payment_method": order.payment_method,
    }


TRANSITIONS = {
    "placed": {"accepted", "cancelled"},
    "accepted": {"preparing", "cancelled"},
    "preparing": {"ready"},
    "ready": {"served", "picked_up", "out_for_delivery"},
    "out_for_delivery": {"delivered"},
    "served": {"completed"},
    "picked_up": {"completed"},
    "delivered": {"completed"},
}


def transition_order(
    db: AsyncSession,
    order: CustomerOrder,
    status: str,
    actor: str,
    note: str | None = None,
) -> None:
    if status not in TRANSITIONS.get(order.status, set()) or (
        status == "cancelled" and order.status == "accepted" and actor != "staff"
    ):
        raise CartError("That order status change is not allowed.")
    previous = order.status
    order.status = status
    if status == "cancelled":
        order.cancelled_at = datetime.now(UTC)
        order.cancel_reason = note
    db.add(
        OrderStatusHistory(
            order_id=order.id,
            from_status=previous,
            to_status=status,
            changed_by=actor,
            note=note,
        )
    )


async def track_order(db: AsyncSession, number: str, phone: str) -> dict:
    normalized = normalize_phone(phone)
    order = await db.scalar(
        select(CustomerOrder).where(
            CustomerOrder.order_number == number.strip().upper(),
            CustomerOrder.phone == normalized,
        )
    )
    if not order:
        raise CartError("Order not found with those details.")
    return {
        "order_number": order.order_number,
        "status": order.status,
        "phone": mask_phone(order.phone),
        "bill": {
            "subtotal": order.subtotal,
            "gst_rate": order.gst_rate,
            "gst_amount": order.gst_amount,
            "delivery_fee": order.delivery_fee,
            "total": order.total_pkr,
        },
    }


async def cancel_order(
    db: AsyncSession, session: ChatSession, number: str, phone: str, reason: str
) -> dict:
    if not reason.strip() or len(reason) > 2000:
        raise CartError("Please provide a reason for cancellation.")
    order = await db.scalar(
        select(CustomerOrder)
        .where(
            CustomerOrder.order_number == number.strip().upper(),
            CustomerOrder.phone == normalize_phone(phone),
        )
        .with_for_update()
    )
    if not order:
        raise CartError("Order not found with those details.")
    if order.status == "placed":
        transition_order(db, order, "cancelled", "bot", reason.strip())
        await db.flush()
        return {"order_number": order.order_number, "status": order.status}
    ticket = SupportTicket(
        session_id=session.id,
        order_id=order.id,
        type="staff_help",
        message=f"Cancellation requested: {reason.strip()}",
    )
    db.add(ticket)
    await db.flush()
    return {
        "order_number": order.order_number,
        "status": order.status,
        "support_ticket_id": ticket.id,
        "message": "The order has progressed; your request was recorded for staff review.",
    }
