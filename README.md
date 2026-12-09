# Miriam Companion

Aplikacja PWA + backend Python ułatwiająca codzienne czytanie biuletynu Wspólnoty Miriam (`miriam.rzeszow.pl`), śledzenie nawyku czytania z powiadomieniami Web Push oraz podgląd ogłoszeń i najbliższych spotkań.

## Struktura projektu
- `docs/SPEC.md` — specyfikacja architektury, źródeł danych i etapów MVP.
- `backend/` — API FastAPI, warstwa bazy SQLAlchemy 2.0 async + Alembic, pipeline ekstrakcji PDF (PydanticAI) oraz wysyłka Web Push.
- `frontend/` — planowana aplikacja Angular PWA (Etap 3).

## Szybki start (Backend)

```bash
cd backend
uv sync
uv run ruff check .
uv run pytest
```

### Uruchomienie lokalnego API (Etap 2)

```bash
cd backend
cp .env.example .env
uv run alembic upgrade head
uv run uvicorn miriam_backend.api.app:app --reload
```

Dokumentacja OpenAPI będzie dostępna pod `http://127.0.0.1:8000/docs`.

### Ręczny PoC CLI (Etap 1)

```bash
uv run miriam-poc calendar
uv run miriam-poc list --year 2026
uv run miriam-poc parse --url https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf
```
