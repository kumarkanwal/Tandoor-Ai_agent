"""One shared Cohere client for embeddings and chat."""

from functools import lru_cache

import cohere

from app.core.config import get_settings


class AIConfigurationError(RuntimeError):
    pass


@lru_cache(maxsize=1)
def get_cohere_client() -> cohere.AsyncClientV2:
    key = get_settings().embedding_api_key
    if key is None:
        raise AIConfigurationError("EMBEDDING_API_KEY is not configured.")
    return cohere.AsyncClientV2(api_key=key.get_secret_value())
