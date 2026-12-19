from decimal import Decimal
from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    owner_email: str | None = None
    owner_password: SecretStr | None = None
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
    session_llm_model: str = "command-r7b-12-2024"
    gst_rate: Decimal = Field(ge=0, le=1)
    order_token_secret: SecretStr | None = None
    delivery_min_order_pkr: Decimal = Field(default=Decimal(500), ge=0)
    delivery_fee_pkr: Decimal = Field(default=Decimal(100), ge=0)
    free_delivery_threshold_pkr: Decimal = Field(default=Decimal(1000), ge=0)
    allowed_origins: str = ""
    message_rate_limit: int = Field(default=20, gt=0)
    session_idle_hours: int = Field(default=24, gt=0)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
