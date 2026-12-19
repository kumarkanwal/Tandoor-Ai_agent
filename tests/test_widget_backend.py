import io
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import cohere
import httpx
import pytest
from PIL import Image
from pydantic import SecretStr
from sqlalchemy.dialects import postgresql

import app.main as main_module
from app.ai import agent
from app.ai.agent import AgentResult
from app.dependencies.database import get_session
from app.dependencies.rate_limit import limit_message
from app.main import app
from app.models import ChatSession, MenuItem
from app.services import chat_sessions as chat_service
from app.services import menu_images


def make_png(width: int = 1200) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, 200), "orange").save(out, "PNG")
    return out.getvalue()


def test_image_conversion_validates_format_and_resizes() -> None:
    result = menu_images.convert_image(make_png())
    with Image.open(io.BytesIO(result)) as image:
        assert image.format == "WEBP"
        assert image.width == 800
    with pytest.raises(menu_images.ImageError):
        menu_images.convert_image(b"not an image")
    with pytest.raises(menu_images.ImageError):
        menu_images.convert_image(b"x" * (menu_images.MAX_BYTES + 1))
    with pytest.raises(menu_images.ImageError):
        menu_images.image_path("../unsafe")


async def test_widget_bundle_is_served_with_cache_headers(
    monkeypatch, tmp_path
) -> None:
    root = tmp_path / "project"
    fake_main = root / "app" / "main.py"
    fake_main.parent.mkdir(parents=True)
    bundle = root / "widget" / "dist" / "urban-tandoor-widget.js"
    bundle.parent.mkdir(parents=True)
    bundle.write_text("window.widgetReady = true;", encoding="utf-8")
    monkeypatch.setattr(main_module, "__file__", str(fake_main))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/widget/urban-tandoor-widget.js")
    assert response.status_code == 200
    assert "window.widgetReady" in response.text
    assert response.headers["cache-control"] == "no-cache, must-revalidate"


async def test_admin_upload_requires_key_and_saves_validated_image(
    monkeypatch, tmp_path
) -> None:
    monkeypatch.setattr(
        "app.services.staff_auth.get_settings",
        lambda: SimpleNamespace(admin_api_key=SecretStr("secret")),
    )
    monkeypatch.setattr(menu_images, "ROOT", tmp_path)
    monkeypatch.setattr("app.services.admin_index.reindex", AsyncMock())
    item = MenuItem(id=7, menu_code="MENU007", name="Test")
    db = AsyncMock()
    db.add = Mock()
    db.get.return_value = item

    async def fake_db():
        yield db

    app.dependency_overrides[get_session] = fake_db
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (
                await client.post(
                    "/api/v1/admin/menu-items/7/image",
                    files={"file": ("dish.png", make_png(), "image/png")},
                )
            ).status_code == 401
            response = await client.post(
                "/api/v1/admin/menu-items/7/image",
                headers={"X-Admin-Key": "secret"},
                files={"file": ("dish.png", make_png(), "image/png")},
            )
            assert response.status_code == 200
            assert response.json()["image_url"] == "/static/menu/MENU007.webp"
            assert (tmp_path / "MENU007.webp").exists()
            invalid = await client.post(
                "/api/v1/admin/menu-items/7/image",
                headers={"X-Admin-Key": "secret"},
                files={"file": ("dish.png", b"not an image", "image/png")},
            )
            assert invalid.status_code == 422
            deleted = await client.delete(
                "/api/v1/admin/menu-items/7/image", headers={"X-Admin-Key": "secret"}
            )
            assert deleted.status_code == 200
            assert not (tmp_path / "MENU007.webp").exists()
    finally:
        app.dependency_overrides.pop(get_session, None)


async def test_cart_buttons_need_order_details(monkeypatch) -> None:
    session = ChatSession()
    db = AsyncMock()
    db.scalar.return_value = session
    monkeypatch.setattr(
        "app.api.v1.routes.chat_sessions.load", AsyncMock(return_value=session)
    )

    async def fake_db():
        yield db

    app.dependency_overrides[get_session] = fake_db
    app.dependency_overrides[limit_message] = lambda: None
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                f"/api/v1/chat/sessions/{session.id}/cart/items",
                json={"menu_code": "MENU001"},
            )
        assert response.status_code == 409
        assert response.json() == {"code": "order_details_required"}
    finally:
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(limit_message, None)


async def test_cart_button_records_event_and_returns_backend_cart(monkeypatch) -> None:
    session = ChatSession(
        id=uuid4(), branch_id=1, order_type="takeaway", stage="review"
    )
    db = AsyncMock()
    db.scalar.return_value = session
    db.add = Mock()
    monkeypatch.setattr(
        "app.api.v1.routes.chat_sessions.load", AsyncMock(return_value=session)
    )
    change = AsyncMock(return_value={"item": "Rice", "quantity": 2})
    monkeypatch.setattr("app.api.v1.routes.chat_sessions.change_cart", change)
    monkeypatch.setattr(
        "app.api.v1.routes.chat_sessions.view_cart",
        AsyncMock(return_value={"lines": [{"name": "Rice"}], "bill": {"total": 100}}),
    )

    async def fake_db():
        yield db

    app.dependency_overrides[get_session] = fake_db
    app.dependency_overrides[limit_message] = lambda: None
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.patch(
                f"/api/v1/chat/sessions/{session.id}/cart/items/MENU001",
                json={"quantity": 2},
            )
        assert response.status_code == 200
        assert response.json()["cart"]["bill"]["total"] == 100
        assert db.add.call_args.args[0].role == "event"
        assert session.stage == "cart"
        change.assert_awaited_once()
        db.commit.assert_awaited_once()
    finally:
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(limit_message, None)


async def test_suggestions_are_deduplicated_limited_and_branch_checked(
    monkeypatch,
) -> None:
    session = ChatSession(id=uuid4(), branch_id=1, order_type="takeaway")
    # This test exercises the SQL fallback, independent of earlier cache refreshes.
    monkeypatch.setattr(chat_service.menu_cache, "snapshot", None)
    items = [MenuItem(id=i, menu_code=f"M{i}", name=f"Dish {i}") for i in range(1, 8)]
    result = AgentResult(
        reply="Here are some dishes.",
        suggested_items=[{"code": item.menu_code} for item in items],
    )
    db = Mock()
    db.scalar = AsyncMock(return_value=session)
    db.scalars = AsyncMock(return_value=Mock(all=Mock(return_value=items)))
    db.commit = AsyncMock()
    monkeypatch.setattr(chat_service, "history", AsyncMock(return_value=[]))
    monkeypatch.setattr(chat_service, "run_agent", AsyncMock(return_value=result))
    monkeypatch.setattr(
        chat_service, "view_cart", AsyncMock(return_value={"lines": [], "bill": {}})
    )
    await chat_service.send_message(db, session, "Show me dishes")
    assert len(result.suggested_items) == 6
    assert result.suggested_items[0]["menu_code"] == "M1"
    sql = str(db.scalars.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "menu_availability" in sql and "is_available IS true" in sql


async def test_cart_events_are_in_agent_history_but_not_guest_history() -> None:
    db = Mock()
    db.scalars = AsyncMock(return_value=Mock(all=Mock(return_value=[])))
    session_id = uuid4()
    await chat_service.history(db, session_id, include_events=True)
    params = db.scalars.await_args.args[0].compile(dialect=postgresql.dialect()).params
    assert "event" in next(
        value for value in params.values() if isinstance(value, list)
    )
    await chat_service.history(db, session_id)
    params = db.scalars.await_args.args[0].compile(dialect=postgresql.dialect()).params
    assert "event" not in next(
        value for value in params.values() if isinstance(value, list)
    )


async def test_agent_collects_and_deduplicates_suggested_tool_items(
    monkeypatch,
) -> None:
    responses = iter(
        [
            {
                "id": "b",
                "finish_reason": "TOOL_CALL",
                "message": {
                    "role": "assistant",
                    "tool_plan": "Find dishes",
                    "tool_calls": [
                        {
                            "id": "c",
                            "type": "function",
                            "function": {
                                "name": "search_menu",
                                "arguments": '{"query":"rice"}',
                            },
                        }
                    ],
                },
            },
            {
                "id": "d",
                "finish_reason": "COMPLETE",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": "Here are dishes."}],
                },
            },
        ]
    )
    transport = httpx.MockTransport(
        lambda request: httpx.Response(200, json=next(responses))
    )
    client = cohere.AsyncClientV2(
        api_key="test", httpx_client=httpx.AsyncClient(transport=transport)
    )
    monkeypatch.setattr(agent, "get_cohere_client", lambda: client)
    monkeypatch.setattr(
        agent,
        "get_settings",
        lambda: SimpleNamespace(llm_model="test", session_llm_model="test"),
    )
    monkeypatch.setattr(
        agent,
        "run_session_tool",
        AsyncMock(
            return_value=json.dumps(
                [{"code": "M1", "name": "Rice"}, {"code": "M1", "name": "Rice"}]
            )
        ),
    )
    result = await agent.run_agent(
        AsyncMock(), "rice", state_block="stage=browsing", tool_context=object()
    )
    assert result.suggested_items == [{"code": "M1", "name": "Rice"}]


async def test_menu_photo_is_served_as_webp(monkeypatch, tmp_path):
    mount = next(
        route for route in app.routes if getattr(route, "name", None) == "menu-images"
    )
    monkeypatch.setattr(mount.app, "all_directories", [str(tmp_path)])
    photo = menu_images.convert_image(make_png())
    (tmp_path / "MENU001.webp").write_bytes(photo)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/static/menu/MENU001.webp")
    assert response.content == photo
    assert response.headers["content-type"] == "image/webp"
    assert response.headers["cache-control"] == "public, max-age=86400"
