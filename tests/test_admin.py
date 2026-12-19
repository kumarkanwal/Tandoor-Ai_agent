from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from app.ai.tools.session_tools import ToolContext, create_support_ticket
from app.dependencies.database import get_session
from app.main import app
from app.models import ChatSession
from app.services.cart import CartError


@pytest.mark.parametrize(
    "path",
    [
        "branches",
        "suppliers",
        "ingredients",
        "menu-items",
        "menu-availability",
        "recipe-items",
    ],
)
async def test_existing_writes_require_admin(path: str, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.staff_auth.get_settings",
        lambda: SimpleNamespace(admin_api_key=SecretStr("test-secret")),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(f"/api/v1/{path}", json={})
    assert response.status_code == 401


async def test_admin_header_enforced_and_valid_key_allowed(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.staff_auth.get_settings",
        lambda: SimpleNamespace(admin_api_key=SecretStr("test-secret")),
    )
    listing = AsyncMock(return_value=[])
    monkeypatch.setattr("app.services.admin.list_orders", listing)

    async def fake_session():
        yield AsyncMock()

    app.dependency_overrides[get_session] = fake_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.get("/api/v1/admin/orders")).status_code == 401
            assert (
                await client.get(
                    "/api/v1/admin/orders", headers={"X-Admin-Key": "wrong"}
                )
            ).status_code == 401
            response = await client.get(
                "/api/v1/admin/orders", headers={"X-Admin-Key": "test-secret"}
            )
        assert response.status_code == 200
        assert response.json() == []
        listing.assert_awaited_once()
    finally:
        app.dependency_overrides.pop(get_session, None)


async def test_invalid_transition_returns_conflict(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.services.staff_auth.get_settings",
        lambda: SimpleNamespace(admin_api_key=SecretStr("test-secret")),
    )
    monkeypatch.setattr(
        "app.services.admin.update_status",
        AsyncMock(side_effect=CartError("invalid transition")),
    )

    async def fake_session():
        yield AsyncMock()

    app.dependency_overrides[get_session] = fake_session
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.patch(
                "/api/v1/admin/orders/1/status",
                json={"status": "completed"},
                headers={"X-Admin-Key": "test-secret"},
            )
        assert response.status_code == 409
    finally:
        app.dependency_overrides.pop(get_session, None)


async def test_support_ticket_records_guest_request() -> None:
    from unittest.mock import Mock

    db = Mock()
    db.flush = AsyncMock()
    context = ToolContext(ChatSession(), db, SimpleNamespace())
    result = await create_support_ticket(context, "complaint", "The meal arrived cold")
    ticket = db.add.call_args.args[0]
    assert ticket.type == "complaint"
    assert ticket.message == "The meal arrived cold"
    assert result["status"] == "open"
