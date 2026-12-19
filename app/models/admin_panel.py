from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column, DateTime
from sqlmodel import Field

from app.models.base import TimestampMixin


class StaffUser(TimestampMixin, table=True):
    __tablename__ = "staff_user"
    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(max_length=120)
    email: str = Field(unique=True, index=True, max_length=254)
    password_hash: str = Field(max_length=512)
    role: str = Field(max_length=20)
    branch_id: int | None = Field(default=None, foreign_key="branch.id")
    is_active: bool = True
    must_change_password: bool = True
    failed_attempts: int = 0
    locked_until: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))
    last_login_at: datetime | None = Field(
        default=None, sa_type=DateTime(timezone=True)
    )


class StaffSession(TimestampMixin, table=True):
    __tablename__ = "staff_session"
    id: UUID = Field(default_factory=uuid4, primary_key=True)
    staff_user_id: int = Field(foreign_key="staff_user.id", index=True)
    access_hash: str = Field(unique=True, index=True, max_length=64)
    refresh_hash: str = Field(unique=True, index=True, max_length=64)
    access_expires: datetime = Field(sa_type=DateTime(timezone=True))
    refresh_expires: datetime = Field(sa_type=DateTime(timezone=True))


class AuditLog(TimestampMixin, table=True):
    __tablename__ = "audit_log"
    id: int | None = Field(default=None, primary_key=True)
    staff_user_id: int | None = Field(
        default=None, foreign_key="staff_user.id", index=True
    )
    action: str = Field(max_length=100)
    entity: str = Field(max_length=120)
    entity_id: str | None = Field(default=None, max_length=100)
    details: dict = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))


class BusinessSetting(TimestampMixin, table=True):
    __tablename__ = "business_setting"
    key: str = Field(primary_key=True, max_length=120)
    value: str = Field(max_length=2000)
    updated_by: int | None = Field(default=None, foreign_key="staff_user.id")


class OrderNote(TimestampMixin, table=True):
    __tablename__ = "order_note"
    id: int | None = Field(default=None, primary_key=True)
    order_id: int = Field(foreign_key="customer_order.id", index=True)
    staff_user_id: int | None = Field(default=None, foreign_key="staff_user.id")
    note: str = Field(max_length=2000)
