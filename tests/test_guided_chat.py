from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

from app.ai.agent import AgentResult
from app.models import ChatSession
from app.services import chat_sessions, guided_chat


async def test_pending_items_unknown_branch_and_memory_transcript(monkeypatch):
    session = ChatSession()
    db = SimpleNamespace(get=AsyncMock(return_value=SimpleNamespace(name="PECHS")))
    ctx = SimpleNamespace(session=session, db=db)
    cart = []

    async def set_details(_ctx, order_type=None, branch=None):
        if order_type:
            session.order_type = order_type
        if branch:
            session.branch_id = 1

    async def add(_db, _session, item, quantity, note, mode):
        cart.append({"name": item, "quantity": quantity})
        return {"item": item, "quantity": quantity}

    monkeypatch.setattr(guided_chat, "set_order_details", set_details)
    monkeypatch.setattr(guided_chat, "change_cart", add)
    first = await guided_chat.handle(ctx, "Add 1 Chicken Malai Boti", None)
    assert [chip["action"] for chip in first.quick_replies] == [
        "set_order_type:dine_in",
        "set_order_type:takeaway",
        "set_order_type:delivery",
    ]
    await guided_chat.handle(ctx, "Add 1 Chicken Tikka", None)
    unknown = await guided_chat.handle(ctx, "Select DHA branch", None)
    assert "DHA mein branch nahi hai" in unknown.reply
    assert unknown.quick_replies == guided_chat.BRANCH_CHIPS
    await guided_chat.handle(ctx, "PECHS", None)
    assert len(session.pending_items) == 2
    added = await guided_chat.handle(ctx, "Dine in", None)
    assert "Chicken Malai Boti" in added.reply and "Chicken Tikka" in added.reply
    assert len(cart) == 2 and session.pending_items == []
    branch = await guided_chat.state_answer(
        db, session, "which branch did I select?", {"lines": cart}
    )
    items = await guided_chat.state_answer(
        db, session, "what did I add?", {"lines": cart}
    )
    assert "PECHS" in branch.reply
    assert "Chicken Malai Boti" in items.reply and "Chicken Tikka" in items.reply


async def test_existing_branch_asks_for_order_type_and_inverse():
    session = ChatSession(branch_id=1)
    assert guided_chat.missing_details(session).quick_replies == guided_chat.ORDER_CHIPS
    session.branch_id = None
    session.order_type = "delivery"
    assert (
        guided_chat.missing_details(session).quick_replies == guided_chat.BRANCH_CHIPS
    )


async def test_agent_receives_history_and_session_state(monkeypatch):
    session = ChatSession(
        branch_id=1,
        order_type="dine_in",
        pending_items=[{"item": "Chicken Tikka", "quantity": 1}],
    )
    db = Mock()
    db.scalar = AsyncMock(return_value=session)
    db.commit = AsyncMock()
    messages = [
        SimpleNamespace(role="event" if i == 3 else "user", content=f"turn {i}")
        for i in range(12)
    ]
    history = AsyncMock(return_value=messages)
    cart = {"lines": [{"name": "Chicken Malai Boti"}], "bill": {}}
    agent = AsyncMock(return_value=AgentResult(reply="How can I help?"))
    monkeypatch.setattr(chat_sessions, "history", history)
    monkeypatch.setattr(chat_sessions, "view_cart", AsyncMock(return_value=cart))
    monkeypatch.setattr(chat_sessions, "run_agent", agent)
    await chat_sessions.send_message(db, session, "Tell me something else")
    assert history.await_args.args[2] == 12
    args, kwargs = agent.await_args
    assert len(args[2]) == 12 and "[Cart event] turn 3" in args[2][3]["content"]
    assert all(
        value in kwargs["state_block"]
        for value in (
            "branch_id=1",
            "order_type=dine_in",
            "Chicken Tikka",
            "Chicken Malai Boti",
        )
    )
