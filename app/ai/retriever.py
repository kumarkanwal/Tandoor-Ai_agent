"""Vector search over restaurant_document using pgvector cosine distance."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.embeddings import embed_query
from app.models import RestaurantDocument


async def search_documents(
    session: AsyncSession,
    query: str,
    limit: int = 5,
    document_type: str | None = None,
) -> list[dict]:
    vector = await embed_query(query)
    distance = RestaurantDocument.embedding.cosine_distance(vector)

    statement = (
        select(RestaurantDocument, distance.label("distance"))
        .where(RestaurantDocument.embedding.is_not(None))
        .order_by(distance)
        .limit(limit)
    )
    if document_type:
        statement = statement.where(RestaurantDocument.document_type == document_type)

    rows = await session.execute(statement)
    return [
        {
            "title": doc.title,
            "type": doc.document_type,
            "content": doc.content,
            "similarity": round(1 - float(dist), 3),
        }
        for doc, dist in rows
    ]
