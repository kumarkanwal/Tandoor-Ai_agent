"""Attach local menu images named by menu code or dish-name slug."""

import argparse
import asyncio
import re
from pathlib import Path

from sqlalchemy import select

from app.database.engine import dispose_engine
from app.database.session import get_session_factory
from app.models import MenuItem
from app.services.menu_images import ImageError, save_image

DEFAULT_FOLDER = Path(__file__).resolve().parents[1] / "data" / "menu_images"


def slug(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.casefold()).strip("-")


async def run(folder: Path) -> None:
    if not folder.is_dir():
        raise ValueError(f"Image folder does not exist: {folder}")
    try:
        async with get_session_factory()() as db:
            items = list((await db.scalars(select(MenuItem))).all())
            names: dict[str, list[MenuItem]] = {}
            for item in items:
                for key in {slug(item.menu_code), slug(item.name)}:
                    names.setdefault(key, []).append(item)
            matched: set[int] = set()
            for path in sorted(folder.iterdir()):
                if not path.is_file():
                    continue
                candidates = names.get(slug(path.stem), [])
                if len(candidates) != 1 or candidates[0].id in matched:
                    print(f"Unmatched or ambiguous: {path.name}")
                    continue
                item = candidates[0]
                try:
                    if path.stat().st_size > 5 * 1024 * 1024:
                        raise ImageError("Image must be no larger than 5 MB.")
                    await save_image(db, item, path.read_bytes())
                except ImageError as exc:
                    print(f"Unmatched: {path.name} ({exc})")
                    continue
                matched.add(item.id)
                print(f"Matched: {path.name} -> {item.menu_code}")
            for item in items:
                if not item.image_url:
                    print(f"No photo: {item.menu_code} ({item.name})")
            print(f"Matched {len(matched)} item(s).")
    finally:
        await dispose_engine()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=DEFAULT_FOLDER)
    args = parser.parse_args()
    try:
        asyncio.run(run(args.folder))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
