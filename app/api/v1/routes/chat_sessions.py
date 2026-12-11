import json
import logging
import time
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.dependencies.database import get_session
from app.dependencies.rate_limit import limit_message
from app.services import chat_sessions as service
from app.services.cart import view_cart
from app.services.orders import mask_phone_in_text

router = APIRouter(prefix="/chat/sessions", tags=["chat sessions"])
Database = Annotated[AsyncSession, Depends(get_session)]
logger = logging.getLogger(__name__)


class MessageIn(BaseModel):
    message: str = Field(min_length=1, max_length=1000, pattern=r"\S")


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
        "greeting": service.GREETING,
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
    items = await service.history(db, session_id)
    return [
        {
            "role": item.role,
            "content": mask_phone_in_text(item.content),
            "created_at": item.created_at,
        }
        for item in items
    ]


@router.post("/{session_id}/messages", dependencies=[Depends(limit_message)])
async def message(session_id: UUID, request: MessageIn, db: Database):
    started = time.perf_counter()
    session = await load(db, session_id)
    try:
        result, cart = await service.send_message(db, session, request.message)
    except Exception as exc:
        await db.rollback()
        logger.warning(
            json.dumps(
                {
                    "event": "chat_error",
                    "session_id": str(session_id),
                    "error_type": type(exc).__name__,
                    "latency_ms": round((time.perf_counter() - started) * 1000),
                }
            )
        )
        raise HTTPException(
            503, "Sorry, the assistant is unavailable. Please try again."
        ) from exc
    logger.info(
        json.dumps(
            {
                "event": "chat_completed",
                "session_id": str(session_id),
                "tools": [call["tool"] for call in result.tools_used],
                "latency_ms": round((time.perf_counter() - started) * 1000),
            }
        )
    )
    return {
        "reply": result.reply,
        "quick_replies": [],
        "stage": session.stage,
        "cart": cart,
        "order": result.order,
        "tools_used": [{"tool": call["tool"]} for call in result.tools_used],
    }
