from unittest.mock import AsyncMock

import httpx

from app.ai.agent import AgentResult, classify_intents, run_agent
from app.ai.memory import clear_history, set_pending_order
from app.dependencies.database import get_session
from app.main import app


async def test_classifier_preserves_multiple_valid_intents():
    message = type(
        "Message",
        (),
        {
            "content": [
                type(
                    "Part",
                    (),
                    {
                        "type": "text",
                        "text": '["order_status", "complaint", "invalid"]',
                    },
                )()
            ]
        },
    )()
    client = AsyncMock()
    client.chat.return_value.message = message
    assert await classify_intents(client, "model", "My order is late", []) == [
        "order_status",
        "complaint",
    ]


async def test_order_requires_explicit_confirmation(monkeypatch):
    async def fake_session():
        yield AsyncMock()

    app.dependency_overrides[get_session] = fake_session
    place = AsyncMock(
        return_value={"reference": "ORD-123", "status": "received", "total_pkr": "100"}
    )
    monkeypatch.setattr("app.ai.tools.workflows.place_order", place)
    set_pending_order("test-confirmation", {"items": []})
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/chat",
                json={
                    "message": "CONFIRM ORDER",
                    "conversation_id": "test-confirmation",
                },
            )
            duplicate = await client.post(
                "/api/v1/chat",
                json={
                    "message": "CONFIRM ORDER",
                    "conversation_id": "test-confirmation",
                },
            )
        assert "start a chat session" in response.json()["reply"]
        assert "start a chat session" in duplicate.json()["reply"]
        place.assert_not_awaited()
    finally:
        clear_history("test-confirmation")
        app.dependency_overrides.clear()


async def test_blank_message_is_rejected():
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post("/api/v1/chat", json={"message": "   "})
    assert response.status_code == 422


async def test_order_draft_survives_tool_step_limit(monkeypatch):
    from types import SimpleNamespace

    draft = {"total_pkr": "420"}
    call = SimpleNamespace(
        function=SimpleNamespace(name="prepare_order", arguments="{}"),
        id="call",
        model_dump=lambda **kwargs: {"id": "call"},
    )
    client = AsyncMock()
    client.chat.return_value.message = SimpleNamespace(
        tool_calls=[call], tool_plan="prepare"
    )
    monkeypatch.setattr("app.ai.agent.get_cohere_client", lambda: client)
    monkeypatch.setattr(
        "app.ai.agent.get_settings",
        lambda: SimpleNamespace(openrouter_api_key=None, llm_model="test"),
    )
    monkeypatch.setattr(
        "app.ai.agent.classify_intents", AsyncMock(return_value=["order_taking"])
    )
    monkeypatch.setattr(
        "app.ai.agent.run_tool", AsyncMock(return_value='{"total_pkr": "420"}')
    )
    result = await run_agent(AsyncMock(), "Order please")
    assert result.pending_order == draft


def test_draft_survives_limit_without_event_loop(monkeypatch):
    """The mocked agent does not need I/O, so this also runs in restricted environments."""
    from types import SimpleNamespace

    call = SimpleNamespace(
        function=SimpleNamespace(name="prepare_order", arguments="{}"),
        id="call",
        model_dump=lambda **kwargs: {"id": "call"},
    )
    client = AsyncMock()
    client.chat.return_value.message = SimpleNamespace(
        tool_calls=[call], tool_plan="prepare"
    )
    monkeypatch.setattr("app.ai.agent.get_cohere_client", lambda: client)
    monkeypatch.setattr(
        "app.ai.agent.get_settings",
        lambda: SimpleNamespace(openrouter_api_key=None, llm_model="test"),
    )
    monkeypatch.setattr("app.ai.agent.classify_intents", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        "app.ai.agent.run_tool", AsyncMock(return_value='{"total_pkr": "420"}')
    )
    coroutine = run_agent(AsyncMock(), "Order please")
    try:
        coroutine.send(None)
    except StopIteration as finished:
        assert finished.value.pending_order == {"total_pkr": "420"}
    else:
        coroutine.close()
        raise AssertionError("Unexpected I/O in mocked agent")


async def test_order_review_includes_optional_available_pairing(monkeypatch):
    draft = {
        "items": [
            {
                "menu_code": "MENU001",
                "name": "Chicken Biryani",
                "quantity": 1,
                "price_pkr": "420",
            }
        ],
        "branch": "UTG-KHI-001",
        "fulfillment": "pickup",
        "customer_name": "Guest",
        "phone": "123",
        "address": "",
        "total_pkr": "420",
    }

    async def fake_session():
        yield AsyncMock()

    app.dependency_overrides[get_session] = fake_session
    monkeypatch.setattr(
        "app.api.v1.routes.chat.run_agent",
        AsyncMock(return_value=AgentResult(reply="review", pending_order=draft)),
    )
    pairing = AsyncMock(
        return_value=[{"code": "DRINK1", "name": "Drink", "price_pkr": "100"}]
    )
    monkeypatch.setattr("app.api.v1.routes.chat.recommend_items", pairing)
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post(
                "/api/v1/chat",
                json={"message": "order", "conversation_id": "review-test"},
            )
        reply = response.json()["reply"]
        assert "Chicken Biryani" in reply and "CONFIRM ORDER" in reply
        assert "Drink (PKR 100)" in reply and "Optional" in reply
        pairing.assert_awaited_once()
    finally:
        clear_history("review-test")
        app.dependency_overrides.clear()
