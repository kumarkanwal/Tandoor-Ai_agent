"""Turn text into vectors with Cohere."""

from typing import Literal

from app.ai.cohere_client import get_cohere_client
from app.core.config import get_settings
from app.core.timing import measure

InputType = Literal["search_document", "search_query"]
BATCH_SIZE = 90  # Cohere accepts up to 96 texts per call


async def embed_texts(
    texts: list[str], input_type: InputType = "search_document"
) -> list[list[float]]:
    """Embed many texts. Use 'search_document' to store, 'search_query' to search."""
    settings = get_settings()
    client = get_cohere_client()
    vectors: list[list[float]] = []
    for start in range(0, len(texts), BATCH_SIZE):
        with measure("embedding"):
            response = await client.embed(
                model=settings.embedding_model,
                texts=texts[start : start + BATCH_SIZE],
                input_type=input_type,
                embedding_types=["float"],
                output_dimension=settings.embedding_dimensions,
            )
        vectors.extend(response.embeddings.float_ or [])
    return vectors


async def embed_query(text: str) -> list[float]:
    return (await embed_texts([text], "search_query"))[0]
