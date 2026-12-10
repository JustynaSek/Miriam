"""Application settings loaded from environment variables."""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration for the Miriam Companion backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str | None = None
    model_fast: str = "google:gemini-3.8-flash"
    miriam_base_url: str = "https://miriam.rzeszow.pl"
    http_timeout_seconds: float = 20.0

    miriam_database_url: str = "sqlite+aiosqlite:///./miriam.db"
    static_dir: str | None = None
    cors_origins: str = "http://localhost:4200"
    sync_api_key: str | None = None

    vapid_public_key: str | None = None
    vapid_private_key: str | None = None
    vapid_subject: str = "mailto:admin@example.com"

    @field_validator(
        "gemini_api_key",
        "sync_api_key",
        "vapid_public_key",
        "vapid_private_key",
        mode="before",
    )
    @classmethod
    def _strip_optional_secrets(cls, value: str | None) -> str | None:
        if isinstance(value, str):
            cleaned = value.strip()
            return cleaned or None
        return value

    @field_validator("vapid_subject", mode="before")
    @classmethod
    def _strip_vapid_subject(cls, value: str) -> str:
        return value.strip() if isinstance(value, str) else value

    @property
    def database_url(self) -> str:
        """Return DB URL from `MIRIAM_DATABASE_URL`, ignoring unrelated global `DATABASE_URL`."""
        return self.miriam_database_url

    def parsed_cors_origins(self) -> list[str]:
        """Return cleaned list of CORS origins from comma-separated env var."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    """Return cached settings instance."""
    return Settings()
