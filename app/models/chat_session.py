from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column, DateTime, Index, UniqueConstraint
from sqlmodel import Field

from app.models.base import TimestampMixin, utc_now


class ChatSession(TimestampMixin, table=True):
    __tablename__ = "chat_session"
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    branch_id: int | None = Field(default=None, foreign_key="branch.id")
    order_type: str | None = Field(default=None, max_length=20)
    party_size: int | None = Field(default=None)
    customer_id: int | None = Field(default=None, foreign_key="customer.id")
    draft_name: str | None = Field(default=None, max_length=120)
    draft_phone: str | None = Field(default=None, max_length=13)
    delivery_address: str | None = Field(default=None)
    landmark: str | None = Field(default=None)
    special_instructions: str | None = Field(default=None)
    review_fingerprint: str | None = Field(default=None, max_length=64)
    review_version: int | None = Field(default=None)
    scheduled_for: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    cart_version: int = Field(default=0, nullable=False)
    suggestions_offered: dict = Field(
        default_factory=dict, sa_column=Column(JSON, nullable=False)
    )
    pending_items: list = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    language: str | None = Field(default=None, max_length=12)
    stage: str = Field(default="greeting", max_length=20)
    status: str = Field(default="active", max_length=20)
    last_activity_at: datetime = Field(
        default_factory=utc_now, sa_type=DateTime(timezone=True), nullable=False
    )


class ChatMessage(TimestampMixin, table=True):
    __tablename__ = "chat_message"
    __table_args__ = (
        Index("ix_chat_message_session_created", "session_id", "created_at"),
    )
    id: int | None = Field(default=None, primary_key=True)
    session_id: UUID = Field(foreign_key="chat_session.id", index=True)
    role: str = Field(max_length=20)
    content: str
    tool_name: str | None = Field(default=None, max_length=100)
    tool_args: dict | None = Field(default=None, sa_column=Column(JSON, nullable=True))


class ChatTurn(TimestampMixin, table=True):
    __tablename__ = "chat_turn"
    __table_args__ = (UniqueConstraint("session_id", "client_message_id"),)
    id: int | None = Field(default=None, primary_key=True)
    session_id: UUID = Field(foreign_key="chat_session.id", index=True)
    client_message_id: str = Field(max_length=64)
    request_hash: str = Field(max_length=64)
    response: dict = Field(sa_column=Column(JSON, nullable=False))
