from decimal import Decimal

from sqlalchemy import Numeric
from sqlmodel import Field

from app.models.base import TimestampMixin


class CustomerOrder(TimestampMixin, table=True):
    __tablename__ = "customer_order"

    id: int | None = Field(default=None, primary_key=True)
    reference: str = Field(max_length=64, unique=True, nullable=False)
    branch_id: int = Field(foreign_key="branch.id")
    customer_name: str = Field(max_length=120)
    phone: str = Field(max_length=30)
    fulfillment: str = Field(max_length=20)
    address: str | None = Field(default=None, max_length=300)
    status: str = Field(default="received", max_length=30)
    total_pkr: Decimal = Field(sa_type=Numeric(14, 2))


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
