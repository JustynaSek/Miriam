"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Miriam Companion backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str | None = None
    model_fast: str = "google-gla:gemini-2.5-flash"
    miriam_base_url: str = "https://miriam.rzeszow.pl"
    http_timeout_seconds: float = 20.0


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
