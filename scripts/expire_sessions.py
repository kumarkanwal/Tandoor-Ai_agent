"""Expire idle sessions and clear their carts once."""

import asyncio

from app.core.config import get_settings
from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.services.chat_sessions import cleanup_expired


async def main() -> None:
    try:
        async with get_session_factory()() as db:
            count = await cleanup_expired(db, get_settings().session_idle_hours)
        print(f"Expired sessions: {count}")
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
