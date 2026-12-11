"""Validate and store menu photographs without trusting uploaded filenames."""

import io
import re
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MenuItem

ROOT = Path(__file__).resolve().parents[2] / "static" / "menu"
MAX_BYTES = 5 * 1024 * 1024
ALLOWED = {"JPEG", "PNG", "WEBP"}


class ImageError(ValueError):
    pass


def convert_image(data: bytes) -> bytes:
    if not data or len(data) > MAX_BYTES:
        raise ImageError("Image must be no larger than 5 MB.")
    try:
        with Image.open(io.BytesIO(data)) as source:
            if source.format not in ALLOWED:
                raise ImageError("Only JPEG, PNG and WebP images are accepted.")
            if source.width * source.height > 40_000_000:
                raise ImageError("Image dimensions are too large.")
            source.verify()
        with Image.open(io.BytesIO(data)) as source:
            image = ImageOps.exif_transpose(source).convert(
                "RGBA" if "A" in source.getbands() else "RGB"
            )
            if image.width > 800:
                image.thumbnail((800, image.height), Image.Resampling.LANCZOS)
            output = io.BytesIO()
            image.save(output, format="WEBP", quality=85)
            return output.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        ValueError,
        Image.DecompressionBombError,
    ) as exc:
        if isinstance(exc, ImageError):
            raise
        raise ImageError("Invalid or unsupported image.") from exc


def image_path(menu_code: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9_-]+", menu_code):
        raise ImageError("Menu code cannot be used as an image filename.")
    return ROOT / f"{menu_code}.webp"


async def save_image(db: AsyncSession, item: MenuItem, data: bytes) -> MenuItem:
    converted = convert_image(data)
    path = image_path(item.menu_code)
    path.parent.mkdir(parents=True, exist_ok=True)
    previous = path.read_bytes() if path.exists() else None
    path.write_bytes(converted)
    item.image_url = f"/static/menu/{path.name}"
    try:
        await db.commit()
    except Exception:
        if previous is None:
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(previous)
        raise
    return item


async def delete_image(db: AsyncSession, item: MenuItem) -> MenuItem:
    path = image_path(item.menu_code)
    previous = path.read_bytes() if path.exists() else None
    path.unlink(missing_ok=True)
    item.image_url = None
    try:
        await db.commit()
    except Exception:
        if previous is not None:
            path.write_bytes(previous)
        raise
    return item
