from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models import ChatSession, MenuItem
from app.services import guided_chat as guided
from app.services import menu_cache
from scripts.seed_menu_attributes import pairing_codes
from scripts.sync_menu_catalog import DEFAULT_CATALOG, read_aliases


@pytest.fixture
def setup(monkeypatch):
    session = ChatSession(
        order_type="dine_in", branch_id=1, party_size=3, language="roman_ur"
    )
    ctx = SimpleNamespace(session=session, db=MagicMock())
    change = AsyncMock()
    monkeypatch.setattr(guided, "change_cart", change)
    items = (
        MenuItem(id=1, menu_code="MENU001", name="Chicken Biryani"),
        MenuItem(id=2, menu_code="MENU002", name="Beef Biryani"),
    )
    monkeypatch.setattr(
        menu_cache,
        "snapshot",
        menu_cache.MenuSnapshot(
            items, frozenset([(1, 1), (1, 2)]), (), tuple(read_aliases(DEFAULT_CATALOG))
        ),
    )
    cart = {
        "lines": [
            {
                "name": "Chicken Biryani",
                "menu_code": "MENU001",
                "quantity": 2,
                "course": "main",
                "serves_persons": 1,
            }
        ]
    }
    return ctx, cart, change


@pytest.mark.parametrize(
    ("phrase", "qty"),
    [
        ("Chicken biryani ek hi chahiye", 1),
        ("only 1 Chicken Biryani", 1),
        ("we want only 1 chicken biryani", 1),
        ("reduce chicken biryani to 1", 1),
        ("chicken biryani 2 kar do", 2),
        ("chicken biryani hata do", 0),
        ("chicken biryani nikal do", 0),
        ("remove chicken biryani", 0),
        ("aur ek chicken biryani", 3),
        ("CHickend biryani ek hi chahiya", 1),
        ("sirf aik chikkan biryani", 1),
        ("chicken biryani teen kar do", 3),
        ("increase chicken biryani by 2", 4),
        ("chicken biryani ek kam kar do", 1),
        ("change chicken biryani to five", 5),
        ("bas char chicken biryani", 4),
        ("chicken biryani paanch kar do", 5),
        ("cancel chicken biryani", 0),
    ],
)
async def test_edit(setup, phrase, qty):
    ctx, cart, change = setup
    result = await guided.handle(ctx, phrase, None, cart)
    assert result.reply.startswith("✅")
    change.assert_awaited_once_with(ctx.db, ctx.session, "MENU001", qty, None, "update")


@pytest.mark.parametrize(
    "phrase",
    [
        "Chicken Biryani ki jagah Beef Biryani",
        "Beef Biryani instead of Chicken Biryani",
        "replace chicken biryani with beef biryani",
    ],
)
async def test_swap(setup, phrase):
    ctx, cart, change = setup
    await guided.handle(ctx, phrase, None, cart)
    assert [c.args[2:] for c in change.await_args_list] == [
        ("MENU002", 2, None, "add"),
        ("MENU001", 0, None, "update"),
    ]


async def test_ambiguous(setup):
    ctx, cart, change = setup
    result = await guided.handle(ctx, "remove tikka", None, cart)
    assert result.quick_replies and not result.suggested_items
    cart["lines"].append(
        {"name": "Beef Biryani", "menu_code": "MENU002", "quantity": 2}
    )
    result = await guided.handle(ctx, "remove biryani", None, cart)
    assert len(result.quick_replies) == 2
    change.assert_not_awaited()
    await guided.handle(ctx, "Beef Biryani", "edit_item:MENU002", cart)
    assert change.await_args.args[2:4] == ("MENU002", 0)


@pytest.mark.parametrize("answer", ["haan", "nahi"])
async def test_share_requires_yes(setup, answer):
    ctx, cart, change = setup
    question = await guided.handle(ctx, "Share karenge", None, cart)
    assert "3 kar doon" in question.reply and question.quick_replies
    change.assert_not_awaited()
    await guided.handle(ctx, answer, None, cart)
    assert change.await_count == int(answer == "haan")


async def test_legacy_naan(setup):
    ctx, cart, change = setup
    ctx.session.suggestions_offered = {"active": "pairing", "code": "MENU045"}
    result = await guided.handle(
        ctx, "Plain biryani ka sth plain naan kon khata ha", None, cart
    )
    assert (
        "naan nahi" in result.reply
        and "raita ya salad" in result.reply
        and result.quick_replies
    )
    change.assert_not_awaited()


def test_rice_pairings():
    for name in ("Chicken Biryani", "Beef Pulao", "Egg Fried Rice"):
        codes = pairing_codes(MenuItem(name=name, course="main", menu_code="X"))
        assert not {"MENU045", "MENU048"}.intersection(codes)
        assert codes[-1] == "MENU100"
    assert guided.money("1829.00") == "Rs 1,829"


async def test_edit_dismisses_pending_offer(setup):
    ctx, cart, _ = setup
    ctx.session.suggestions_offered = {
        "share": True,
        "active": "pairing",
        "code": "MENU032",
    }
    result = await guided.handle(ctx, "only 1 chicken biryani", None, cart)
    cart["lines"][0]["quantity"] = 1
    cart["bill"] = {"subtotal": 420, "total": 483}
    await guided.guide(ctx, result, cart, True)
    assert result.reply == "✅ Chicken Biryani ab 1 hai. Cart: 1 item · Rs 420"
    assert not ctx.session.suggestions_offered.get("active")
    assert result.quick_replies == guided.CHECKOUT
