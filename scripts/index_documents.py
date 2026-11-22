"""Embed menu, branches and restaurant profile into the vector table.

Usage:
    uv run python -m scripts.index_documents
"""

import asyncio

from app.ai.indexer import index_documents
from app.database.engine import dispose_engine
from app.database.session import get_session_factory


async def main() -> None:
    try:
        async with get_session_factory()() as session, session.begin():
            result = await index_documents(session)
    finally:
        await dispose_engine()

    print("Indexing complete")
    print(f"  documents : {result.total}")
    print(f"  embedded  : {result.embedded}")
    print(f"  unchanged : {result.unchanged}")
    print(f"  removed   : {result.removed}")


if __name__ == "__main__":
    asyncio.run(main())
