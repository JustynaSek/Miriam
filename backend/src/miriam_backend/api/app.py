"""FastAPI application factory and ASGI entrypoint."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from miriam_backend.api.routes import router
from miriam_backend.config import Settings, get_settings
from miriam_backend.db.session import create_engine, create_session_factory

_NO_CACHE_FILES = frozenset(
    {
        "index.html",
        "ngsw.json",
        "ngsw-worker.js",
        "safety-worker.js",
        "worker-basic.min.js",
        "manifest.webmanifest",
    }
)


def _mount_spa_static(app: FastAPI, static_dir: str) -> None:
    """Serve built Angular PWA files with SPA fallback while keeping `/api/*` isolated."""
    root = Path(static_dir).resolve()
    index_file = root / "index.html"
    if not index_file.is_file():
        return

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")

        requested = (root / full_path).resolve() if full_path else index_file
        target = requested if root in requested.parents and requested.is_file() else index_file

        headers = (
            {"Cache-Control": "no-cache"}
            if target.name in _NO_CACHE_FILES
            else {"Cache-Control": "public, max-age=31536000, immutable"}
        )
        return FileResponse(target, headers=headers)


def _configure_app_logging() -> None:
    """Ensure `miriam_backend.*` INFO logs appear alongside Uvicorn logs in production."""
    app_logger = logging.getLogger("miriam_backend")
    app_logger.setLevel(logging.INFO)
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s - %(message)s"))
        app_logger.addHandler(handler)
        app_logger.propagate = False


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    _configure_app_logging()
    resolved_settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = create_engine(resolved_settings.database_url)
        app.state.settings = resolved_settings
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)
        try:
            yield
        finally:
            await engine.dispose()

    app = FastAPI(
        title="Miriam Companion API",
        version="0.3.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.parsed_cors_origins(),
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
    )

    app.include_router(router)

    if resolved_settings.static_dir:
        _mount_spa_static(app, resolved_settings.static_dir)

    return app


app = create_app()
