import logging
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.agent import run_agent
from app.ai.cohere_client import AIConfigurationError, AIProviderError
from app.ai.memory import (
    add_turn,
    clear_history,
    clear_pending_order,
    get_history,
    get_pending_order,
    set_pending_order,
)
from app.ai.tools.workflows import place_order, recommend_items
from app.dependencies.database import get_session
from app.schemas.chat import ChatRequest, ChatResponse, ToolUse

router = APIRouter(prefix="/chat", tags=["chat"])
logger = logging.getLogger(__name__)
SessionDependency = Annotated[AsyncSession, Depends(get_session)]


@router.post("", response_model=ChatResponse, deprecated=True)
async def chat(request: ChatRequest, session: SessionDependency) -> ChatResponse:
    conversation_id = request.conversation_id or str(uuid4())
    history = get_history(conversation_id)

    if request.message.strip().upper() == "CONFIRM ORDER":
        draft = get_pending_order(conversation_id)
        if not draft:
            return ChatResponse(
                conversation_id=conversation_id,
                reply="There is no order awaiting confirmation. Please prepare your order first.",
                tools_used=[],
            )
        # Remove the draft before placing to prevent repeated confirmations in this process.
        clear_pending_order(conversation_id)
        try:
            placed = await place_order(session, draft)
            reply = f"Order {placed['reference']} recorded. Status: {placed['status']}. Total: PKR {placed['total_pkr']}."
        except ValueError as exc:
            await session.rollback()
            reply = str(exc)
        add_turn(conversation_id, request.message, reply)
        return ChatResponse(conversation_id=conversation_id, reply=reply, tools_used=[])

    # Any change or follow-up invalidates the previously presented draft.
    clear_pending_order(conversation_id)

    try:
        result = await run_agent(session, request.message, history)
    except AIConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI service is not configured.",
        ) from exc
    except AIProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)
        ) from exc

    if result.pending_order:
        set_pending_order(conversation_id, result.pending_order)
        draft = result.pending_order
        lines = [
            f"{item['quantity']} x {item['name']} @ PKR {item['price_pkr']}"
            for item in draft["items"]
        ]
        summary = ", ".join(lines)
        result.reply = (
            f"Order review: {summary}. Branch: {draft['branch']}. "
            f"{draft['fulfillment'].title()}; name: {draft['customer_name']}; phone: {draft['phone']}. "
            f"Address: {draft['address'] or 'not applicable'}. Total: PKR {draft['total_pkr']}. "
            "Reply exactly CONFIRM ORDER to place it."
        )
        try:
            candidates = await recommend_items(
                session, draft["items"][0]["menu_code"], draft["branch"], "pairing"
            )
            selected_codes = {item["menu_code"] for item in draft["items"]}
            suggestions = [
                item for item in candidates if item["code"] not in selected_codes
            ][:2]
            if suggestions:
                options = ", ".join(
                    f"{item['name']} (PKR {item['price_pkr']})" for item in suggestions
                )
                result.reply += (
                    f" Optional: Would you like to add {options}? "
                    "Tell me which item and quantity; I will update the review."
                )
        except Exception:
            logger.exception("Unable to retrieve order pairing suggestions")
            await session.rollback()
    add_turn(conversation_id, request.message, result.reply)

    return ChatResponse(
        conversation_id=conversation_id,
        reply=result.reply,
        tools_used=[ToolUse(**t) for t in result.tools_used],
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def clear_chat(conversation_id: str) -> None:
    if not clear_history(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found.")
