from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: SecretStr | None = None
    staff_api_key: SecretStr | None = None
    admin_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    openrouter_model: str = "liquid/lfm-3-1.7b:free"
    groq_api_key: SecretStr | None = None
    groq_model: str = "llama-3.3-70b-versatile"

    # Cohere: one key for embeddings + chat LLM
    embedding_api_key: SecretStr | None = None
    embedding_model: str = "embed-v4.0"
    embedding_dimensions: int = 1024
    llm_model: str = "command-a-03-2025"
    gst_rate: Decimal
    order_token_secret: SecretStr | None = None
    delivery_min_order_pkr: Decimal = Decimal(500)
    delivery_fee_pkr: Decimal = Decimal(100)
    free_delivery_threshold_pkr: Decimal = Decimal(1000)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
