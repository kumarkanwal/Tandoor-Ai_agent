from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from fastapi import HTTPException, Response

from app.api.v1.routes.admin_panel import scoped, stream
from app.dependencies.database import get_session
from app.dependencies.staff_session import staff
from app.main import app
from app.models import StaffUser
from app.services import business_settings
from app.services import staff_auth as auth
from app.services.admin_reports import summarize
from app.services.billing import BillLine, calculate_bill


def req(headers=None):
    return SimpleNamespace(
        headers=headers or {},
        cookies={},
        method="POST",
        client=SimpleNamespace(host="test"),
    )


def test_roles_and_branch_scope():
    kitchen = auth.Principal(1, "kitchen", 1, "Kitchen")
    manager = auth.Principal(2, "manager", 1, "Manager")
    assert scoped(kitchen, None, {"kitchen"}) == 1
    with pytest.raises(HTTPException):
        scoped(kitchen)
    with pytest.raises(HTTPException):
        scoped(manager, 2)
    assert scoped(manager) == 1


def test_csrf():
    with pytest.raises(HTTPException):
        auth.csrf(req())
    auth.csrf(req({"x-requested-with": "XMLHttpRequest"}))


async def test_lockout_after_five_failures(monkeypatch):
    user = StaffUser(
        id=1,
        name="Manager",
        email="test@example.invalid",
        role="manager",
        password_hash="hash",
    )
    db = MagicMock(scalar=AsyncMock(return_value=user), commit=AsyncMock())
    monkeypatch.setattr(auth, "verify_password", AsyncMock(return_value=False))
    request = req({"x-requested-with": "XMLHttpRequest"})
    for _ in range(5):
        with pytest.raises(HTTPException):
            await auth.login(db, user.email, "wrong", request, Response())
    assert user.failed_attempts == 5 and user.locked_until > datetime.now(UTC)
    monkeypatch.setattr(auth, "verify_password", AsyncMock(return_value=True))
    with pytest.raises(HTTPException):
        await auth.login(db, user.email, "right", request, Response())
    assert user.last_login_at is None


async def test_kitchen_cannot_edit_menu_or_read_reports():
    async def actor():
        return auth.Principal(1, "kitchen", 1, "Kitchen")

    async def db():
        yield MagicMock()

    app.dependency_overrides[staff] = actor
    app.dependency_overrides[get_session] = db
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test"
        ) as c:
            assert (await c.get("/api/v1/admin/panel/menu")).status_code == 403
            assert (
                await c.get("/api/v1/admin/panel/reports?from=2026-01-01&to=2026-01-02")
            ).status_code == 403
    finally:
        app.dependency_overrides.pop(staff, None)
        app.dependency_overrides.pop(get_session, None)


def test_settings_override_and_report_math(monkeypatch):
    settings = SimpleNamespace(
        gst_rate=Decimal(".15"),
        delivery_fee_pkr=100,
        free_delivery_threshold_pkr=1000,
        delivery_min_order_pkr=500,
    )
    monkeypatch.setattr(
        business_settings, "VALUES", {"GST_RATE": "0.10", "DELIVERY_FEE_PKR": "25"}
    )
    bill = calculate_bill([BillLine(Decimal(500), 1)], "delivery", settings)
    assert bill.gst_amount == 50 and bill.total == 575
    now = datetime(2026, 1, 2, 12, tzinfo=UTC)
    rows = [
        SimpleNamespace(
            id=i,
            placed_at=now - timedelta(days=d),
            created_at=now,
            status=s,
            total_pkr=Decimal(v),
            branch_id=1,
            order_type="dine_in",
        )
        for i, d, s, v in [
            (1, 0, "completed", 200),
            (2, 0, "cancelled", 100),
            (3, 1, "completed", 100),
        ]
    ]
    lines = [
        SimpleNamespace(
            order_id=1, item_name="Rice", quantity=2, line_total=Decimal(200)
        )
    ]
    result = summarize(rows, lines, now.date(), now.date())
    assert (
        result["revenue"] == 200 and result["orders"] == 2 and result["cancelled"] == 1
    )
    assert (
        result["comparison"]["revenue"] == 100
        and result["top_quantity"][0]["quantity"] == 2
    )


async def test_stream_emits_initial_event(monkeypatch):
    session = MagicMock(
        execute=AsyncMock(return_value=[(1, "placed", datetime.now(UTC))])
    )

    class Context:
        async def __aenter__(self):
            return session

        async def __aexit__(self, *args):
            pass

    monkeypatch.setattr(
        "app.api.v1.routes.admin_panel.get_session_factory", lambda: lambda: Context()
    )
    monkeypatch.setattr(
        auth,
        "authenticate",
        AsyncMock(return_value=auth.Principal(1, "manager", 1, "Manager")),
    )
    request = SimpleNamespace(is_disconnected=AsyncMock(return_value=False))
    response = await stream(
        request, MagicMock(), auth.Principal(1, "manager", 1, "Manager"), None
    )
    event = await anext(response.body_iterator)
    assert "event: orders" in event
    await response.body_iterator.aclose()
