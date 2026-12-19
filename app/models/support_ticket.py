from uuid import UUID

from sqlmodel import Field

from app.models.base import TimestampMixin


class SupportTicket(TimestampMixin, table=True):
    __tablename__ = "support_ticket"
    id: int | None = Field(default=None, primary_key=True)
    session_id: UUID = Field(foreign_key="chat_session.id", index=True)
    order_id: int | None = Field(
        default=None, foreign_key="customer_order.id", index=True
    )
    type: str = Field(max_length=20)
    message: str
    status: str = Field(default="open", max_length=20)
    assigned_to: int | None = Field(default=None, foreign_key="staff_user.id")
