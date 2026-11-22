"""Save documents + their embeddings into restaurant_document.

Only new or changed documents are re-embedded (checked by content hash),
so running it again is cheap.
"""

import hashlib
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.document_builder import DocumentDraft, build_documents
from app.ai.embeddings import embed_texts
from app.models import RestaurantDocument


@dataclass(frozen=True)
class IndexResult:
    total: int
    embedded: int
    unchanged: int
    removed: int


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


async def index_documents(session: AsyncSession) -> IndexResult:
    drafts = await build_documents(session)
    existing = {
        doc.source_identifier: doc
        for doc in await session.scalars(select(RestaurantDocument))
    }

    to_embed: list[tuple[DocumentDraft, RestaurantDocument | None]] = []
    for draft in drafts:
        doc = existing.get(draft.source_identifier)
        if doc and doc.content_hash == _hash(draft.content) and doc.embedding is not None:
            continue
        to_embed.append((draft, doc))

    vectors = await embed_texts([d.content for d, _ in to_embed]) if to_embed else []

    for (draft, doc), vector in zip(to_embed, vectors, strict=True):
        doc = doc or RestaurantDocument(
            source_identifier=draft.source_identifier,
            title=draft.title,
            document_type=draft.document_type,
            content=draft.content,
            content_hash="",
        )
        doc.title = draft.title
        doc.document_type = draft.document_type
        doc.content = draft.content
        doc.content_hash = _hash(draft.content)
        doc.branch_id = draft.branch_id
        doc.metadata_json = draft.metadata
        doc.embedding = vector
        doc.embedding_status = "embedded"
        session.add(doc)

    stale = set(existing) - {d.source_identifier for d in drafts}
    if stale:
        await session.execute(
            delete(RestaurantDocument).where(
                RestaurantDocument.source_identifier.in_(stale)
            )
        )

    return IndexResult(
        total=len(drafts),
        embedded=len(to_embed),
        unchanged=len(drafts) - len(to_embed),
        removed=len(stale),
    )
