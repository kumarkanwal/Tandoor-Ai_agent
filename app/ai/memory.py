"""In-memory chat history, separated by conversation_id.

Note: stored in RAM, so it resets when the server restarts.
"""

from collections import defaultdict

MAX_MESSAGES = 20  # keep last 10 user + 10 assistant messages

_conversations: dict[str, list[dict[str, str]]] = defaultdict(list)
_pending_orders: dict[str, dict] = {}


def get_pending_order(conversation_id: str) -> dict | None:
    return _pending_orders.get(conversation_id)


def set_pending_order(conversation_id: str, order: dict) -> None:
    _pending_orders[conversation_id] = order


def clear_pending_order(conversation_id: str) -> None:
    _pending_orders.pop(conversation_id, None)


def get_history(conversation_id: str) -> list[dict[str, str]]:
    return list(_conversations[conversation_id])


def add_turn(conversation_id: str, user_message: str, assistant_reply: str) -> None:
    history = _conversations[conversation_id]
    history.append({"role": "user", "content": user_message})
    history.append({"role": "assistant", "content": assistant_reply})
    del history[:-MAX_MESSAGES]  # trim old messages


def clear_history(conversation_id: str) -> bool:
    clear_pending_order(conversation_id)
    return _conversations.pop(conversation_id, None) is not None
