import json
from unittest.mock import AsyncMock

import cohere
import httpx
import pytest

from app.ai import agent
from app.dependencies.database import get_session
from app.main import app

TOOL_CALL_RESPONSE = {
    "id": "r1",
    "finish_reason": "TOOL_CALL",
    "message": {
        "role": "assistant",
        "tool_plan": "Look up biryani prices.",
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {
                    "name": "find_menu_items",
                    "arguments": '{"name": "biryani"}',
                },
            }
        ],
    },
}
FINAL_RESPONSE = {
    "id": "r2",
    "finish_reason": "COMPLETE",
    "message": {
        "role": "assistant",
        "content": [{"type": "text", "text": "Chicken Biryani is PKR 420."}],
    },
}


@pytest.fixture
def fake_cohere(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Real Cohere SDK, fake HTTP server: checks our request/response handling."""
    requests: list[dict] = []
    classification = {
        "id": "r0",
        "finish_reason": "COMPLETE",
        "message": {
            "role": "assistant",
            "content": [{"type": "text", "text": '["restaurant_information"]'}],
        },
    }
    responses = iter([classification, TOOL_CALL_RESPONSE, FINAL_RESPONSE])

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        data = requests[-1]
        response = next(responses)
        if response is classification and data.get("tools"):
            response = next(responses)
        return httpx.Response(200, json=response)

    client = cohere.AsyncClientV2(
        api_key="test",
        httpx_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(agent, "get_cohere_client", lambda: client)
    from types import SimpleNamespace

    monkeypatch.setattr(
        agent,
        "get_settings",
        lambda: SimpleNamespace(openrouter_api_key=None, llm_model="test-model", session_llm_model="test-session-model"),
    )
    return requests


async def test_agent_calls_tool_then_answers(
    fake_cohere: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    run_tool = AsyncMock(return_value='[{"name": "Chicken Biryani", "price_pkr": 420}]')
    monkeypatch.setattr(agent, "run_tool", run_tool)

    result = await agent.run_agent(AsyncMock(), "How much is biryani?")

    assert result.reply == "Chicken Biryani is PKR 420."
    assert result.tools_used == [
        {"tool": "find_menu_items", "arguments": '{"name": "biryani"}'}
    ]
    run_tool.assert_awaited_once()
    second_request = fake_cohere[2]["messages"]
    assert second_request[-2]["tool_calls"][0]["id"] == "call_1"
    assert second_request[-1]["role"] == "tool"
    assert second_request[-1]["tool_call_id"] == "call_1"


async def test_session_agent_uses_session_tool_dispatcher(
    fake_cohere: list[dict], monkeypatch: pytest.MonkeyPatch
) -> None:
    dispatcher = AsyncMock(return_value='[{"name": "Chicken Biryani", "price_pkr": 420}]')
    monkeypatch.setattr(agent, "run_session_tool", dispatcher)
    context = object()
    result = await agent.run_agent(
        AsyncMock(), "How much is biryani?", state_block="stage=browsing", tool_context=context
    )
    assert result.reply == "Chicken Biryani is PKR 420."
    assert dispatcher.await_args.args[0] is context
    assert "stage=browsing" in fake_cohere[0]["messages"][0]["content"]
    assert fake_cohere[0]["model"] == "test-session-model"


async def test_chat_endpoint_returns_reply(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_session():
        yield AsyncMock()

    monkeypatch.setattr(
        "app.api.v1.routes.chat.run_agent",
        AsyncMock(return_value=agent.AgentResult(reply="Hello!", tools_used=[])),
    )
    app.dependency_overrides[get_session] = fake_session
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            response = await client.post("/api/v1/chat", json={"message": "Hi"})
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    body = response.json()
    assert body["reply"] == "Hello!"
    assert body["tools_used"] == []
    assert body["conversation_id"]


async def test_chat_rejects_empty_message() -> None:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post("/api/v1/chat", json={"message": ""})
    assert response.status_code == 422
