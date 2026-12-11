import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes.health import router as health_router
from app.api.v1.router import router as api_v1_router
from app.core.config import get_settings
from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.services.chat_sessions import cleanup_expired

logger = logging.getLogger(__name__)


async def cleanup_loop() -> None:
    while True:
        await asyncio.sleep(3600)
        try:
            async with get_session_factory()() as db:
                await cleanup_expired(db, get_settings().session_idle_hours)
        except Exception as exc:  # noqa: BLE001 - keep the cleanup loop alive
            logger.warning("Session cleanup failed: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(cleanup_loop())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        await dispose_engine()


app = FastAPI(
    title="Urban Tandoor & Grill – Restaurant Assistant BOT",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        origin.strip()
        for origin in get_settings().allowed_origins.split(",")
        if origin.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Admin-Key"],
)

app.include_router(health_router)
app.include_router(api_v1_router)


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "healthy"}
