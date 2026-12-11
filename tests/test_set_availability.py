from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from sqlalchemy.dialects import postgresql

from scripts.set_availability import choose_one, parse_args, set_availability


def test_arguments_require_explicit_scope() -> None:
    assert parse_args(["--all"]).all
    options = parse_args(["--branch", "PECHS", "--item", "MENU001", "--unavailable"])
    assert options.unavailable and options.branch == "PECHS"
    with pytest.raises(SystemExit):
        parse_args([])
    with pytest.raises(SystemExit):
        parse_args(["--all", "--unavailable"])


def test_ambiguous_name_requires_more_specific_identifier() -> None:
    choices = [
        SimpleNamespace(name="Chicken Karahi", menu_code="CH"),
        SimpleNamespace(name="Mutton Karahi", menu_code="MU"),
    ]
    with pytest.raises(ValueError, match="Ambiguous"):
        choose_one(choices, "karahi", "menu_code", "item")
    assert choose_one(choices, "CH", "menu_code", "item") is choices[0]


async def test_all_upserts_active_items_at_both_branches() -> None:
    branches = [
        SimpleNamespace(id=1, branch_code="UTG-KHI-001"),
        SimpleNamespace(id=2, branch_code="UTG-KHI-002"),
    ]
    items = [SimpleNamespace(id=10), SimpleNamespace(id=11)]
    db = Mock()
    db.scalars = AsyncMock(
        side_effect=[
            Mock(all=Mock(return_value=branches)),
            Mock(all=Mock(return_value=items)),
        ]
    )
    db.execute = AsyncMock()

    count, branch_count, item_count = await set_availability(
        db, branch=None, item=None, available=True
    )

    assert (count, branch_count, item_count) == (4, 2, 2)
    sql = str(db.execute.await_args.args[0].compile(dialect=postgresql.dialect()))
    assert "ON CONFLICT (branch_id, menu_item_id) DO UPDATE" in sql
    assert "is_available" in sql


async def test_unknown_item_does_not_write() -> None:
    branches = [SimpleNamespace(id=1, branch_code="UTG-KHI-001", name="PECHS")]
    db = Mock()
    db.scalars = AsyncMock(
        side_effect=[
            Mock(all=Mock(return_value=branches)),
            Mock(all=Mock(return_value=[])),
        ]
    )
    db.execute = AsyncMock()
    with pytest.raises(ValueError, match="No matching active item"):
        await set_availability(db, branch="PECHS", item="unknown", available=False)
    db.execute.assert_not_awaited()


async def test_one_item_can_be_marked_unavailable_at_one_branch() -> None:
    branch = SimpleNamespace(id=1, branch_code="UTG-KHI-001", name="PECHS")
    item = SimpleNamespace(id=10, menu_code="MENU001", name="Chicken Biryani")
    db = Mock()
    db.scalars = AsyncMock(
        side_effect=[
            Mock(all=Mock(return_value=[branch])),
            Mock(all=Mock(return_value=[item])),
        ]
    )
    db.execute = AsyncMock()
    assert await set_availability(
        db, branch="PECHS", item="MENU001", available=False
    ) == (1, 1, 1)
    params = db.execute.await_args.args[0].compile(dialect=postgresql.dialect()).params
    assert params["is_available_m0"] is False
