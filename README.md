# Miriam Companion

Aplikacja PWA + backend Python ułatwiająca codzienne czytanie biuletynu Wspólnoty Miriam (`miriam.rzeszow.pl`), śledzenie nawyku czytania z powiadomieniami Web Push oraz podgląd ogłoszeń i najbliższych spotkań.

## Struktura projektu
- `docs/SPEC.md` — specyfikacja architektury, źródeł danych i etapów MVP.
- `backend/` — API FastAPI, warstwa bazy SQLAlchemy 2.0 async + Alembic, pipeline ekstrakcji PDF (PydanticAI) oraz wysyłka Web Push.
- `frontend/` — aplikacja mobilna Angular 20 PWA (Signals, `@angular/pwa`, tryb offline, Web Push, motyw jasny/ciemny).

## Uruchomienie lokalne

### 1. Backend (FastAPI + SQLite)

```bash
cd backend
uv sync
cp .env.example .env
uv run alembic upgrade head
uv run uvicorn miriam_backend.api.app:app --reload
```

Dokumentacja OpenAPI: `http://127.0.0.1:8000/docs`.

Testy i linter backendu:

```bash
cd backend
uv run ruff check .
uv run pytest
```

### 2. Frontend (Angular PWA)

```bash
cd frontend
npm install
npm start
```

Aplikacja dev działa na `http://localhost:4200` i automatycznie przekierowuje `/api/*` do lokalnego FastAPI (`proxy.conf.json`).

Build produkcyjny (z Service Workerem `ngsw.json`) i testy:

```bash
cd frontend
npm run build
npx ng test --watch=false --browsers=ChromeHeadless
```

### Ręczny PoC CLI (Etap 1)

```bash
cd backend
uv run miriam-poc calendar
uv run miriam-poc list --year 2026
uv run miriam-poc parse --url https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf
```
