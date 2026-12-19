import json
import logging
import time
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.timing import Timing, current_timing
from app.dependencies.database import get_session
from app.dependencies.rate_limit import limit_message
from app.models import ChatMessage, ChatSession
from app.services import business_settings
from app.services import chat_sessions as service
from app.services.cart import CartError, change_cart, view_cart
from app.services.orders import mask_phone_in_text

router = APIRouter(prefix="/chat/sessions", tags=["chat sessions"])
Database = Annotated[AsyncSession, Depends(get_session)]
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
if not logger.handlers:
    logger.addHandler(logging.StreamHandler())
logger.propagate = False


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    action: str | None = Field(default=None, max_length=128)
    client_message_id: str | None = Field(default=None, min_length=1, max_length=64)


class CartAdd(BaseModel):
    menu_code: str = Field(min_length=1, max_length=64)
    quantity: int = Field(default=1, ge=1, le=20, strict=True)


class CartUpdate(BaseModel):
    quantity: int = Field(ge=0, le=20, strict=True)


async def load(db: AsyncSession, session_id: UUID):
    try:
        return await service.get_session(db, session_id)
    except service.SessionNotFound as exc:
        raise HTTPException(404, "Session not found.") from exc
    except service.SessionExpired as exc:
        raise HTTPException(410, "Session expired. Please start a new chat.") from exc


@router.post("")
async def create(db: Database):
    session = await service.create_session(db)
    return {
        "session_id": session.id,
        "greeting": business_settings.greeting(),
        "quick_replies": service.QUICK_REPLIES,
    }


@router.get("/{session_id}")
async def restore(session_id: UUID, db: Database):
    session = await load(db, session_id)
    return {
        "session_id": session.id,
        "stage": session.stage,
        "language": session.language,
        "branch_id": session.branch_id,
        "order_type": session.order_type,
        "party_size": session.party_size,
        "cart": await view_cart(db, session, get_settings()),
    }


@router.get("/{session_id}/messages")
async def messages(session_id: UUID, db: Database):
    await load(db, session_id)
    await service.drain_messages(db, session_id)
    items = await service.history(db, session_id)
    await db.commit()
    return [
        {
            "role": item.role,
            "content": mask_phone_in_text(item.content),
            "created_at": item.created_at,
            **(
                {"receipt": item.tool_args["receipt"]}
                if item.role == "assistant"
                and item.tool_args
                and "receipt" in item.tool_args
                else {}
            ),
        }
        for item in items
    ]


async def change_button_cart(
    session_id: UUID, db: AsyncSession, code: str, quantity: int, mode: str
):
    await load(db, session_id)
    session = await db.scalar(
        select(ChatSession)
        .where(ChatSession.id == session_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if session is None:
        raise HTTPException(404, "Session not found.")
    await load(db, session_id)
    if not session.branch_id or not session.order_type:
        return JSONResponse(status_code=409, content={"code": "order_details_required"})
    try:
        change = await change_cart(db, session, code, quantity, None, mode)
        cart = await view_cart(db, session, get_settings())
        if not cart["lines"]:
            session.suggestions_offered = {}
        elif (
            change["quantity"] == 0
            or session.suggestions_offered.get("active") == "serving"
        ):
            session.suggestions_offered = {
                **session.suggestions_offered,
                "active": None,
                "awaiting": False,
                "edit_request": None,
            }
        event = (
            f"Guest removed {change['item']} from the cart using the cart buttons."
            if change["quantity"] == 0
            else f"Guest set {change['item']} quantity to {change['quantity']} using the cart buttons."
        )
        db.add(
            ChatMessage(
                session_id=session.id,
                role="event",
                content=event,
            )
        )
        session.stage = "cart" if cart["lines"] else "browsing"
        session.last_activity_at = datetime.now(UTC)
        await db.commit()
        return {"cart": cart}
    except CartError as exc:
        await db.rollback()
        raise HTTPException(409, str(exc)) from exc


@router.post("/{session_id}/cart/items", dependencies=[Depends(limit_message)])
async def add_cart_item(session_id: UUID, request: CartAdd, db: Database):
    return await change_button_cart(
        session_id, db, request.menu_code, request.quantity, "add"
    )


@router.patch(
    "/{session_id}/cart/items/{menu_code}", dependencies=[Depends(limit_message)]
)
async def update_cart_item(
    session_id: UUID, menu_code: str, request: CartUpdate, db: Database
):
    return await change_button_cart(
        session_id, db, menu_code, request.quantity, "update"
    )


@router.delete(
    "/{session_id}/cart/items/{menu_code}", dependencies=[Depends(limit_message)]
)
async def remove_cart_item(session_id: UUID, menu_code: str, db: Database):
    return await change_button_cart(session_id, db, menu_code, 0, "update")


@router.post("/{session_id}/messages", dependencies=[Depends(limit_message)])
async def message(
    session_id: UUID, request: MessageIn, db: Database, background: BackgroundTasks
):
    started = time.perf_counter()
    timing = Timing()
    timing_token = current_timing.set(timing)
    try:
        acquire_started = time.perf_counter()
        await db.connection()
        timing.connection_acquire_ms = round(
            (time.perf_counter() - acquire_started) * 1000, 1
        )
        try:
            session, initial_cart = await service.load_turn(db, session_id)
        except service.SessionNotFound as exc:
            raise HTTPException(404, "Session not found.") from exc
        except service.SessionExpired as exc:
            raise HTTPException(
                410, "Session expired. Please start a new chat."
            ) from exc
        options = {"initial_cart": initial_cart, "background": background}
        if request.action:
            options["action"] = request.action
        if request.client_message_id:
            options["client_message_id"] = request.client_message_id
        result, cart = await service.send_message(
            db, session, request.message, **options
        )
    except HTTPException:
        raise
    except Exception as exc:
        await db.rollback()
        logger.warning(
            json.dumps(
                {
                    "event": "chat_error",
                    "session_id": str(session_id),
                    "error_type": type(exc).__name__,
                    "latency_ms": round((time.perf_counter() - started) * 1000),
                    "route": timing.route,
                    "llm_ms": timing.llm_ms,
                    "embedding_ms": timing.embedding_ms,
                    "tool_ms": timing.tool_ms,
                    "db_ms": timing.db_ms,
                    "db_query_count": len(timing.db_ms),
                    "connection_acquire_ms": timing.connection_acquire_ms,
                }
            )
        )
        raise HTTPException(
            503, "Sorry, the assistant is unavailable. Please try again."
        ) from exc
    finally:
        current_timing.reset(timing_token)
    logger.info(
        json.dumps(
            {
                "event": "chat_completed",
                "session_id": str(session_id),
                "tools": [call["tool"] for call in result.tools_used],
                "latency_ms": round((time.perf_counter() - started) * 1000),
                "route": timing.route,
                "llm_ms": timing.llm_ms,
                "embedding_ms": timing.embedding_ms,
                "tool_ms": timing.tool_ms,
                "db_ms": timing.db_ms,
                "db_query_count": len(timing.db_ms),
                "connection_acquire_ms": timing.connection_acquire_ms,
            }
        )
    )
    return {
        "reply": result.reply,
        "receipt": getattr(result, "receipt", None),
        "quick_replies": getattr(result, "quick_replies", []),
        "stage": session.stage,
        "cart": cart,
        "order": result.order,
        "suggested_items": getattr(result, "suggested_items", []),
        "tools_used": [{"tool": call["tool"]} for call in result.tools_used],
    }
