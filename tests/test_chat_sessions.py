from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import httpx
import pytest

from app.dependencies.database import get_session
from app.main import app
from app.models import ChatSession
from app.services import chat_sessions


def test_language_detection() -> None:
    assert chat_sessions.detect_language("Mujhe biryani chahiye") == "roman_ur"
    assert chat_sessions.detect_language("I would like rice") == "en"


async def test_expired_session_is_rejected() -> None:
    db = AsyncMock()
    session = ChatSession(last_activity_at=datetime.now(UTC) - timedelta(hours=25))
    db.get.return_value = session
    db.scalar.return_value = session
    with pytest.raises(chat_sessions.SessionExpired):
        await chat_sessions.get_session(db, uuid4())


async def test_message_loads_history_and_persists_turn(monkeypatch) -> None:
    session = ChatSession()
    db = Mock()
    db.commit = AsyncMock()
    db.scalar = AsyncMock(return_value=session)
    monkeypatch.setattr(
        chat_sessions,
        "history",
        AsyncMock(return_value=[SimpleNamespace(role="assistant", content="Hello")]),
    )
    agent = AsyncMock(
        return_value=SimpleNamespace(reply="Ji", tools_used=[], review=None, order=None)
    )
    monkeypatch.setattr(chat_sessions, "run_agent", agent)
    monkeypatch.setattr(chat_sessions, "route_message", lambda text: None)
    monkeypatch.setattr(
        chat_sessions, "view_cart", AsyncMock(return_value={"lines": [], "bill": {}})
    )

    await chat_sessions.send_message(db, session, "Mujhe rice chahiye")

    assert agent.await_args.kwargs["state_block"].find("language=roman_ur") >= 0
    assert agent.await_args.args[2] == [{"role": "assistant", "content": "Hello"}]
    assert [call.args[0].role for call in db.add.call_args_list] == [
        "user",
        "assistant",
    ]
    db.commit.assert_awaited_once()


async def test_create_session_returns_static_greeting(monkeypatch) -> None:
    session_id = uuid4()
    monkeypatch.setattr(
        chat_sessions,
        "create_session",
        AsyncMock(return_value=SimpleNamespace(id=session_id)),
    )

    async def fake_db():
        yield AsyncMock()

    app.dependency_overrides[get_session] = fake_db
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            response = await client.post("/api/v1/chat/sessions")
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["session_id"] == str(session_id)
    assert response.json()["greeting"] == chat_sessions.GREETING
    assert response.json()["quick_replies"] == chat_sessions.QUICK_REPLIES
