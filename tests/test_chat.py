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
        lambda: SimpleNamespace(
            openrouter_api_key=None,
            llm_model="test-model",
            session_llm_model="test-session-model",
        ),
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
    dispatcher = AsyncMock(
        return_value='[{"name": "Chicken Biryani", "price_pkr": 420}]'
    )
    monkeypatch.setattr(agent, "run_session_tool", dispatcher)
    context = object()
    result = await agent.run_agent(
        AsyncMock(),
        "How much is biryani?",
        state_block="stage=browsing",
        tool_context=context,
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


async def test_roman_dine_in_regression(fake_cohere, monkeypatch):
    from unittest.mock import AsyncMock, Mock

    from app.models import ChatSession, MenuItem
    from app.services import chat_sessions as chat
    from app.services import guided_chat as guided
    from app.services import menu_cache
    from scripts.seed_menu_attributes import defaults, pairing_codes
    from scripts.sync_menu_catalog import DEFAULT_CATALOG, read_aliases, read_catalog

    session = ChatSession()
    db = Mock(
        scalar=AsyncMock(return_value="PECHS"), commit=AsyncMock(), flush=AsyncMock()
    )
    items = [
        MenuItem(
            id=k, menu_code=i.menu_code, name=i.name, category=i.category, price_pkr=100
        )
        for k, i in enumerate(read_catalog(DEFAULT_CATALOG), 1)
    ]
    items.extend(
        MenuItem(id=k, menu_code="SIDE-" + name.upper(), name=name, price_pkr=100)
        for k, name in enumerate(["Raita", "Salad"], 119)
    )
    for i in items:
        for key, val in defaults(i).items():
            setattr(i, key, val)
    codes = {i.menu_code: i for i in items}
    pairs = tuple(
        (1, codes[c].id, k) for k, c in enumerate(pairing_codes(codes["MENU001"]))
    )
    monkeypatch.setattr(
        menu_cache,
        "snapshot",
        menu_cache.MenuSnapshot(
            tuple(items),
            frozenset((1, i.id) for i in items),
            pairs,
            tuple(read_aliases(DEFAULT_CATALOG)),
        ),
    )
    cart = {
        "lines": [],
        "bill": {"subtotal": 0, "total": 0, "delivery_fee": 0, "gst_amount": 0},
    }

    async def details(ctx, **kwargs):
        for k, v in kwargs.items():
            if k == "branch":
                session.branch_id = 1
            else:
                setattr(session, k, v)

    async def change(db, session, item, quantity, note, mode):
        dish = next(
            i
            for i in items
            if item.casefold() in (i.menu_code.casefold(), i.name.casefold())
        )
        line = next(
            (l for l in cart["lines"] if l["menu_code"] == dish.menu_code), None
        )
        if not line:
            line = {
                "menu_code": dish.menu_code,
                "name": dish.name,
                "quantity": 0,
                "course": dish.course,
                "unit_price": 100,
                "serves_persons": 1,
            }
            cart["lines"].append(line)
        line["quantity"] = quantity + (line["quantity"] if mode == "add" else 0)
        line["line_total"] = 100 * line["quantity"]
        session.cart_version += 1
        count = sum(l["quantity"] for l in cart["lines"])
        cart["bill"].update(
            subtotal=count * 100, total=count * 115, gst_amount=count * 15
        )
        return {"item": dish.name}

    async def review(*args):
        session.stage = "review"
        session.review_version = session.cart_version
        session.review_fingerprint = "demo"
        return {"confirmation_token": "demo", "cart": cart}

    async def contact(*args, **kwargs):
        session.customer_id = 1

    monkeypatch.setattr(guided, "set_order_details", details)
    monkeypatch.setattr(guided, "set_customer_details", contact)
    monkeypatch.setattr(guided, "change_cart", change)
    monkeypatch.setattr(chat, "view_cart", AsyncMock(return_value=cart))
    monkeypatch.setattr(guided.orders, "review_order", review)
    monkeypatch.setattr(
        guided.orders,
        "place_order",
        AsyncMock(return_value={"order_number": "DEMO", "total": 575}),
    )

    async def turn(text, action=None):
        result, _ = await chat.send_message(
            db, session, text, action, initial_cart=cart
        )
        from app.services.chat_pricing import contains_money

        assert session.language == "roman_ur"
        if not result.receipt:
            assert not contains_money(result.reply)
        assert not any(
            x in result.reply
            for x in (
                "Here are",
                "added!",
                "Would you",
                "What name",
                "Water or",
                "Please",
                "PKR",
                ".00",
            )
        )
        return result

    assert "Yeh options" in (await turn("Rice", "browse_rice")).reply
    await turn("+ Add", "add_item:MENU001")
    await turn("Dine-in", "set_order_type:dine_in")
    assert "add ho gaya" in (await turn("PECHS", "set_branch:UTG-KHI-001")).reply
    await turn("3")
    assert "Baqi" in (await turn("Alag alag")).reply
    result = await turn("+ Add", "add_item:MENU079")
    assert "raita aur salad" in result.reply and "naan" not in result.reply
    assert "Egg Fried Rice add ho gaya!" in result.reply
    result = await turn("naan kon khata hai biryani ke saath")
    assert "naan nahi" in result.reply and "raita aur salad" in result.reply
    assert "Chicken Tikka" in (await turn("nahi shukriya")).reply
    assert "har koi kya piyega" in (await turn("haan")).reply
    assert (
        "har koi kya piyega" in (await turn("Mineral Water", "add_item:MENU031")).reply
    )
    result = await turn("1", "waiter_qty:MENU031:1")
    assert "har koi kya meetha lega" in result.reply
    assert "naam aur number" in (await turn("Bas itna hi")).reply
    for text, n in [
        ("Demo Guest, 03009998765", 1),
        ("chicken biryani 2 kar do", 2),
        ("nahi ek hi chahiye", 1),
        ("Raita bhi add kar do", 1),
    ]:
        result = await turn(text)
        assert result.receipt["lines"][0]["quantity"] == n
    assert "Raita" in result.reply and "Rs 500" in result.reply
    assert (await turn("Confirm", "confirm_order")).order
    assert not fake_cohere
