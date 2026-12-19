from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest

from app.dependencies.database import get_session
from app.main import app
from app.services.staff_auth import Principal


@pytest.fixture
def staff_access(monkeypatch):
    db = AsyncMock()

    async def session():
        yield db

    app.dependency_overrides[get_session] = session
    auth = AsyncMock()
    monkeypatch.setattr("app.services.staff_auth.authenticate", auth)
    yield db, auth
    app.dependency_overrides.pop(get_session, None)


async def test_scoped_manager_legacy_orders_and_cross_branch_detail(
    staff_access, monkeypatch
):
    db, auth = staff_access
    auth.return_value = Principal(1, "manager", 3, "Manager")
    listing = AsyncMock(return_value=[])
    monkeypatch.setattr("app.services.admin.list_orders", listing)
    db.get.return_value = SimpleNamespace(branch_id=4, status="placed")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (
            await client.get("/api/v1/admin/orders?branch=other")
        ).status_code == 200
        assert listing.await_args.kwargs["branch_id"] == 3
        assert (await client.get("/api/v1/admin/orders/1")).status_code == 403
        assert (
            await client.post(
                "/api/v1/admin/menu-pairings",
                json={"menu_item_id": 1, "paired_item_id": 2},
            )
        ).status_code == 403


async def test_kitchen_legacy_permissions(staff_access, monkeypatch):
    db, auth = staff_access
    auth.return_value = Principal(2, "kitchen", 3, "Kitchen")
    listing = AsyncMock(return_value=[])
    monkeypatch.setattr("app.services.admin.list_orders", listing)
    db.get.return_value = SimpleNamespace(branch_id=3, status="placed")
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.get("/api/v1/admin/orders")).status_code == 200
        assert listing.await_args.kwargs == {"branch_id": 3, "kitchen": True}
        assert (await client.get("/api/v1/admin/tickets")).status_code == 403
        assert (await client.get("/api/v1/admin/menu-pairings")).status_code == 403
        assert (
            await client.patch(
                "/api/v1/admin/orders/1/status", json={"status": "accepted"}
            )
        ).status_code == 403
