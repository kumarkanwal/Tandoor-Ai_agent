from typing import Literal

from pydantic import BaseModel, Field, field_validator


class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: str | None = Field(default=None, max_length=100)
    history: list[HistoryMessage] = Field(default_factory=list, max_length=20)

    @field_validator("message")
    @classmethod
    def validate_message(cls, value: str) -> str:
        if not value.strip() or any(
            ord(char) < 32 and char not in "\n\r\t" for char in value
        ):
            raise ValueError("Message must contain text and no control characters.")
        return value


class ToolUse(BaseModel):
    tool: str
    arguments: str | None = None


class ChatResponse(BaseModel):
    conversation_id: str
    reply: str
    tools_used: list[ToolUse]
