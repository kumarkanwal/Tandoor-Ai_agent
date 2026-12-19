from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import CartItem, ChatSession, MenuAlias, MenuAvailability, MenuItem
from app.services import guided_chat
from app.services.menu_names import clean_selection, parse_addition


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ek chicken biryani add kar do", ("chicken biryani", 1)),
        ("aik Chicken Biryani chahiye", ("Chicken Biryani", 1)),
        ("do chikkan biryani dena", ("chikkan biryani", 2)),
        ("teen chicken biryani add kar do", ("chicken biryani", 3)),
        ("one chicken biryani please", None),
        ("Add 2 Chicken Biryani", ("Chicken Biryani", 2)),
        ("add two chicken biryani", ("chicken biryani", 2)),
        ("Chicken Biryani 2 add kar do", ("Chicken Biryani", 2)),
        ("nahi ek hi chahiye", None),
        ("aur ek chicken biryani", None),
    ],
)
def test_parse_typed_addition(text, expected):
    assert parse_addition(text) == expected


def test_clean_saved_pending_text():
    assert clean_selection("do chicken biryani add kar do") == ("chicken biryani", 2)
    assert clean_selection("MENU001") == ("MENU001", None)


class AsyncSessionAdapter:
    """Exercise the real cart queries against SQLite without an async driver."""

    def __init__(self, session):
        self.session = session

    async def scalars(self, statement):
        return self.session.scalars(statement)

    async def scalar(self, statement):
        return self.session.scalar(statement)

    async def flush(self):
        self.session.flush()

    def add(self, item):
        self.session.add(item)


@pytest.mark.parametrize(
    ("text", "quantity"),
    [
        ("ek chicken biryani add kar do", 1),
        ("do chikkan biryani add kar do", 2),
        ("Add 3 Chicken Biryani", 3),
    ],
)
async def test_pending_selection_applies_after_type_and_branch(
    monkeypatch, text, quantity
):
    engine = create_engine("sqlite://")
    for model in (MenuItem, MenuAlias, MenuAvailability, CartItem):
        model.__table__.create(engine)
    try:
        with Session(engine) as sql:
            sql.add(
                MenuItem(
                    id=1, menu_code="MENU001", name="Chicken Biryani", price_pkr=420
                )
            )
            sql.add(MenuAlias(menu_code="MENU001", phrase="chikkan biryani"))
            sql.add(MenuAvailability(branch_id=1, menu_item_id=1, is_available=True))
            sql.commit()
            db = AsyncSessionAdapter(sql)
            session = ChatSession()
            ctx = SimpleNamespace(session=session, db=db)

            async def set_details(_ctx, order_type=None, branch=None):
                if order_type:
                    session.order_type = order_type
                if branch:
                    session.branch_id = 1

            monkeypatch.setattr(guided_chat, "set_order_details", set_details)
            first = await guided_chat.handle(ctx, text, None)
            assert first.quick_replies == guided_chat.ORDER_CHIPS
            assert session.pending_items[0]["quantity"] == quantity
            await guided_chat.handle(ctx, "Dine-in", "set_order_type:dine_in")
            result = await guided_chat.handle(ctx, "PECHS", "set_branch:UTG-KHI-001")
            assert "Chicken Biryani add ho gaya" in result.reply
            line = sql.scalar(select(CartItem))
            assert line.menu_item_id == 1 and line.quantity == quantity
            assert session.pending_items == []
            assert session.cart_version == 1
    finally:
        engine.dispose()


async def test_old_pending_text_keeps_explicit_quantity(monkeypatch):
    from unittest.mock import AsyncMock

    session = ChatSession(
        branch_id=1,
        order_type="dine_in",
        pending_items=[{"item": "do chikkan biryani add kar do", "quantity": 1}],
    )
    change = AsyncMock(return_value={"item": "Chicken Biryani"})
    monkeypatch.setattr(guided_chat, "change_cart", change)
    await guided_chat.apply_pending(SimpleNamespace(session=session, db=None))
    change.assert_awaited_once_with(None, session, "chikkan biryani", 2, None, "add")
