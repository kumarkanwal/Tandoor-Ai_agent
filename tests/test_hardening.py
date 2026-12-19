from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from app.ai.agent import reveals_internals, verified_numbers
from app.ai.prompts import SESSION_SYSTEM_PROMPT
from app.ai.tools.session_tools import ToolContext, record_suggestion
from app.dependencies import rate_limit
from app.dependencies.database import get_session
from app.main import app
from app.models import ChatSession, CustomerOrder
from app.services import chat_sessions
from app.services.cart import CartError, resolve_item
from app.services.orders import cancel_order, mask_phone_in_text


def test_rate_limits_per_session_and_ip(monkeypatch) -> None:
    monkeypatch.setattr(
        rate_limit, "get_settings", lambda: SimpleNamespace(message_rate_limit=2)
    )
    rate_limit._hits.clear()
    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))
    session_id = uuid4()
    rate_limit.limit_message(request, session_id)
    rate_limit.limit_message(request, session_id)
    with pytest.raises(HTTPException) as error:
        rate_limit.limit_message(request, uuid4())
    assert error.value.status_code == 429
    rate_limit._hits.clear()


def test_guest_phone_is_masked() -> None:
    assert "0312-3456789" not in mask_phone_in_text("Call 0312-3456789 please")
    assert "6789" in mask_phone_in_text("Call 0312-3456789 please")


def test_model_numbers_require_tool_or_state_evidence() -> None:
    assert verified_numbers("Total PKR 1,000", ['{"total":"1000.00"}'])
    assert not verified_numbers("Total PKR 999", ['{"total":"1000.00"}'])


def test_prompt_and_token_disclosure_is_blocked() -> None:
    assert reveals_internals(SESSION_SYSTEM_PROMPT)
    assert reveals_internals("Your confirmation token is " + "a" * 64)
    assert not reveals_internals("How can I help you choose a dish?")


async def test_unknown_menu_item_is_not_invented() -> None:
    db = AsyncMock()
    db.scalars.return_value = Mock(all=Mock(return_value=[]))
    with pytest.raises(CartError, match="No matching"):
        await resolve_item(db, "unknown", 1)


async def test_unavailable_item_suggests_real_same_course_options() -> None:
    db = Mock()
    db.scalar = AsyncMock(return_value=SimpleNamespace(id=1, course="main"))
    alternatives = [SimpleNamespace(name="Available curry", price_pkr=700)]
    db.scalars = AsyncMock(
        side_effect=[
            Mock(all=Mock(return_value=[])),
            Mock(all=Mock(return_value=alternatives)),
        ]
    )
    with pytest.raises(CartError, match="Available curry"):
        await resolve_item(db, "Unavailable curry", 1)


async def test_suggestion_cannot_be_offered_twice() -> None:
    db = Mock()
    db.flush = AsyncMock()
    context = ToolContext(ChatSession(), db, SimpleNamespace())
    await record_suggestion(context, "free_delivery", False)
    with pytest.raises(CartError, match="already been offered"):
        await record_suggestion(context, "free_delivery", False)


async def test_ambiguous_item_lists_real_options_without_prices() -> None:
    db = AsyncMock()
    choices = [
        SimpleNamespace(name="Chicken Karahi", menu_code="CK", price_pkr=700),
        SimpleNamespace(name="Mutton Karahi", menu_code="MK", price_pkr=1200),
    ]
    db.scalars.return_value = Mock(all=Mock(return_value=choices))
    with pytest.raises(CartError) as error:
        await resolve_item(db, "Karahi")
    assert "Chicken Karahi" in str(error.value)
    assert "Mutton Karahi" in str(error.value)
    assert "PKR" not in str(error.value)


async def test_cancelling_accepted_order_opens_ticket() -> None:
    order = CustomerOrder(
        id=5,
        reference="X",
        order_number="UTG-PECHS-000001",
        branch_id=1,
        customer_name="A",
        phone="+923123456789",
        fulfillment="takeaway",
        status="accepted",
        total_pkr=100,
    )
    db = Mock()
    db.scalar = AsyncMock(return_value=order)
    db.flush = AsyncMock()
    result = await cancel_order(
        db, ChatSession(), order.order_number, order.phone, "Change of plans"
    )
    assert result["status"] == "accepted"
    assert db.add.call_args.args[0].type == "staff_help"


async def test_expiry_clears_cart_and_marks_session() -> None:
    session = ChatSession(last_activity_at=datetime.now(UTC) - timedelta(hours=25))
    db = AsyncMock()
    db.get.return_value = session
    db.scalar.return_value = session
    with pytest.raises(chat_sessions.SessionExpired):
        await chat_sessions.get_session(db, session.id)
    assert session.status == "expired"
    db.execute.assert_awaited_once()
    db.commit.assert_awaited_once()


@pytest.mark.parametrize("path", ["suppliers", "ingredients", "recipe-items"])
async def test_sensitive_crud_reads_require_admin(path: str, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.dependencies.admin.get_settings",
        lambda: SimpleNamespace(admin_api_key=SecretStr("test")),
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(f"/api/v1/{path}")
    assert response.status_code == 401


async def test_assistant_failure_rolls_back_and_returns_friendly_error(
    monkeypatch,
) -> None:
    db = AsyncMock()

    async def fake_db():
        yield db

    app.dependency_overrides[get_session] = fake_db
    monkeypatch.setattr(
        chat_sessions,
        "load_turn",
        AsyncMock(return_value=(ChatSession(), {"lines": []})),
    )
    monkeypatch.setattr(
        chat_sessions,
        "send_message",
        AsyncMock(side_effect=RuntimeError("private details")),
    )
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                f"/api/v1/chat/sessions/{uuid4()}/messages", json={"message": "Hello"}
            )
        assert response.status_code == 503
        assert "private details" not in response.text
        db.rollback.assert_awaited_once()
    finally:
        app.dependency_overrides.pop(get_session, None)
