from decimal import Decimal

from sqlalchemy import Numeric, UniqueConstraint
from sqlmodel import Field

from app.models.base import TimestampMixin


class Customer(TimestampMixin, table=True):
    __tablename__ = "customer"
    is_demo: bool = Field(default=False, nullable=False)
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=120)
    phone: str = Field(max_length=13, unique=True, nullable=False)


class OrderItem(TimestampMixin, table=True):
    __tablename__ = "order_item"
    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="customer_order.id", index=True)
    menu_item_id: int = Field(foreign_key="menu_item.id", index=True)
    item_name: str = Field(max_length=180)
    unit_price: Decimal = Field(sa_type=Numeric(14, 2))
    quantity: int
    note: str | None = Field(default=None)
    line_total: Decimal = Field(sa_type=Numeric(14, 2))


class OrderStatusHistory(TimestampMixin, table=True):
    __tablename__ = "order_status_history"
    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="customer_order.id", index=True)
    from_status: str | None = Field(default=None, max_length=30)
    to_status: str = Field(max_length=30)
    changed_by: str = Field(max_length=20)
    note: str | None = Field(default=None)


class BranchOrderCounter(TimestampMixin, table=True):
    __tablename__ = "branch_order_counter"
    __table_args__ = (UniqueConstraint("branch_id", name="uq_order_counter_branch"),)
    id: int | None = Field(default=None, primary_key=True)
    branch_id: int = Field(foreign_key="branch.id")
    last_number: int = Field(default=0)
