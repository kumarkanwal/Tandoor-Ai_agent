"""Deprecated stateless chat endpoint; orders require the session flow."""

from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agent import run_agent
from app.ai.cohere_client import AIConfigurationError, AIProviderError
from app.dependencies.database import get_session
from app.schemas.chat import ChatRequest, ChatResponse, ToolUse
from app.services.chat_pricing import message_without_money, price_subject
from app.services.chat_sessions import detect_language

router = APIRouter(prefix="/chat", tags=["chat"])
SessionDependency = Annotated[AsyncSession, Depends(get_session)]


@router.post("", response_model=ChatResponse, deprecated=True)
async def chat(request: ChatRequest, session: SessionDependency) -> ChatResponse:
    conversation_id = request.conversation_id or str(uuid4())
    if request.message.strip().upper() == "CONFIRM ORDER":
        return ChatResponse(
            conversation_id=conversation_id,
            reply="Please start a chat session to review and confirm your order securely.",
            tools_used=[],
        )
    try:
        result = await run_agent(
            session,
            request.message,
            [item.model_dump() for item in request.history],
            legacy_safe=True,
        )
    except AIConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured.",
        ) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc
    return ChatResponse(
        conversation_id=conversation_id,
        reply=result.reply
        if price_subject(request.message) is not None
        else message_without_money(result.reply, detect_language(request.message)),
        tools_used=[ToolUse(**tool) for tool in result.tools_used],
    )


@router.delete(
    "/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT, deprecated=True
)
async def clear_chat(conversation_id: str) -> None:
    raise HTTPException(
        status_code=404, detail="Stateless conversations have no server history."
    )
