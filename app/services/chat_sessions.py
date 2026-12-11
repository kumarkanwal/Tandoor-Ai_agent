"""Persistent session and conversation operations."""

import json
import re
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agent import run_agent
from app.ai.tools.session_tools import ToolContext
from app.core.config import get_settings
from app.models import ChatMessage, ChatSession
from app.services.cart import view_cart
from app.services.orders import confirmation_token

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
    if session.status != "active" or session.last_activity_at < datetime.now(
        UTC
    ) - timedelta(hours=24):
        raise SessionExpired
    return session


async def history(
    db: AsyncSession, session_id: UUID, limit: int | None = None
) -> list[ChatMessage]:
    statement = select(ChatMessage).where(
        ChatMessage.session_id == session_id,
        ChatMessage.role.in_(["user", "assistant"]),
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
    messages = await history(db, session.id, 20)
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
        [{"role": item.role, "content": item.content} for item in messages],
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
    if result.review and "confirmation_token" in result.review:
        review_cart = result.review["cart"]
        bill = review_cart["bill"]
        line_text = ", ".join(
            f"{line['quantity']} x {line['name']} = PKR {line['line_total']}"
            for line in review_cart["lines"]
        )
        result.reply = f"Order review: {line_text}. Subtotal: PKR {bill['subtotal']}; GST: PKR {bill['gst_amount']}; delivery: PKR {bill['delivery_fee']}; total: PKR {bill['total']}. Please confirm: yes or no?"
    elif result.order:
        result.reply = f"Your order {result.order['order_number']} is placed. Total: PKR {result.order['total']}. Payment is due at the counter or on delivery as applicable."
    if token:
        result.reply = result.reply.replace(token, "[hidden]")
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
