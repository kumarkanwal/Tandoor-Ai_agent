import secrets
from typing import Annotated

from fastapi import Header, HTTPException, Request

from app.core.config import get_settings


def require_admin(x_admin_key: Annotated[str | None, Header()] = None) -> None:
    key = get_settings().admin_api_key
    if (
        not key
        or not x_admin_key
        or not secrets.compare_digest(key.get_secret_value(), x_admin_key)
    ):
        raise HTTPException(status_code=401, detail="Invalid admin credentials.")


def require_admin_for_writes(
    request: Request, x_admin_key: Annotated[str | None, Header()] = None
) -> None:
    sensitive = any(
        request.url.path.startswith(f"/api/v1/{resource}")
        for resource in ("ingredients", "suppliers", "recipe-items")
    )
    if request.method not in {"GET", "HEAD", "OPTIONS"} or (
        sensitive and request.method in {"GET", "HEAD"}
    ):
        require_admin(x_admin_key)
