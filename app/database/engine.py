import time
from functools import lru_cache

from sqlalchemy import event
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from app.core.config import get_settings
from app.core.timing import current_timing


class DatabaseConfigurationError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def get_engine() -> AsyncEngine:
    database_url = get_settings().database_url
    if database_url is None:
        raise DatabaseConfigurationError("DATABASE_URL is not configured.")

    try:
        url = make_url(database_url.get_secret_value())
    except ArgumentError as exc:
        raise DatabaseConfigurationError("DATABASE_URL is invalid.") from exc

    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+asyncpg")
    elif url.drivername != "postgresql+asyncpg":
        raise DatabaseConfigurationError(
            "DATABASE_URL must use PostgreSQL with the asyncpg driver."
        )

    query = dict(url.query)
    sslmode = query.pop("sslmode", None)
    query.pop("channel_binding", None)
    query.pop("ssl", None)
    url = url.set(query=query)

    connect_args = {
        "ssl": False
        if (
            url.host in {"localhost", "127.0.0.1", "::1"}
            and url.query.get("ci_local") == "1"
        )
        or (url.host == "tandoor-postgres" and sslmode == "disable")
        else "require"
    }
    url = url.difference_update_query(["ci_local"])
    engine = create_async_engine(
        url,
        pool_size=5,
        max_overflow=5,
        pool_pre_ping=True,
        pool_recycle=300,
        connect_args=connect_args,
    )
    if isinstance(engine, AsyncEngine):

        @event.listens_for(engine.sync_engine, "before_cursor_execute")
        def before_cursor_execute(
            conn, cursor, statement, parameters, context, executemany
        ):
            context._chat_query_started = time.perf_counter()

        @event.listens_for(engine.sync_engine, "after_cursor_execute")
        def after_cursor_execute(
            conn, cursor, statement, parameters, context, executemany
        ):
            timing = current_timing.get()
            if timing is not None:
                timing.db_ms.append(
                    round((time.perf_counter() - context._chat_query_started) * 1000, 1)
                )

    return engine


async def dispose_engine() -> None:
    from app.database.session import get_session_factory

    get_session_factory.cache_clear()
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
        get_engine.cache_clear()
