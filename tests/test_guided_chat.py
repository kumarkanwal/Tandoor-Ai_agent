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


async def test_chip_checkout_never_needs_agent(monkeypatch):
    from app.models import MenuItem
    from app.services import menu_cache

    session = ChatSession()
    db = Mock(
        scalar=AsyncMock(return_value=session), commit=AsyncMock(), flush=AsyncMock()
    )
    items = tuple(
        MenuItem(
            id=n,
            menu_code=str(n),
            name=name,
            course=course,
            price_pkr=100,
            spice_level=2,
            prep_time_minutes=10,
        )
        for n, (name, course) in enumerate(
            [
                ("Karahi", "main"),
                ("Naan", "bread"),
                ("Tikka", "starter"),
                ("Mineral Water", "drink"),
            ],
            1,
        )
    )
    monkeypatch.setattr(
        menu_cache,
        "snapshot",
        menu_cache.MenuSnapshot(
            items, frozenset((1, i.id) for i in items), ((1, 2, 0),)
        ),
    )
    cart = {
        "lines": [],
        "bill": {"subtotal": 200, "gst_amount": 30, "delivery_fee": 0, "total": 230},
    }

    async def details(ctx, **kwargs):
        for key, value in kwargs.items():
            if key == "branch":
                session.branch_id = 1
            else:
                setattr(session, key, value)

    async def add(db, session, code, quantity, *args):
        item = items[int(code) - 1]
        cart["lines"].append(
            {
                "menu_code": code,
                "course": item.course,
                "name": item.name,
                "quantity": quantity,
                "unit_price": 100,
                "line_total": 100,
            }
        )
        return {"item": item.name}

    async def contact(ctx, name, phone):
        session.customer_id = 1

    async def review(*args):
        session.stage = "review"
        session.review_version = session.cart_version
        session.review_fingerprint = "review"
        return {"cart": cart, "confirmation_token": "test"}

    async def place(*args):
        session.stage = "ordered"
        return {"order_number": "DEMO", "total": 230, "status": "placed"}

    agent = AsyncMock(side_effect=AssertionError("unexpected model call"))
    monkeypatch.setattr(chat_sessions, "run_agent", agent)
    monkeypatch.setattr(chat_sessions, "view_cart", AsyncMock(return_value=cart))
    monkeypatch.setattr(guided_chat, "set_order_details", details)
    monkeypatch.setattr(guided_chat, "change_cart", add)
    monkeypatch.setattr(guided_chat, "set_customer_details", contact)
    monkeypatch.setattr(guided_chat.orders, "review_order", review)
    monkeypatch.setattr(guided_chat.orders, "place_order", place)
    result = AgentResult(chat_sessions.GREETING)
    chips = chat_sessions.QUICK_REPLIES
    for action in (
        "browse_spicy",
        "add_item:1",
        "set_order_type:dine_in",
        "set_branch:UTG-KHI-001",
        "set_party_size:2",
        "share_mode:share",
        "decline_suggestion:serving",
        "accept_pairing",
        "waiter_qty:2:1",
        "decline_suggestion:starter",
        "decline_suggestion:drink",
        "decline_suggestion:dessert",
        "done_adding",
        None,
        "confirm_order",
    ):
        if action == "add_item:1":
            assert result.suggested_items[0]["name"] == "Karahi"
            text = "Add 1 Karahi"
        elif action:
            text = next(
                (chip["label"] for chip in chips if chip["action"] == action), None
            )
            assert text is not None, (action, chips, result.reply)
        else:
            text = "Demo Guest, 03009998765"
        result, _ = await chat_sessions.send_message(
            db, session, text, action, initial_cart=cart
        )
        if action is None:
            assert result.receipt["bill"]["total"] == 230
            assert "confirmation_token" not in result.receipt
            assert "Karahi" in result.reply and "\nTotal: Rs 230" in result.reply
        chips = result.quick_replies
        assert result.reply
        if action != "done_adding":
            assert chips
        else:
            assert "naam aur number" in result.reply
    assert [item["name"] for item in cart["lines"]] == ["Karahi", "Naan"]
    assert result.order["status"] == "placed"
    assert chips == guided_chat.PLACED
    agent.assert_not_called()


async def test_branch_already_known_keeps_pending_quantity_and_asks_only_type():
    ctx = SimpleNamespace(session=ChatSession(branch_id=1))
    result = await guided_chat.handle(ctx, "Add 2 Chicken Malai Boti", None)
    assert result.quick_replies == guided_chat.ORDER_CHIPS
    assert "branch" not in result.reply.lower()
    assert ctx.session.pending_items == [{"item": "Chicken Malai Boti", "quantity": 2}]
