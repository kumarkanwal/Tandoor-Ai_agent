from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import SecretStr

from app.ai.tools.session_tools import ToolContext
from app.ai.tools.session_tools import place_order as place_order_tool
from app.models import ChatSession, CustomerOrder
from app.services import orders
from app.services.cart import CartError
from app.services.orders import (
    confirmation_token,
    normalize_phone,
    place_order,
    transition_order,
)


@pytest.mark.parametrize("value", ["03123456789", "0312-3456789", "+923123456789"])
def test_phone_normalization(value: str) -> None:
    assert normalize_phone(value) == "+923123456789"


def test_invalid_phone_rejected() -> None:
    with pytest.raises(CartError, match="03XX"):
        normalize_phone("123")


def test_confirmation_token_changes_with_review_version() -> None:
    settings = SimpleNamespace(order_token_secret=SecretStr("secret"))
    session = ChatSession(review_fingerprint="a" * 64, review_version=1)
    first = confirmation_token(session, settings)
    session.review_version = 2
    assert confirmation_token(session, settings) != first


async def test_order_requires_explicit_confirmation() -> None:
    with pytest.raises(CartError, match="explicitly confirm"):
        await place_order(AsyncMock(), ChatSession(), SimpleNamespace(), "token", False)


async def test_changed_cart_rejects_confirmation() -> None:
    session = ChatSession(
        stage="review", cart_version=2, review_version=1, review_fingerprint="a" * 64
    )
    db = Mock()
    db.scalar = AsyncMock(return_value=None)
    db.flush = AsyncMock()
    with pytest.raises(CartError, match="cart changed"):
        await place_order(db, session, SimpleNamespace(), "token", True)


async def test_confirmation_cannot_apply_to_a_new_review_in_same_turn() -> None:
    session = ChatSession(stage="review", review_version=2, review_fingerprint="new")
    context = ToolContext(session, AsyncMock(), SimpleNamespace(), True, 1, "old")
    with pytest.raises(CartError, match="review changed"):
        await place_order_tool(context, "token")


async def test_price_change_requires_another_review(monkeypatch) -> None:
    settings = SimpleNamespace(order_token_secret=SecretStr("secret"))
    session = ChatSession(
        stage="review", cart_version=1, review_version=1, review_fingerprint="a" * 64
    )
    token = confirmation_token(session, settings)
    db = Mock()
    db.scalar = AsyncMock(return_value=None)
    db.flush = AsyncMock()
    monkeypatch.setattr(
        orders,
        "current_review",
        AsyncMock(return_value={"cart": {"bill": {"total": 999}}}),
    )
    result = await place_order(db, session, settings, token, True)
    assert result["review_required"] is True
    assert result["cart"]["bill"]["total"] == 999
    db.add.assert_not_called()


async def test_duplicate_confirmation_returns_existing_order() -> None:
    order = SimpleNamespace(
        order_number="UTG-PECHS-000001",
        status="placed",
        total_pkr=100,
        payment_method="pay_at_counter",
    )
    db = Mock()
    db.scalar = AsyncMock(return_value=order)
    result = await place_order(db, ChatSession(), SimpleNamespace(), "same-token", True)
    assert result["order_number"] == order.order_number
    db.add.assert_not_called()


async def test_delivery_below_minimum_reports_required_minimum(monkeypatch) -> None:
    session = ChatSession(
        branch_id=1,
        order_type="delivery",
        customer_id=1,
        delivery_address="Demo road",
        landmark="Demo landmark",
    )
    db = AsyncMock()
    monkeypatch.setattr(
        orders,
        "view_cart",
        AsyncMock(
            return_value={
                "lines": [{"menu_item_id": 1}],
                "bill": {"subtotal": 475, "delivery_shortfall": 25},
            }
        ),
    )
    with pytest.raises(orders.DeliveryMinimumError) as error:
        await orders.current_review(db, session, SimpleNamespace())
    assert error.value.minimum == 500


def test_status_transition_records_history_and_guards_staff_cancellation() -> None:
    order = CustomerOrder(
        id=1,
        reference="X",
        branch_id=1,
        customer_name="A",
        phone="03123456789",
        fulfillment="takeaway",
        status="accepted",
        total_pkr=100,
    )
    db = Mock()
    with pytest.raises(CartError):
        transition_order(db, order, "cancelled", "bot")
    transition_order(db, order, "preparing", "staff")
    assert order.status == "preparing"
    assert db.add.call_args.args[0].from_status == "accepted"
