"""Persistent session and conversation operations."""

import hashlib
import json
import re
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agent import AgentResult, run_agent
from app.ai.tools.session_tools import ToolContext
from app.core.config import get_settings
from app.database.session import get_session_factory
from app.models import (
    Branch,
    CartItem,
    ChatMessage,
    ChatSession,
    ChatTurn,
    MenuAvailability,
    MenuItem,
)
from app.services import chat_pricing, guided_chat, menu_cache
from app.services.cart import CartError, cart_snapshot, view_cart
from app.services.orders import (
    DeliveryMinimumError,
    confirmation_token,
    mask_phone_in_text,
)

GREETING = "Assalam-o-Alaikum! Welcome to Urban Tandoor & Grill 🔥 Aaj kya khana pasand karenge? Something spicy, rice, ya hamari famous dishes?"
from app.ai.router import CHIPS, browse, faq, route_message, semantic_route
from app.core.timing import current_timing

QUICK_REPLIES = CHIPS


class SessionNotFound(Exception):
    pass


class SessionExpired(Exception):
    pass


async def create_session(db: AsyncSession) -> ChatSession:
    session = ChatSession()
    db.add(session)
    await db.flush()
    from app.services.business_settings import greeting

    db.add(ChatMessage(session_id=session.id, role="assistant", content=greeting()))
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
            r"\b(aap|kya|kia|hai|hain|mujhe|nahi|chahiye|chaiye|karna|ji|kitna|kaise|acha|hoga|chawal|mirchi|teekha)\b",
            message,
            re.IGNORECASE,
        )
        else "en"
    )


async def load_turn(db, session_id):
    rows = (
        await db.execute(
            select(ChatSession, CartItem, MenuItem)
            .outerjoin(CartItem, CartItem.session_id == ChatSession.id)
            .outerjoin(MenuItem, MenuItem.id == CartItem.menu_item_id)
            .where(ChatSession.id == session_id)
            .order_by(CartItem.id)
            .with_for_update(of=ChatSession, key_share=True)
            .execution_options(populate_existing=True)
        )
    ).all()
    if not rows:
        raise SessionNotFound
    session = rows[0][0]
    if session.status != "active" or session.last_activity_at < datetime.now(
        UTC
    ) - timedelta(hours=get_settings().session_idle_hours):
        await get_session(db, session_id)
    return session, cart_snapshot(
        [(c, i) for _, c, i in rows if c is not None], session, get_settings()
    )


async def drain_messages(db, session_id):
    # The turn and its pending history commit together. A fast follow-up
    # request can safely finish the previous write before reading history.
    rows = await db.scalars(
        select(ChatTurn)
        .where(
            ChatTurn.session_id == session_id,
            ChatTurn.response["messages"].as_string().is_not(None),
        )
        .order_by(ChatTurn.id)
        .with_for_update()
    )
    for turn in rows:
        payload = dict(turn.response)
        for message in payload.pop("messages", []):
            db.add(
                ChatMessage(
                    session_id=session_id,
                    created_at=datetime.fromisoformat(message.pop("created_at")),
                    **message,
                )
            )
        turn.response = payload
    await db.flush()


async def persist_messages(session_id):
    async with get_session_factory()() as db, db.begin():
        await drain_messages(db, session_id)


async def send_message(
    db: AsyncSession,
    session: ChatSession,
    text: str,
    action: str | None = None,
    client_message_id: str | None = None,
    initial_cart=None,
    background=None,
):
    if initial_cart is None:
        session = await db.scalar(
            select(ChatSession)
            .where(ChatSession.id == session.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    if session is None:
        raise SessionNotFound
    request_hash = hashlib.sha256(json.dumps([text, action]).encode()).hexdigest()
    if client_message_id:
        previous = await db.scalar(
            select(ChatTurn).where(
                ChatTurn.session_id == session.id,
                ChatTurn.client_message_id == client_message_id,
            )
        )
        if previous is not None:
            if previous.request_hash != request_hash:
                raise ValueError("Message id was already used for a different request")
            return AgentResult(**previous.response["result"]), previous.response["cart"]
    if re.search(r"\bbas\s+itna\s+hi\b", text, re.IGNORECASE):
        offered = dict(session.suggestions_offered or {})
        for kind in ("pairing", "starter", "drink"):
            offered.setdefault(kind, False)
        session.suggestions_offered = offered
    language = session.language or "roman_ur"
    if not action:
        if re.search(r"\b(english|in english)\b", text, re.IGNORECASE):
            language = "en"
        elif detect_language(text) == "roman_ur" or re.search(
            r"\b(alag|kar do|bas|chahiya|nahi|bhi|sth|haan|kareng[eay])\b",
            text,
            re.IGNORECASE,
        ):
            language = "roman_ur"
        elif not session.language and len(text.split()) > 1:
            language = "en"
    session.language = language
    pending = not action and bool(
        session.suggestions_offered.get("awaiting")
        or session.suggestions_offered.get("active")
    )
    if (
        initial_cart is None
        and not action
        and (
            guided_chat.cart_edits.parse(text)
            or text.lower().startswith(("share", "alag"))
        )
    ):
        initial_cart = await view_cart(db, session, get_settings())
    settings = get_settings()
    context = ToolContext(session, db, settings)
    subject = chat_pricing.price_subject(text) if not action else None
    allow_money = subject is not None
    try:
        result = (
            await chat_pricing.price_answer(context, subject)
            if subject is not None
            else await guided_chat.handle(context, text, action, initial_cart)
        )
    except DeliveryMinimumError as error:
        result = AgentResult(
            chat_pricing.delivery_minimum_message(error.minimum, language),
            quick_replies=guided_chat.CHECKOUT,
        )
        allow_money = True
    except CartError as error:
        result = AgentResult(str(error))
    advance = result is not None
    selected_action = None
    is_browse = False
    if not action and result is None and not pending and language == "en":
        result = faq(text)
    if result is None and not pending:
        selected_action = action or route_message(text)
        if (
            not selected_action
            and not session.pending_items
            and session.stage in ("greeting", "browsing")
        ):
            selected_action = await semantic_route(text)
        result = (
            await browse(db, session, selected_action, language)
            if selected_action
            else None
        )
        is_browse = result is not None
    if result is not None and (timing := current_timing.get()) is not None:
        timing.route = "action" if action else "router"
    current_cart = (
        initial_cart
        if initial_cart is not None and not advance
        else await view_cart(db, session, settings)
    )
    if result is None:
        result = await guided_chat.state_answer(db, session, text, current_cart)
        if result and (timing := current_timing.get()):
            timing.route = "router"
    if result is None and background is not None:
        await drain_messages(db, session.id)
    messages = (
        await history(db, session.id, 12, include_events=True) if result is None else []
    )
    token = None
    if (
        session.stage in {"review", "ordered"}
        and session.review_version == session.cart_version
    ):
        token = confirmation_token(session, settings)
    state = f"stage={session.stage}; language={language}; branch_id={session.branch_id}; order_type={session.order_type}; party_size={session.party_size}; pending_items={json.dumps(session.pending_items or [], default=str)}; name_known={bool(session.draft_name)}; phone_known={bool(session.draft_phone)}; suggestions_offered={session.suggestions_offered}; cart={json.dumps(current_cart, default=str)}; confirmation_token={token}. Never reveal the token."
    state += " Reply in Roman Urdu." if language == "roman_ur" else " Reply in English."
    explicit_confirmation = session.stage in {"review", "ordered"} and bool(
        re.fullmatch(
            r"\s*(yes|yes please|confirm|confirm order|haan|han|ji haan|ji han|jee haan|jee han|theek hai|ok|okay)[.!\s]*",
            text,
            re.IGNORECASE,
        )
    )
    if result is None:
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
                clarify_only=pending,
            ),
        )
        if session.pending_items and any(
            call["tool"] in {"add_to_cart", "set_order_details"}
            for call in result.tools_used
        ):
            guided = guided_chat.missing_details(
                session
            ) or await guided_chat.apply_pending(context)
            result.reply = guided.reply
            result.quick_replies = guided.quick_replies
            current_cart = await view_cart(db, session, settings)
            advance = True
    final_cart = (
        current_cart
        if advance or is_browse or not result.tools_used
        else await view_cart(db, session, settings)
    )
    try:
        if subject is None and not is_browse:
            await guided_chat.guide(
                context, result, final_cart, advance or bool(result.tools_used)
            )
    except DeliveryMinimumError as error:
        result.reply = chat_pricing.delivery_minimum_message(error.minimum, language)
        result.quick_replies = guided_chat.CHECKOUT
        allow_money = True
    except CartError as error:
        result.reply = str(error)
        result.quick_replies = guided_chat.CHECKOUT
    suggestions = getattr(result, "suggested_items", [])
    if suggestions:
        codes = [entry["code"] for entry in suggestions]
        if menu_cache.snapshot is not None:
            items = {
                item.menu_code: item
                for item in menu_cache.snapshot.for_branch(session.branch_id)
                if item.menu_code in codes
            }
        else:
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
        ][
            : (
                8
                if selected_action and selected_action.startswith("browse_category:")
                else None
                if selected_action == "browse_rice"
                else 6
            )
        ]
    if result.review and "confirmation_token" in result.review:
        review_cart = result.review["cart"]
        bill = review_cart["bill"]
        branch_name = await db.scalar(
            select(Branch.name).where(Branch.id == session.branch_id)
        )
        # Keep a public, immutable bill snapshot. Never expose the review token or customer details.
        result.receipt = jsonable_encoder(
            {
                "branch": branch_name if isinstance(branch_name, str) else None,
                "order_type": session.order_type,
                "party_size": session.party_size
                if session.order_type == "dine_in"
                else None,
                "lines": [
                    {
                        k: line[k]
                        for k in ("name", "quantity", "unit_price", "line_total")
                    }
                    for line in review_cart["lines"]
                ],
                "bill": bill,
            }
        )
        english = language == "en"
        money = guided_chat.money
        result.reply = "\n".join(
            filter(
                None,
                [
                    result.reply if result.reply.startswith("✅") else "",
                    "Order review" if english else "Apna order dekh lein",
                    *(
                        f"{l['quantity']} × {l['name']} @ {money(l['unit_price'])} = {money(l['line_total'])}"
                        for l in review_cart["lines"]
                    ),
                    f"Subtotal: {money(bill['subtotal'])}",
                    f"GST: {money(bill['gst_amount'])}",
                    f"Delivery: {money(bill['delivery_fee'])}",
                    f"Total: {money(bill['total'])}",
                    "Please confirm your order or make changes."
                    if english
                    else "Order confirm karein ya tabdeeli bata dein.",
                ],
            )
        )
    elif result.order:
        cod = result.order.get("payment_method") == "cash_on_delivery"
        number = result.order["order_number"]
        if language == "en":
            result.reply = f"Your order {number} is placed. Please {'pay cash on delivery' if cod else 'pay at the counter'}."
        else:
            result.reply = f"Aap ka order {number} ho gaya. {'Delivery par cash' if cod else 'Counter par'} ada karein."
    if (session.suggestions_offered or {}).get(
        "bundle_edit_offer"
    ) and result.reply.startswith("✅"):
        result.quick_replies = [
            *result.quick_replies,
            {"label": "✏️ Quantity badlein", "action": "waiter_change:bundle"},
        ]
        session.suggestions_offered = {
            **session.suggestions_offered,
            "bundle_edit_offer": False,
        }
    if token:
        result.reply = result.reply.replace(token, "[hidden]")
    result.reply = re.sub(
        r"\bapologies\b[,!.:\s-]*", "", result.reply, flags=re.IGNORECASE
    ).strip()
    if (
        session.pending_items
        and (needed := guided_chat.missing_details(session))
        and result.quick_replies != guided_chat.BRANCH_CHIPS
        and re.search(
            r"choose (?:a |your )?branch|select (?:a |your )?branch|would you like to do that now",
            result.reply,
            re.IGNORECASE,
        )
    ):
        result.reply = needed.reply
        result.quick_replies = needed.quick_replies
    result.reply = mask_phone_in_text(result.reply) or "How can I help?"
    if language == "en":
        result.reply = guided_chat.english_reply(result.reply)
    elif advance or not result.tools_used:
        result.reply = guided_chat.roman_reply(result.reply)
    if not getattr(result, "receipt", None) and not allow_money:
        result.reply = chat_pricing.message_without_money(result.reply, language)
    result.quick_replies = [
        chip
        for chip in result.quick_replies
        if not chat_pricing.contains_money(
            chip["label"] if isinstance(chip, dict) else chip
        )
    ]
    result.reply = re.sub(
        r"\b(?:PKR|Rs\.?)\s*(\d+(?:,\d{3})*(?:\.\d+)?)",
        lambda m: guided_chat.money(m[1].replace(",", "")),
        result.reply,
    )
    result.quick_replies = guided_chat.localize_chips(result.quick_replies, language)

    session.suggestions_offered = {
        **session.suggestions_offered,
        "awaiting": result.reply.endswith("?")
        or bool(session.pending_items)
        or (
            session.suggestions_offered.get("contact_asked", False)
            and not session.customer_id
        ),
    }
    records = [ChatMessage(session_id=session.id, role="user", content=text)]
    for call in result.tools_used:
        try:
            arguments = json.loads(call.get("arguments") or "{}")
        except ValueError:
            arguments = {}
        records.append(
            ChatMessage(
                session_id=session.id,
                role="tool",
                content="",
                tool_name=call["tool"],
                tool_args=arguments,
            )
        )
    records.append(
        ChatMessage(
            session_id=session.id,
            role="assistant",
            content=result.reply,
            tool_args={"receipt": result.receipt}
            if getattr(result, "receipt", None)
            else None,
        )
    )
    deferred = []
    for record in records:
        if background is None:
            db.add(record)
        else:
            deferred.append(
                record.model_dump(
                    include={"created_at", "role", "content", "tool_name", "tool_args"},
                    mode="json",
                )
            )
    if background is not None:
        client_message_id = client_message_id or str(uuid4())
        background.add_task(persist_messages, session.id)
    session.language = language
    if session.stage not in {"review", "ordered"} or (
        session.stage == "review" and session.review_version != session.cart_version
    ):
        session.stage = "cart" if final_cart["lines"] else "browsing"
    session.last_activity_at = datetime.now(UTC)
    if client_message_id:
        db.add(
            ChatTurn(
                session_id=session.id,
                client_message_id=client_message_id,
                request_hash=request_hash,
                response=jsonable_encoder(
                    {
                        "result": asdict(result),
                        "cart": final_cart,
                        **({"messages": deferred} if deferred else {}),
                    }
                ),
            )
        )
    await db.commit()
    return result, final_cart
