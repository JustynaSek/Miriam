"""FastAPI dependency providers (DI layer for DB sessions, settings, fetcher, and push)."""

import secrets
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from pydantic_ai.models import Model
from sqlalchemy.ext.asyncio import AsyncSession

from miriam_backend.config import Settings
from miriam_backend.fetcher import MiriamFetcher
from miriam_backend.services.push_service import PushSender, PyWebPushSender


def get_app_settings(request: Request) -> Settings:
    """Return the `Settings` instance attached to the FastAPI application."""
    return request.app.state.settings


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    """Yield a scoped async SQLAlchemy session per HTTP request."""
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        yield session


def get_fetcher(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> MiriamFetcher:
    """Provide a `MiriamFetcher` configured from application settings."""
    return MiriamFetcher(
        base_url=settings.miriam_base_url,
        timeout_seconds=settings.http_timeout_seconds,
    )


def get_parser_model(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> Model | str:
    """Provide the PydanticAI model identifier (override with `TestModel` in tests)."""
    return settings.model_fast


def get_push_sender(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> PushSender:
    """Provide a configured `PyWebPushSender` or fail with 503 if VAPID keys are missing."""
    if not settings.vapid_private_key or not settings.vapid_public_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Web Push VAPID keys are not configured on the server.",
        )
    return PyWebPushSender(
        vapid_private_key=settings.vapid_private_key,
        vapid_subject=settings.vapid_subject,
    )


def verify_sync_api_key(
    settings: Annotated[Settings, Depends(get_app_settings)],
    x_sync_key: Annotated[str | None, Header(alias="X-Sync-Key")] = None,
) -> None:
    """Verify the shared secret header for external cron endpoints (`/api/internal/*`)."""
    expected = settings.sync_api_key
    if not expected:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SYNC_API_KEY is not configured on the server.",
        )
    if not x_sync_key or not secrets.compare_digest(x_sync_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Sync-Key header.",
        )
