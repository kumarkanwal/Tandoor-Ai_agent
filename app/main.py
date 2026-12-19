import asyncio
import logging
import mimetypes
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.ai.router import warm_intents
from app.api.routes.health import router as health_router
from app.api.v1.router import router as api_v1_router
from app.core.config import get_settings
from app.database.engine import dispose_engine, get_engine
from app.database.session import get_session_factory
from app.services import business_settings, menu_cache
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


async def refresh_menu_loop() -> None:
    while True:
        await asyncio.sleep(60)
        try:
            await menu_cache.refresh()
        except Exception as exc:  # noqa: BLE001
            menu_cache.invalidate()
            logger.warning("Menu refresh failed: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    task = asyncio.create_task(cleanup_loop())
    try:
        async with get_engine().connect() as connection:
            await connection.execute(text("SELECT 1"))
        async with get_session_factory()() as db:
            await business_settings.refresh(db)
        await menu_cache.refresh()
    except Exception as exc:  # noqa: BLE001 - retain SQL fallback if startup fails
        logger.warning("Menu warmup failed: %s", type(exc).__name__)
    try:
        await asyncio.wait_for(warm_intents(), timeout=5)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Semantic warmup unavailable: %s", type(exc).__name__)
    refresh_task = asyncio.create_task(refresh_menu_loop())
    try:
        yield
    finally:
        task.cancel()
        refresh_task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        with suppress(asyncio.CancelledError):
            await refresh_task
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
    allow_headers=["Content-Type", "X-Admin-Key", "X-Requested-With"],
)

app.include_router(health_router)
app.include_router(api_v1_router)
# The slim production image has no system MIME entry for WebP.
mimetypes.add_type("image/webp", ".webp")
app.mount(
    "/static/menu",
    StaticFiles(directory=str(Path(__file__).resolve().parents[1] / "static" / "menu")),
    name="menu-images",
)


@app.middleware("http")
async def cache_widget_assets(request, call_next):
    response = await call_next(request)
    if (
        request.method in {"POST", "PATCH", "PUT", "DELETE"}
        and response.status_code < 400
        and any(
            path in request.url.path
            for path in ("/menu-items", "/menu-availability", "/pairings", "/menu-pairings")
        )
    ):
        menu_cache.invalidate()
        try:
            await menu_cache.refresh()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Menu refresh failed: %s", type(exc).__name__)
    if request.url.path.startswith("/static/menu/") and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.get("/widget/urban-tandoor-widget.js", include_in_schema=False)
def widget_bundle():
    path = (
        Path(__file__).resolve().parents[1]
        / "widget"
        / "dist"
        / "urban-tandoor-widget.js"
    )
    if not path.is_file():
        from fastapi import HTTPException

        raise HTTPException(404, "Widget has not been built.")
    return FileResponse(
        path,
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "healthy"}


@app.get("/", include_in_schema=False)
@app.get("/website", include_in_schema=False)
def demo(request: Request):
    name = "website.html" if request.url.path == "/website" else "index.html"
    return FileResponse(
        Path(__file__).resolve().parents[1] / "widget" / "demo" / name,
        headers={"Cache-Control": "no-store"},
    )


@app.get("/admin", include_in_schema=False)
@app.get("/admin/{path:path}", include_in_schema=False)
def admin_spa(path: str = ""):
    from fastapi import HTTPException
    root=Path(__file__).resolve().parents[1]/"admin"/"dist"
    target=(root/path).resolve()
    if not target.is_relative_to(root.resolve()):raise HTTPException(404)
    if target.is_file():
        return FileResponse(target,headers={"Cache-Control":"public, max-age=31536000, immutable"} if path.startswith("assets/") else {"Cache-Control":"no-store"})
    if path.startswith("assets/"):raise HTTPException(404)
    if not (root/"index.html").is_file():raise HTTPException(404,"Admin has not been built.")
    return FileResponse(root/"index.html",headers={"Cache-Control":"no-store"})
