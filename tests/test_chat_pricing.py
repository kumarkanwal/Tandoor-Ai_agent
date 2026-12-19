from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from app.ai.agent import AgentResult
from app.models import ChatSession
from app.services import chat_pricing, chat_sessions, menu_cache
from app.services.orders import DeliveryMinimumError


@pytest.mark.parametrize(
    ("text", "subject"),
    [
        ("biryani kitne ki hai?", "biryani"),
        ("Chicken Biryani ki price kya hai?", "Chicken Biryani"),
        ("How much is Chicken Biryani?", "Chicken Biryani"),
        ("What is the price of Chicken Biryani?", "Chicken Biryani"),
        ("How much is my order?", None),
        ("add one chicken biryani", None),
        ("delivery kitne ki hai?", None),
    ],
)
def test_only_direct_dish_price_questions(text, subject):
    assert chat_pricing.price_subject(text) == subject


@pytest.mark.parametrize(
    "text",
    [
        "✅ Chicken Biryani ab 2 hai.",
        "✅ Mutton Karahi add ho gaya! Aap 3 log hain, kitne naan?",
        "Aap kitne log hain?",
    ],
)
def test_normal_messages_have_no_money(text):
    assert chat_pricing.message_without_money(text, "roman_ur") == text


@pytest.mark.parametrize(
    "text",
    ["Cart: 3 items · Rs 1,590", "Total: PKR 1,829", "Chicken costs 420", "420 rupees"],
)
def test_unrequested_money_is_suppressed(text):
    assert chat_pricing.contains_money(text)
    assert not chat_pricing.contains_money(
        chat_pricing.message_without_money(text, "en")
    )


async def test_direct_price_uses_menu_and_aliases(monkeypatch):
    items = (
        SimpleNamespace(menu_code="M1", name="Chicken Biryani", price_pkr=1050),
        SimpleNamespace(menu_code="M2", name="Mutton Biryani", price_pkr=1200),
    )
    monkeypatch.setattr(
        menu_cache,
        "snapshot",
        menu_cache.MenuSnapshot(items, frozenset(), (), (("M1", "chicken biriyani"),)),
    )
    ctx = SimpleNamespace(session=SimpleNamespace(language="roman_ur"))
    answer = await chat_pricing.price_answer(ctx, "chicken biriyani")
    assert answer.reply == "Chicken Biryani · Rs 1,050"
    answer = await chat_pricing.price_answer(ctx, "biryani")
    assert "Chicken Biryani · Rs 1,050" in answer.reply
    assert "Mutton Biryani · Rs 1,200" in answer.reply


async def test_checkout_minimum_is_the_only_automatic_money_message(monkeypatch):
    session = ChatSession()
    db = Mock(add=Mock(), commit=AsyncMock())
    cart = {"lines": [], "bill": {}}
    monkeypatch.setattr(chat_sessions, "view_cart", AsyncMock(return_value=cart))
    monkeypatch.setattr(
        chat_sessions.guided_chat,
        "handle",
        AsyncMock(return_value=AgentResult("Review")),
    )
    monkeypatch.setattr(
        chat_sessions.guided_chat,
        "guide",
        AsyncMock(side_effect=DeliveryMinimumError(500)),
    )
    result, _ = await chat_sessions.send_message(
        db, session, "Review", initial_cart=cart
    )
    assert result.reply == "Delivery ke liye kam az kam Rs 500 ka order chahiye."
    assert result.quick_replies


async def test_accidental_model_price_is_suppressed_in_session(monkeypatch):
    session = ChatSession()
    db = Mock(add=Mock(), commit=AsyncMock())
    cart = {"lines": [], "bill": {}}
    monkeypatch.setattr(chat_sessions, "view_cart", AsyncMock(return_value=cart))
    monkeypatch.setattr(
        chat_sessions.guided_chat,
        "handle",
        AsyncMock(
            return_value=AgentResult(
                "Your subtotal is Rs 1,590.",
                quick_replies=[
                    {"label": "Total Rs 1,590", "action": "review"},
                    {"label": "Continue", "action": "continue"},
                ],
            )
        ),
    )
    monkeypatch.setattr(chat_sessions.guided_chat, "guide", AsyncMock())
    result, _ = await chat_sessions.send_message(
        db, session, "Continue", initial_cart=cart
    )
    assert not chat_pricing.contains_money(result.reply)
    assert result.quick_replies == [{"label": "Continue", "action": "continue"}]


async def test_explicit_price_question_in_session(monkeypatch):
    session = ChatSession()
    db = Mock(add=Mock(), commit=AsyncMock())
    cart = {"lines": [], "bill": {}}
    item = SimpleNamespace(menu_code="M1", name="Chicken Biryani", price_pkr=1050)
    monkeypatch.setattr(
        menu_cache, "snapshot", menu_cache.MenuSnapshot((item,), frozenset(), ())
    )
    monkeypatch.setattr(chat_sessions, "view_cart", AsyncMock(return_value=cart))
    result, _ = await chat_sessions.send_message(
        db, session, "Chicken Biryani kitne ki hai?", initial_cart=cart
    )
    assert result.reply == "Chicken Biryani · Rs 1,050"
    assert not result.receipt


async def test_checkout_minimum_on_confirmation(monkeypatch):
    session = ChatSession()
    db = Mock(add=Mock(), commit=AsyncMock())
    cart = {"lines": [], "bill": {}}
    monkeypatch.setattr(chat_sessions, "view_cart", AsyncMock(return_value=cart))
    monkeypatch.setattr(
        chat_sessions.guided_chat,
        "handle",
        AsyncMock(side_effect=DeliveryMinimumError(500)),
    )
    result, _ = await chat_sessions.send_message(
        db, session, "Confirm", initial_cart=cart
    )
    assert result.reply == "Delivery ke liye kam az kam Rs 500 ka order chahiye."
