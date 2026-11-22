"""Tool-calling agent loop.

1. Send the conversation + tool schemas to Cohere.
2. If the model asks for tools, run them and send the results back.
3. Repeat until the model replies with plain text (or MAX_STEPS is hit).
"""

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.cohere_client import get_cohere_client
from app.ai.prompts import SYSTEM_PROMPT
from app.ai.tools.registry import TOOL_SCHEMAS, run_tool
from app.core.config import get_settings

MAX_STEPS = 5
FALLBACK_REPLY = "Sorry, I couldn't complete that. Please try rephrasing."


@dataclass
class AgentResult:
    reply: str
    tools_used: list[dict[str, Any]] = field(default_factory=list)


def _text(message: Any) -> str:
    return "".join(
        part.text for part in (message.content or []) if getattr(part, "type", "") == "text"
    ).strip()


async def run_agent(
    session: AsyncSession,
    user_message: str,
    history: list[dict[str, str]] | None = None,
) -> AgentResult:
    client = get_cohere_client()
    model = get_settings().llm_model
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": SYSTEM_PROMPT},
        *(history or []),
        {"role": "user", "content": user_message},
    ]
    tools_used: list[dict[str, Any]] = []

    for _ in range(MAX_STEPS):
        response = await client.chat(model=model, messages=messages, tools=TOOL_SCHEMAS)
        message = response.message

        if not message.tool_calls:
            return AgentResult(reply=_text(message) or FALLBACK_REPLY, tools_used=tools_used)

        messages.append(
            {
                "role": "assistant",
                "tool_plan": message.tool_plan,
                "tool_calls": [call.model_dump(exclude_none=True) for call in message.tool_calls],
            }
        )
        for call in message.tool_calls:
            result = await run_tool(session, call.function.name, call.function.arguments)
            tools_used.append({"tool": call.function.name, "arguments": call.function.arguments})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": [{"type": "document", "document": {"data": result}}],
                }
            )

    return AgentResult(reply=FALLBACK_REPLY, tools_used=tools_used)
