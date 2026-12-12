import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import cohere
import httpx
import pytest
from sqlalchemy.dialects import postgresql

from app.ai import agent
from app.ai.tools.registry import SESSION_SCHEMAS
from app.ai.tools.session_tools import ToolContext, set_order_details
from app.models import Branch, ChatSession
from app.services import chat_sessions
from app.services.cart import CartError


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("dine_in", "dine_in"),
        (" Dine-In ", "dine_in"),
        ("dine in", "dine_in"),
        ("dinein", "dine_in"),
        ("table", "dine_in"),
        ("table par", "dine_in"),
        ("takeaway", "takeaway"),
        ("take away", "takeaway"),
        ("take-away", "takeaway"),
        ("pickup", "takeaway"),
        ("pick up", "takeaway"),
        ("parcel", "takeaway"),
        ("le jayenge", "takeaway"),
        ("delivery", "delivery"),
        ("home delivery", "delivery"),
        ("deliver", "delivery"),
        ("ghar par", "delivery"),
    ],
)
async def test_order_type_variants_are_saved(value: str, expected: str) -> None:
    session = ChatSession()
    db = Mock()
    db.flush = AsyncMock()
    result = await set_order_details(ToolContext(session, db, Mock()), order_type=value)
    assert session.order_type == expected
    assert result["order_type"] == expected
    assert session.cart_version == 1


@pytest.mark.parametrize(
    ("value", "code", "branch_id"),
    [
        ("pechs", "UTG-KHI-001", 1),
        (" PECHS branch ", "UTG-KHI-001", 1),
        ("utg-khi-001", "UTG-KHI-001", 1),
        ("gulshan", "UTG-KHI-002", 2),
        ("gulshan-e-iqbal", "UTG-KHI-002", 2),
        ("GULSHAN E IQBAL BRANCH", "UTG-KHI-002", 2),
        ("UTG-KHI-002", "UTG-KHI-002", 2),
    ],
)
async def test_branch_alias_resolves_to_active_branch(
    value: str, code: str, branch_id: int
) -> None:
    branch = Branch(id=branch_id, branch_code=code, name="Demo branch")
    db = Mock()
    db.scalars = AsyncMock(return_value=Mock(all=Mock(return_value=[branch])))
    db.flush = AsyncMock()
    session = ChatSession()
    await set_order_details(ToolContext(session, db, Mock()), branch=value)
    assert session.branch_id == branch_id
    statement = db.scalars.await_args.args[0].compile(dialect=postgresql.dialect())
    assert code in statement.params.values()
    assert "branch.is_active IS true" in str(statement)


async def test_unknown_order_type_rejected_without_mutation() -> None:
    session = ChatSession()
    db = Mock()
    db.flush = AsyncMock()
    with pytest.raises(CartError, match="Choose dine_in"):
        await set_order_details(
            ToolContext(session, db, Mock()), order_type="spaceship"
        )
    assert session.order_type is None
    db.flush.assert_not_awaited()


async def test_equivalent_order_type_does_not_invalidate_cart() -> None:
    session = ChatSession(order_type="dine_in", cart_version=3)
    db = Mock()
    db.flush = AsyncMock()
    await set_order_details(ToolContext(session, db, Mock()), order_type="dine-in")
    assert session.cart_version == 3


async def test_unknown_branch_does_not_partially_change_order() -> None:
    session = ChatSession(order_type="takeaway", cart_version=3)
    db = Mock()
    db.scalars = AsyncMock(return_value=Mock(all=Mock(return_value=[])))
    db.flush = AsyncMock()
    with pytest.raises(CartError, match="choose one"):
        await set_order_details(
            ToolContext(session, db, Mock()), order_type="delivery", branch="unknown"
        )
    assert session.order_type == "takeaway"
    assert session.cart_version == 3
    db.flush.assert_not_awaited()


@pytest.mark.parametrize("value", ["", "   "])
async def test_blank_branch_is_rejected(value: str) -> None:
    session = ChatSession()
    db = Mock()
    db.scalars = AsyncMock()
    db.flush = AsyncMock()
    with pytest.raises(CartError, match="choose one"):
        await set_order_details(ToolContext(session, db, Mock()), branch=value)
    db.scalars.assert_not_awaited()
    db.flush.assert_not_awaited()


def test_tool_schema_lists_canonical_order_types_and_translation_hints() -> None:
    schema = next(
        item
        for item in SESSION_SCHEMAS
        if item["function"]["name"] == "set_order_details"
    )
    order_type = schema["function"]["parameters"]["properties"]["order_type"]
    assert order_type["enum"] == ["dine_in", "takeaway", "delivery"]
    assert "table par" in order_type["description"]
    assert "le jayenge" in order_type["description"]
    assert "ghar par" in order_type["description"]


async def test_agent_saves_roman_urdu_order_details(monkeypatch) -> None:
    """Exercise the real Cohere request format, dispatcher and session commit."""
    responses = iter(
        [
            {
                "id": "classify",
                "finish_reason": "COMPLETE",
                "message": {
                    "role": "assistant",
                    "content": [{"type": "text", "text": '["order_taking"]'}],
                },
            },
            {
                "id": "tool",
                "finish_reason": "TOOL_CALL",
                "message": {
                    "role": "assistant",
                    "tool_plan": "Set the order details.",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "type": "function",
                            "function": {
                                "name": "set_order_details",
                                "arguments": json.dumps(
                                    {
                                        "order_type": "dine-in",
                                        "branch": "PECHS branch",
                                        "party_size": 2,
                                    }
                                ),
                            },
                        }
                    ],
                },
            },
            {
                "id": "final",
                "finish_reason": "COMPLETE",
                "message": {
                    "role": "assistant",
                    "content": [
                        {
                            "type": "text",
                            "text": "PECHS mein dine-in, 2 logon ke liye. Aap kya order karna chahenge?",
                        }
                    ],
                },
            },
        ]
    )
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        return httpx.Response(200, json=next(responses))

    client = cohere.AsyncClientV2(
        api_key="test",
        httpx_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setattr(agent, "get_cohere_client", lambda: client)
    monkeypatch.setattr(
        agent, "get_settings", lambda: SimpleNamespace(llm_model="test")
    )
    monkeypatch.setattr(chat_sessions, "history", AsyncMock(return_value=[]))
    monkeypatch.setattr(
        chat_sessions, "view_cart", AsyncMock(return_value={"lines": [], "bill": {}})
    )
    session = ChatSession(id=uuid4())
    db = Mock()
    db.scalar = AsyncMock(return_value=session)
    db.scalars = AsyncMock(
        return_value=Mock(
            all=Mock(
                return_value=[Branch(id=1, branch_code="UTG-KHI-001", name="PECHS")]
            )
        )
    )
    db.flush = AsyncMock()
    db.commit = AsyncMock()

    @asynccontextmanager
    async def savepoint():
        yield

    db.begin_nested = savepoint
    result, _ = await chat_sessions.send_message(
        db, session, "dine-in, PECHS, hum 2 log hain"
    )

    assert (session.order_type, session.branch_id, session.party_size) == (
        "dine_in",
        1,
        2,
    )
    assert "branch" not in result.reply.casefold()
    assert "pechs" in result.reply.casefold()
    db.commit.assert_awaited_once()
    sent_schema = next(
        item
        for item in requests[1]["tools"]
        if item["function"]["name"] == "set_order_details"
    )
    assert sent_schema["function"]["parameters"]["properties"]["order_type"][
        "enum"
    ] == ["dine_in", "takeaway", "delivery"]
