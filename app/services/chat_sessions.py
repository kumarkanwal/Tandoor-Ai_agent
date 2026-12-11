"""Persistent session and conversation operations."""

import json
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agent import run_agent
from app.ai.tools.session_tools import ToolContext
from app.core.config import get_settings
from app.models import CartItem, ChatMessage, ChatSession, MenuAvailability, MenuItem
from app.services.cart import view_cart
from app.services.orders import confirmation_token, mask_phone_in_text

GREETING = "Assalam-o-Alaikum! Welcome to Urban Tandoor & Grill 🔥 Aaj kya khana pasand karenge? Something spicy, rice, ya hamari famous dishes?"
QUICK_REPLIES = ["🌶️ Something spicy", "🍚 Rice", "⭐ Famous dishes", "📋 Full menu"]


class SessionNotFound(Exception):
    pass


class SessionExpired(Exception):
    pass


async def create_session(db: AsyncSession) -> ChatSession:
    session = ChatSession()
    db.add(session)
    await db.flush()
    db.add(ChatMessage(session_id=session.id, role="assistant", content=GREETING))
    await db.commit()
    return session


async def get_session(db: AsyncSession, session_id: UUID) -> ChatSession:
    session = await db.get(ChatSession, session_id)
    if session is None:
        raise SessionNotFound
    if session.status != "active":
        raise SessionExpired
    if session.last_activity_at < datetime.now(UTC) - timedelta(
        hours=get_settings().session_idle_hours
    ):
        session = await db.scalar(
            select(ChatSession)
            .where(ChatSession.id == session_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if session.status == "active" and session.last_activity_at < datetime.now(
            UTC
        ) - timedelta(hours=get_settings().session_idle_hours):
            session.status = "expired"
            await db.execute(delete(CartItem).where(CartItem.session_id == session_id))
            await db.commit()
            raise SessionExpired
        if session.status != "active":
            raise SessionExpired
    return session


async def cleanup_expired(db: AsyncSession, idle_hours: int) -> int:
    cutoff = datetime.now(UTC) - timedelta(hours=idle_hours)
    sessions = list(
        (
            await db.scalars(
                select(ChatSession)
                .where(
                    ChatSession.status == "active",
                    ChatSession.last_activity_at < cutoff,
                )
                .with_for_update(skip_locked=True)
            )
        ).all()
    )
    if sessions:
        await db.execute(
            delete(CartItem).where(
                CartItem.session_id.in_([session.id for session in sessions])
            )
        )
        for session in sessions:
            session.status = "expired"
    await db.commit()
    return len(sessions)


async def history(
    db: AsyncSession,
    session_id: UUID,
    limit: int | None = None,
    *,
    include_events: bool = False,
) -> list[ChatMessage]:
    statement = select(ChatMessage).where(
        ChatMessage.session_id == session_id,
        ChatMessage.role.in_(
            ["user", "assistant", "event"] if include_events else ["user", "assistant"]
        ),
    )
    if limit is not None:
        statement = statement.order_by(
            ChatMessage.created_at.desc(), ChatMessage.id.desc()
        ).limit(limit)
        return list(reversed((await db.scalars(statement)).all()))
    return list(
        (
            await db.scalars(statement.order_by(ChatMessage.created_at, ChatMessage.id))
        ).all()
    )


def detect_language(message: str) -> str:
    return (
        "roman_ur"
        if re.search(
            r"\b(aap|kya|hai|hain|mujhe|nahi|chahiye|karna|ji|kitna|kaise)\b",
            message,
            re.IGNORECASE,
        )
        else "en"
    )


async def send_message(db: AsyncSession, session: ChatSession, text: str):
    session = await db.scalar(
        select(ChatSession).where(ChatSession.id == session.id).with_for_update()
    )
    if session is None:
        raise SessionNotFound
    if re.search(r"\bbas\s+itna\s+hi\b", text, re.IGNORECASE):
        offered = dict(session.suggestions_offered or {})
        for kind in ("pairing", "starter", "drink"):
            offered.setdefault(kind, False)
        session.suggestions_offered = offered
    messages = await history(db, session.id, 20, include_events=True)
    language = detect_language(text)
    settings = get_settings()
    current_cart = await view_cart(db, session, settings)
    token = None
    if (
        session.stage in {"review", "ordered"}
        and session.review_version == session.cart_version
    ):
        token = confirmation_token(session, settings)
    state = f"stage={session.stage}; language={language}; branch_id={session.branch_id}; order_type={session.order_type}; party_size={session.party_size}; name_known={bool(session.draft_name)}; phone_known={bool(session.draft_phone)}; suggestions_offered={session.suggestions_offered}; cart={json.dumps(current_cart, default=str)}; confirmation_token={token}. Never reveal the token."
    explicit_confirmation = session.stage in {"review", "ordered"} and bool(
        re.fullmatch(
            r"\s*(yes|yes please|confirm|confirm order|haan|han|ji haan|ji han|jee haan|jee han|theek hai|ok|okay)[.!\s]*",
            text,
            re.IGNORECASE,
        )
    )
    result = await run_agent(
        db,
        text,
        [
            {
                "role": "user" if item.role == "event" else item.role,
                "content": f"[Cart event] {item.content}"
                if item.role == "event"
                else item.content,
            }
            for item in messages
        ],
        state_block=state,
        tool_context=ToolContext(
            session,
            db,
            settings,
            explicit_confirmation,
            session.review_version,
            session.review_fingerprint,
        ),
    )
    suggestions = getattr(result, "suggested_items", [])
    if suggestions:
        codes = [entry["code"] for entry in suggestions]
        stmt = select(MenuItem).where(
            MenuItem.is_active.is_(True), MenuItem.menu_code.in_(codes)
        )
        if session.branch_id:
            stmt = stmt.join(
                MenuAvailability, MenuAvailability.menu_item_id == MenuItem.id
            ).where(
                MenuAvailability.branch_id == session.branch_id,
                MenuAvailability.is_available.is_(True),
            )
        items = {item.menu_code: item for item in (await db.scalars(stmt)).all()}
        result.suggested_items = [
            {
                "menu_code": item.menu_code,
                "name": item.name,
                "price_pkr": item.price_pkr,
                "image_url": item.image_url,
                "serves_persons": item.serves_persons,
                "spice_level": item.spice_level,
                "is_vegetarian": item.is_vegetarian,
                "course": item.course,
            }
            for code in codes
            if (item := items.get(code)) is not None
        ][:6]
    if result.review and "confirmation_token" in result.review:
        review_cart = result.review["cart"]
        bill = review_cart["bill"]
        line_text = ", ".join(
            f"{line['quantity']} x {line['name']} = PKR {line['line_total']}"
            for line in review_cart["lines"]
        )
        result.reply = f"Order review: {line_text}. Subtotal: PKR {bill['subtotal']}; GST: PKR {bill['gst_amount']}; delivery: PKR {bill['delivery_fee']}; total: PKR {bill['total']}. Please confirm: yes or no?"
    elif result.order:
        payment = (
            "pay cash on delivery"
            if result.order.get("payment_method") == "cash_on_delivery"
            else "pay at the counter"
        )
        result.reply = f"Your order {result.order['order_number']} is placed. Total: PKR {result.order['total']}. Please {payment}."
    if token:
        result.reply = result.reply.replace(token, "[hidden]")
    result.reply = mask_phone_in_text(result.reply)
    db.add(ChatMessage(session_id=session.id, role="user", content=text))
    for call in result.tools_used:
        try:
            arguments = json.loads(call.get("arguments") or "{}")
        except ValueError:
            arguments = {}
        db.add(
            ChatMessage(
                session_id=session.id,
                role="tool",
                content="",
                tool_name=call["tool"],
                tool_args=arguments,
            )
        )
    db.add(ChatMessage(session_id=session.id, role="assistant", content=result.reply))
    session.language = language
    final_cart = await view_cart(db, session, settings)
    if session.stage not in {"review", "ordered"} or (
        session.stage == "review" and session.review_version != session.cart_version
    ):
        session.stage = "cart" if final_cart["lines"] else "browsing"
    session.last_activity_at = datetime.now(UTC)
    await db.commit()
    return result, final_cart
