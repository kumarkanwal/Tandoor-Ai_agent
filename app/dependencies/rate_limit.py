"""Process-local sliding-window limits for chat messages."""

import time
from collections import deque
from threading import Lock
from uuid import UUID

from fastapi import HTTPException, Request

from app.core.config import get_settings

_hits: dict[tuple[str, str], deque[float]] = {}
_lock = Lock()


def limit_message(request: Request, session_id: UUID) -> None:
    now = time.monotonic()
    limit = get_settings().message_rate_limit
    ip = request.client.host if request.client else "unknown"
    keys = (("session", str(session_id)), ("ip", ip))
    with _lock:
        for key in list(_hits):
            queue = _hits[key]
            while queue and queue[0] <= now - 60:
                queue.popleft()
            if not queue:
                del _hits[key]
        queues = [_hits.setdefault(key, deque()) for key in keys]
        if any(len(queue) >= limit for queue in queues):
            raise HTTPException(
                status_code=429,
                detail="Too many messages. Please try again shortly.",
                headers={"Retry-After": "60"},
            )
        for queue in queues:
            queue.append(now)
