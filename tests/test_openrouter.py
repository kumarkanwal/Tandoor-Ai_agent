import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.ai.cohere_client import AIProviderError
from app.ai.openrouter_client import GroqClient, OpenRouterClient, _openrouter_messages


def test_tool_messages_are_converted():
    messages = [
        {
            "role": "assistant",
            "tool_plan": "lookup",
            "tool_calls": [
                {
                    "id": "1",
                    "type": "function",
                    "function": {"name": "find_menu_items", "arguments": "{}"},
                }
            ],
        },
        {
            "role": "tool",
            "tool_call_id": "1",
            "content": [{"type": "document", "document": {"data": "[]"}}],
        },
    ]
    result = _openrouter_messages(messages)
    assert result[0] == {
        "role": "assistant",
        "content": None,
        "tool_calls": messages[0]["tool_calls"],
    }
    assert result[1] == {"role": "tool", "tool_call_id": "1", "content": "[]"}


def test_openrouter_request_and_tool_response(monkeypatch):
    captured = []

    def handler(request):
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call1",
                                    "type": "function",
                                    "function": {
                                        "name": "find_menu_items",
                                        "arguments": "{}",
                                    },
                                }
                            ],
                        }
                    }
                ]
            },
        )

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.ai.openrouter_client.get_settings",
        lambda: SimpleNamespace(openrouter_api_key=SecretStr("test")),
    )
    monkeypatch.setattr(
        "app.ai.openrouter_client.httpx.AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler)),
    )
    coroutine = OpenRouterClient().chat(
        model="liquid/test:free",
        messages=[{"role": "user", "content": "biryani"}],
        tools=[],
    )
    try:
        coroutine.send(None)
    except StopIteration as finished:
        message = finished.value.message
        assert message.tool_calls[0].function.name == "find_menu_items"
        assert captured[0]["model"] == "liquid/test:free"
        assert captured[0]["messages"][0]["content"] == "biryani"
    else:
        coroutine.close()
        raise AssertionError("Unexpected I/O in mocked request")


def test_groq_uses_groq_endpoint_and_key(monkeypatch):
    captured = []

    def handler(request):
        captured.append(request)
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "Hello"}}]}
        )

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.ai.openrouter_client.get_settings",
        lambda: SimpleNamespace(groq_api_key=SecretStr("groq-test")),
    )
    monkeypatch.setattr(
        "app.ai.openrouter_client.httpx.AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handler)),
    )
    coroutine = GroqClient().chat(
        model="llama-3.3-70b-versatile", messages=[{"role": "user", "content": "Hi"}]
    )
    try:
        coroutine.send(None)
    except StopIteration as finished:
        assert finished.value.message.content[0].text == "Hello"
        assert str(captured[0].url) == "https://api.groq.com/openai/v1/chat/completions"
        assert captured[0].headers["authorization"] == "Bearer groq-test"
        assert json.loads(captured[0].content)["model"] == "llama-3.3-70b-versatile"
    else:
        coroutine.close()
        raise AssertionError("Unexpected I/O in mocked request")


def test_groq_takes_precedence_when_both_keys_exist(monkeypatch):
    from unittest.mock import AsyncMock

    from app.ai.agent import run_agent

    settings = SimpleNamespace(
        groq_api_key=SecretStr("test"),
        groq_model="groq-model",
        openrouter_api_key=SecretStr("other"),
    )
    client = AsyncMock()
    client.chat.return_value.message = SimpleNamespace(
        tool_calls=[], content=[SimpleNamespace(type="text", text="Hello")]
    )
    monkeypatch.setattr("app.ai.agent.get_settings", lambda: settings)
    monkeypatch.setattr("app.ai.agent.GroqClient", lambda: client)
    monkeypatch.setattr("app.ai.agent.classify_intents", AsyncMock(return_value=[]))
    coroutine = run_agent(AsyncMock(), "Hi")
    try:
        coroutine.send(None)
    except StopIteration as finished:
        assert finished.value.reply == "Hello"
        assert client.chat.await_args.kwargs["model"] == "groq-model"
    else:
        coroutine.close()
        raise AssertionError("Unexpected I/O in mocked agent")


@pytest.mark.parametrize(
    "status, expected",
    [(401, "API key"), (429, "rate limit"), (400, "model or request")],
)
def test_groq_provider_errors_are_safe(monkeypatch, status, expected):
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "app.ai.openrouter_client.get_settings",
        lambda: SimpleNamespace(groq_api_key=SecretStr("secret-value")),
    )
    monkeypatch.setattr(
        "app.ai.openrouter_client.httpx.AsyncClient",
        lambda **kwargs: real_client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(
                    status, json={"error": {"message": "secret-value"}}
                )
            )
        ),
    )
    coroutine = GroqClient().chat(
        model="test", messages=[{"role": "user", "content": "Hello"}]
    )
    with pytest.raises(AIProviderError) as error:
        coroutine.send(None)
    assert expected in str(error.value)
    assert "secret-value" not in str(error.value)
