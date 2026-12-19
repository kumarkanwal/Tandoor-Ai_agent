from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric
from sqlmodel import Field

from app.models.base import TimestampMixin


class CustomerOrder(TimestampMixin, table=True):
    __tablename__ = "customer_order"
    __table_args__ = (Index("ix_customer_order_branch_status", "branch_id", "status"),)

    id: int | None = Field(default=None, primary_key=True)
    is_demo: bool = Field(default=False, nullable=False)
    reference: str = Field(max_length=64, unique=True, nullable=False)
    branch_id: int = Field(foreign_key="branch.id")
    customer_name: str = Field(max_length=120)
    phone: str = Field(max_length=30)
    fulfillment: str = Field(max_length=20)
    address: str | None = Field(default=None, max_length=300)
    status: str = Field(default="received", max_length=30)
    total_pkr: Decimal = Field(sa_type=Numeric(14, 2))
    session_id: UUID | None = Field(
        default=None, foreign_key="chat_session.id", index=True
    )
    customer_id: int | None = Field(default=None, foreign_key="customer.id", index=True)
    order_number: str | None = Field(default=None, max_length=64, unique=True)
    order_type: str | None = Field(default=None, max_length=20)
    party_size: int | None = Field(default=None)
    landmark: str | None = Field(default=None)
    scheduled_for: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )
    special_instructions: str | None = Field(default=None)
    payment_method: str | None = Field(default=None, max_length=30)
    subtotal: Decimal | None = Field(default=None, sa_type=Numeric(14, 2))
    gst_rate: Decimal | None = Field(default=None, sa_type=Numeric(8, 5))
    gst_amount: Decimal | None = Field(default=None, sa_type=Numeric(14, 2))
    delivery_fee: Decimal | None = Field(default=None, sa_type=Numeric(14, 2))
    idempotency_key: str | None = Field(default=None, max_length=64, unique=True)
    placed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    cancelled_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    cancel_reason: str | None = Field(default=None)


class CustomerOrderItem(TimestampMixin, table=True):
    __tablename__ = "customer_order_item"

    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="customer_order.id")
    menu_item_id: int = Field(foreign_key="menu_item.id")
    item_name: str = Field(max_length=180)
    quantity: int
    unit_price_pkr: Decimal = Field(sa_type=Numeric(14, 2))


class Complaint(TimestampMixin, table=True):
    __tablename__ = "complaint"

    id: int | None = Field(default=None, primary_key=True)
    reference: str = Field(max_length=64, unique=True, nullable=False)
    description: str = Field(max_length=2000)
    contact: str | None = Field(default=None, max_length=120)
    order_reference: str | None = Field(default=None, max_length=64)
    status: str = Field(default="open", max_length=30)
