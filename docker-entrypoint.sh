#!/bin/sh
set -eu

mkdir -p /data
cd /app/backend

uv run --no-sync alembic upgrade head
exec uv run --no-sync uvicorn miriam_backend.api.app:app --host 0.0.0.0 --port "${PORT:-8080}"
