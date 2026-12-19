from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock

import pytest

from app.ai.router import CATEGORIES, browse
from app.models import ChatSession, MenuItem
from app.services import chat_sessions, guided_chat, menu_cache, waiter


@asynccontextmanager
async def transaction():
    yield


@pytest.fixture
def setup(monkeypatch):
    definitions = [
        ("M1", "Chicken Biryani", "main", "Pakistani"),
        ("M2", "Beef Pulao", "main", "Pakistani"),
        ("M3", "Mutton Karahi", "main", "Pakistani"),
        ("M4", "Mixed BBQ Platter", "main", "BBQ"),
        ("SIDE-RAITA", "Raita", "side", "Sides"),
        ("SIDE-SALAD", "Salad", "side", "Sides"),
        ("MENU045", "Plain Naan", "bread", "Pakistani"),
        ("R1", "Tandoori Roti", "bread", "Pakistani"),
        ("P1", "Plain Paratha", "bread", "Breakfast"),
        ("MENU028", "Mango Shake", "drink", "Beverages"),
        ("MENU031", "Mineral Water", "drink", "Beverages"),
        ("MENU032", "Soft Drink Can", "drink", "Beverages"),
        ("D1", "Kheer", "dessert", "Desserts"),
    ]
    items = tuple(
        MenuItem(
            id=n,
            menu_code=c,
            name=name,
            course=course,
            category=cat,
            price_pkr=100,
            serves_persons=1,
            is_active=True,
        )
        for n, (c, name, course, cat) in enumerate(definitions, 1)
    )
    pairs = tuple((n, side, side) for n in range(1, 5) for side in (5, 6))
    monkeypatch.setattr(
        menu_cache,
        "snapshot",
        menu_cache.MenuSnapshot(
            items, frozenset((1, item.id) for item in items), pairs
        ),
    )
    session = ChatSession(
        branch_id=1,
        order_type="dine_in",
        party_size=4,
        suggestions_offered={
            "share": True,
            "pairing": True,
            "starter": True,
            "drink": True,
            "dessert": True,
        },
    )
    cart = {
        "lines": [
            {
                "menu_code": "M1",
                "name": "Chicken Biryani",
                "quantity": 1,
                "course": "main",
                "unit_price": 100,
                "line_total": 100,
            }
        ],
        "bill": {"subtotal": 100, "gst_amount": 15, "delivery_fee": 0, "total": 115},
    }
    db = Mock(
        scalar=AsyncMock(return_value="PECHS"),
        commit=AsyncMock(),
        begin_nested=transaction,
    )
    calls = []

    async def change(_db, _session, code, quantity, _note, mode):
        item = next(i for i in items if i.menu_code == code)
        calls.append((code, quantity, mode))
        line = next((l for l in cart["lines"] if l["menu_code"] == code), None)
        if line is None:
            line = {
                "menu_code": code,
                "name": item.name,
                "course": item.course,
                "quantity": 0,
                "unit_price": 100,
                "line_total": 0,
            }
            cart["lines"].append(line)
        line["quantity"] = quantity + (line["quantity"] if mode == "add" else 0)
        line["line_total"] = line["quantity"] * 100
        session.cart_version += 1
        subtotal = sum(l["line_total"] for l in cart["lines"])
        cart["bill"].update(
            subtotal=subtotal, gst_amount=subtotal * 0.15, total=subtotal * 1.15
        )
        return {"item": item.name, "quantity": line["quantity"]}

    async def review(*_args):
        session.stage = "review"
        session.review_version = session.cart_version
        session.review_fingerprint = "test"
        return {"cart": cart, "confirmation_token": "test"}

    monkeypatch.setattr(guided_chat, "change_cart", change)
    monkeypatch.setattr(chat_sessions, "view_cart", AsyncMock(return_value=cart))
    monkeypatch.setattr(guided_chat.orders, "review_order", review)

    async def turn(text, action=None):
        result, _ = await chat_sessions.send_message(
            db, session, text, action, initial_cart=cart
        )
        return result

    return session, cart, calls, turn, db


@pytest.mark.parametrize("action", [None, "done_adding"])
async def test_done_always_asks_for_missing_contact(setup, action):
    session, _, calls, turn, _ = setup
    session.suggestions_offered = {"contact_asked": True, "done": True}
    result = await turn("bas itna hi", action)
    assert result.reply == "Order ke liye apna naam aur number bata dein."
    assert not calls
    assert (await turn("bas itna hi", action)).reply == result.reply


@pytest.mark.parametrize("action", [None, "done_adding"])
async def test_done_with_contact_shows_receipt_and_confirm(setup, action):
    session, _, _, turn, _ = setup
    session.customer_id = 1
    result = await turn("bas itna hi", action)
    assert result.receipt["bill"]["total"] == 115
    assert result.quick_replies == guided_chat.REVIEW


@pytest.mark.parametrize(
    "code", ["SIDE-RAITA", "SIDE-SALAD", "MENU045", "R1", "P1", "MENU028", "D1"]
)
async def test_card_add_requires_explicit_quantity(setup, code):
    _, cart, calls, turn, _ = setup
    result = await turn("Add 1 item", "add_item:" + code)
    assert not calls and len(cart["lines"]) == 1
    assert "4 log" in result.reply
    assert any(c["action"] == "waiter_custom" for c in result.quick_replies)
    await turn("Khud batata hoon", "waiter_custom")
    assert not calls
    await turn("3")
    assert calls == [(code, 3, "add")]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("sab ke liye Mango Shake", [("MENU028", 4, "add")]),
        ("2 pepsi 2 pani", [("MENU032", 2, "add"), ("MENU031", 2, "add")]),
        ("sab ke liye Kheer", [("D1", 4, "add")]),
    ],
)
async def test_multiple_or_per_person_drinks(setup, text, expected):
    _, _, calls, turn, _ = setup
    await turn(text)
    assert calls == expected


@pytest.mark.parametrize("main_code", ["M1", "M2", "M3", "M4"])
async def test_each_eligible_main_offers_both_sides_with_photos(setup, main_code):
    session, cart, calls, _, _ = setup
    item = next(i for i in menu_cache.snapshot.items if i.menu_code == main_code)
    cart["lines"][0].update(menu_code=main_code, name=item.name)
    session.suggestions_offered = {"share": True}
    ctx = type("Context", (), {"session": session, "db": None})()
    from app.ai.agent import AgentResult

    result = AgentResult("✅ Added")
    await guided_chat.guide(ctx, result, cart, True)
    assert "raita aur salad" in result.reply
    assert result.quick_replies[0]["label"] == "✅ Dono (2 raita + 2 salad)"
    assert [i["code"] for i in result.suggested_items] == ["SIDE-RAITA", "SIDE-SALAD"]
    assert not calls


@pytest.mark.parametrize(
    "text, action",
    [
        ("Dono", None),
        ("haan dono", None),
        ("both", None),
        ("Dono", "waiter_bundle:both"),
    ],
)
async def test_both_requires_acceptance_then_adds_suggested_quantities(
    setup, text, action
):
    session, _, calls, turn, _ = setup
    session.suggestions_offered = {
        "active": "side_bundle",
        "bundle_quantity": 2,
        "pairing": True,
    }
    await turn(text, action)
    assert calls == [("SIDE-RAITA", 2, "add"), ("SIDE-SALAD", 2, "add")]
    result = await turn("Quantity badlein", "waiter_change:bundle")
    assert result.reply == "Kitne?"
    assert [c["label"] for c in result.quick_replies] == ["2", "4", "Khud batata hoon"]
    updated = await turn("4", "waiter_qty:bundle:4")
    assert "quantity 4 kar di" in updated.reply
    assert "add ho gaya" not in updated.reply
    assert calls[-2:] == [("SIDE-RAITA", 4, "update"), ("SIDE-SALAD", 4, "update")]


@pytest.mark.parametrize(
    "text, code", [("sirf raita", "SIDE-RAITA"), ("only salad", "SIDE-SALAD")]
)
async def test_single_side_asks_quantity_without_adding_other(setup, text, code):
    session, _, calls, turn, _ = setup
    session.suggestions_offered = {
        "active": "side_bundle",
        "bundle_quantity": 2,
        "pairing": True,
    }
    result = await turn(text)
    assert not calls
    await turn("2", result.quick_replies[0]["action"])
    assert calls == [(code, 2, "add")]


async def test_full_menu_is_category_first_and_paged_at_eight(setup, monkeypatch):
    session, _, _, _, _ = setup
    extra = tuple(
        MenuItem(
            id=100 + n,
            menu_code=f"X{n:02}",
            name=f"Dish {n}",
            course="main",
            category="Pakistani",
            price_pkr=100,
        )
        for n in range(10)
    )
    snap = menu_cache.snapshot
    monkeypatch.setattr(
        menu_cache,
        "snapshot",
        menu_cache.MenuSnapshot(
            snap.items + extra,
            snap.available | frozenset((1, i.id) for i in extra),
            snap.pairings,
        ),
    )
    result = await browse(None, session, "browse_menu", "roman_ur")
    assert not result.suggested_items
    assert len(result.quick_replies) == len(CATEGORIES)
    first = await browse(None, session, "browse_category:pakistani:0", "roman_ur")
    assert len(first.suggested_items) == 8
    assert first.quick_replies[0]["label"] == "Aur dikhao"
    second = await browse(None, session, first.quick_replies[0]["action"], "roman_ur")
    assert 0 < len(second.suggested_items) <= 8
    assert not {x["code"] for x in first.suggested_items} & {
        x["code"] for x in second.suggested_items
    }


def test_quantity_suggestions_scale_without_mutating_cart():
    assert [waiter.suggested_quantity(n) for n in (1, 2, 3, 4, 5, 6)] == [
        1,
        1,
        2,
        2,
        3,
        3,
    ]

async def test_browsing_categories_preserves_pending_quantity(setup):
    session, _, calls, turn, _ = setup
    await turn("Add Raita", "add_item:SIDE-RAITA")
    request = session.suggestions_offered["quantity_request"]
    result = await turn("Full menu", "browse_menu")
    assert len(result.quick_replies) == 9
    assert session.suggestions_offered["quantity_request"] == request
    assert not calls
