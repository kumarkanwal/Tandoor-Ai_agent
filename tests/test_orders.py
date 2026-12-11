from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from pydantic import SecretStr

from app.ai.tools.session_tools import ToolContext
from app.ai.tools.session_tools import place_order as place_order_tool
from app.models import ChatSession, CustomerOrder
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
    with pytest.raises(CartError, match="cart changed"):
        await place_order(db, session, SimpleNamespace(), "token", True)


async def test_confirmation_cannot_apply_to_a_new_review_in_same_turn() -> None:
    session = ChatSession(stage="review", review_version=2, review_fingerprint="new")
    context = ToolContext(session, AsyncMock(), SimpleNamespace(), True, 1, "old")
    with pytest.raises(CartError, match="review changed"):
        await place_order_tool(context, "token")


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
