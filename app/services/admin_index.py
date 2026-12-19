"""Rebuild only the changed menu document in a background task."""

import hashlib
import logging

from sqlalchemy import select

from app.ai.document_builder import _menu_documents
from app.ai.embeddings import embed_texts
from app.database.session import get_session_factory
from app.models import MenuItem, RestaurantDocument

logger = logging.getLogger(__name__)


async def queue_items(db, background, ids):
    codes = await db.scalars(
        select(MenuItem.menu_code).where(MenuItem.id.in_(set(ids)))
    )
    for code in codes:
        background.add_task(reindex, code)


async def reindex(code):
    try:
        async with get_session_factory()() as db, db.begin():
            drafts = await _menu_documents(db)
            draft = next(
                (d for d in drafts if d.source_identifier == "menu_item:" + code), None
            )
            doc = await db.scalar(
                select(RestaurantDocument).where(
                    RestaurantDocument.source_identifier == "menu_item:" + code
                )
            )
            if not draft:
                if doc:
                    await db.delete(doc)
                return
            digest = hashlib.sha256(draft.content.encode()).hexdigest()
            if doc and doc.content_hash == digest and doc.embedding is not None:
                return
            vector = (await embed_texts([draft.content]))[0]
            if not doc:
                doc = RestaurantDocument(source_identifier=draft.source_identifier)
                db.add(doc)
            for key, value in {
                "title": draft.title,
                "document_type": draft.document_type,
                "content": draft.content,
                "content_hash": digest,
                "branch_id": draft.branch_id,
                "metadata_json": draft.metadata,
                "embedding": vector,
                "embedding_status": "embedded",
            }.items():
                setattr(doc, key, value)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Menu reindex failed for %s: %s", code, type(exc).__name__)
