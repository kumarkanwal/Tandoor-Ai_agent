from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.models import ChatSession
from app.services import cart


async def test_cart_requires_branch_and_rejects_bulk() -> None:
    db = AsyncMock()
    session = ChatSession()
    with pytest.raises(cart.CartError, match="branch"):
        await cart.change_cart(db, session, "rice", 1, None, "add")
    session.branch_id = 1
    session.order_type = "takeaway"
    with pytest.raises(cart.CartError, match="1 to 20"):
        await cart.change_cart(db, session, "rice", 21, None, "add")


async def test_add_to_cart_uses_server_price_and_increments_version(
    monkeypatch,
) -> None:
    session = ChatSession(id=uuid4(), branch_id=1, order_type="takeaway")
    item = SimpleNamespace(id=10, name="Rice", price_pkr=500)
    monkeypatch.setattr(cart, "resolve_item", AsyncMock(return_value=item))
    db = Mock()
    db.scalar = AsyncMock(return_value=None)
    db.flush = AsyncMock()
    result = await cart.change_cart(db, session, "Rice", 2, None, "add")
    assert result == {"item": "Rice", "quantity": 2}
    assert db.add.call_args.args[0].menu_item_id == 10
    assert session.cart_version == 1


async def test_cart_button_quantity_change_invalidates_review(monkeypatch) -> None:
    session = ChatSession(
        id=uuid4(),
        branch_id=1,
        order_type="takeaway",
        stage="review",
        cart_version=5,
        review_version=5,
    )
    item = SimpleNamespace(id=10, name="Rice", menu_code="MENU010", price_pkr=500)
    existing = SimpleNamespace(quantity=1, note=None)
    monkeypatch.setattr(cart, "resolve_item", AsyncMock(return_value=item))
    db = Mock()
    db.scalar = AsyncMock(return_value=existing)
    db.flush = AsyncMock()
    await cart.change_cart(db, session, "MENU010", 2, None, "update")
    assert existing.quantity == 2
    assert session.cart_version == 6
    assert session.review_version != session.cart_version
