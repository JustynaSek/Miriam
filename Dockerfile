# Stage 1: Build production Angular 20 PWA (including Service Worker ngsw.json)
FROM node:22-slim AS frontend-builder

WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
RUN npm run build

# Stage 2: Python 3.13 runtime serving both FastAPI (/api/*) and built Angular PWA
FROM python:3.13-slim AS runtime

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app/backend

COPY backend/pyproject.toml backend/uv.lock ./
COPY backend/src ./src
COPY backend/alembic.ini ./alembic.ini
COPY backend/alembic ./alembic

RUN uv sync --frozen --no-dev

COPY --from=frontend-builder /frontend/dist/miriam-pwa/browser /app/static
COPY docker-entrypoint.sh /app/docker-entrypoint.sh
RUN sed -i 's/\r$//' /app/docker-entrypoint.sh && chmod +x /app/docker-entrypoint.sh

ENV STATIC_DIR=/app/static \
    MIRIAM_DATABASE_URL=sqlite+aiosqlite:////data/miriam.db \
    PYDANTIC_AI_NO_BANNER=1 \
    PYTHONUNBUFFERED=1

EXPOSE 8080

ENTRYPOINT ["/app/docker-entrypoint.sh"]
