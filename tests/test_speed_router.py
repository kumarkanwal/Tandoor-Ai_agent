from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.ai.router import browse, route_message
from app.models import ChatSession, ChatTurn, MenuItem
from app.services import menu_cache
from app.services.chat_sessions import send_message


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("spicy please", "browse_spicy"),
        ("teekha kya hai", "browse_spicy"),
        ("mirchi", "browse_spicy"),
        ("tikha food", "browse_spicy"),
        ("rice kya acha hoga?", "browse_rice"),
        ("chawal", "browse_rice"),
        ("biryani", "browse_rice"),
        ("pulao", "browse_rice"),
        ("popular dishes", "browse_featured"),
        ("famous", "browse_featured"),
        ("best food", "browse_featured"),
        ("special", "browse_featured"),
        ("menu", "browse_menu"),
        ("show menu", "browse_menu"),
        ("bbq", "browse_bbq"),
        ("barbecue", "browse_bbq"),
        ("vegetarian", "browse_veg"),
        ("veg", "browse_veg"),
        ("drinks", "browse_drinks"),
        ("beverages", "browse_drinks"),
        ("dessert", "browse_desserts"),
        ("sweet", "browse_desserts"),
        ("biryani do aur delivery kitne ki hai", None),
        ("add biryani", None),
        ("confirm order", None),
        ("dine-in, PECHS, hum 2 log hain", None),
        ("cancel order", None),
        ("track order", None),
        ("spicy rice", None),
        ("menu and delivery", None),
        ("my phone number is 03001234567", None),
        ("hello", None),
    ],
)
def test_conservative_routing(text, expected):
    assert route_message(text) == expected


async def test_duplicate_turn_returns_saved_response_without_running_agent(monkeypatch):
    session = ChatSession(id=uuid4())
    import hashlib
    import json

    request_hash = hashlib.sha256(json.dumps(["hello", None]).encode()).hexdigest()
    saved = ChatTurn(
        session_id=session.id,
        client_message_id="id",
        request_hash=request_hash,
        response={"result": {"reply": "Hi"}, "cart": {"lines": []}},
    )
    db = Mock()
    db.scalar = AsyncMock(side_effect=[session, saved])
    agent = AsyncMock()
    monkeypatch.setattr("app.services.chat_sessions.run_agent", agent)
    result, cart = await send_message(db, session, "hello", client_message_id="id")
    assert result.reply == "Hi"
    assert cart == {"lines": []}
    agent.assert_not_awaited()


async def test_cached_spicy_browse_respects_branch_without_database(monkeypatch):
    spicy = MenuItem(
        id=1, menu_code="SPICY", name="Spicy Tikka", spice_level=2, is_active=True
    )
    other = MenuItem(
        id=2, menu_code="OTHER", name="Other Tikka", spice_level=3, is_active=True
    )
    monkeypatch.setattr(
        menu_cache,
        "snapshot",
        menu_cache.MenuSnapshot((spicy, other), frozenset({(10, 1)}), ()),
    )
    db = Mock()
    result = await browse(db, ChatSession(branch_id=10), "browse_spicy", "en")
    assert [item["code"] for item in result.suggested_items] == ["SPICY"]
    db.assert_not_called()


async def test_semantic_fallback_is_conservative(monkeypatch):
    from app.ai import router

    monkeypatch.setattr(
        router, "_vectors", {"browse_featured": [1, 0], "browse_spicy": [0, 1]}
    )
    embed = AsyncMock(return_value=[1, 0])
    monkeypatch.setattr(router, "embed_query", embed)
    assert (
        await router.semantic_route("Recommend something to eat") == "browse_featured"
    )
    assert await router.semantic_route("Add something to my cart") is None
    embed.assert_awaited_once()
    embed.return_value = [1, 1]
    assert await router.semantic_route("Recommend food") is None
    assert "24 hours" in router.faq("What are your hours?").reply


async def test_history_recovery_before_background_job():
    from app.services.chat_sessions import drain_messages

    turn = ChatTurn(
        session_id=uuid4(),
        response={
            "messages": [
                {
                    "created_at": "2026-12-18T00:00:00+00:00",
                    "role": "user",
                    "content": "remember",
                }
            ],
            "cart": {},
        },
    )
    db = Mock(scalars=AsyncMock(return_value=[turn]), flush=AsyncMock())
    await drain_messages(db, turn.session_id)
    assert db.add.call_args.args[0].content == "remember"
    assert turn.response == {"cart": {}}
