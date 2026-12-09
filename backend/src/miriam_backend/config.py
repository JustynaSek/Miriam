"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Miriam Companion backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    gemini_api_key: str | None = None
    model_fast: str = "google:gemini-3.8-flash"
    miriam_base_url: str = "https://miriam.rzeszow.pl"
    http_timeout_seconds: float = 20.0

    database_url: str = Field(
        default="sqlite+aiosqlite:///./miriam.db",
        validation_alias="MIRIAM_DATABASE_URL",
    )
    cors_origins: str = "http://localhost:4200"
    sync_api_key: str | None = None

    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str = "mailto:admin@example.com"

    def parsed_cors_origins(self) -> list[str]:
        """Return cleaned list of CORS origins from comma-separated env var."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
