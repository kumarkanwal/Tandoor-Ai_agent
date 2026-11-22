from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agent import run_agent
from app.ai.cohere_client import AIConfigurationError
from app.dependencies.database import get_session
from app.schemas.chat import ChatRequest, ChatResponse, ToolUse

router = APIRouter(prefix="/chat", tags=["chat"])
SessionDependency = Annotated[AsyncSession, Depends(get_session)]


@router.post("", response_model=ChatResponse)
async def chat(request: ChatRequest, session: SessionDependency) -> ChatResponse:
    try:
        result = await run_agent(
            session,
            request.message,
            [m.model_dump() for m in request.history],
        )
    except AIConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured.",
        ) from exc

    return ChatResponse(
        reply=result.reply,
        tools_used=[ToolUse(**t) for t in result.tools_used],
    )
