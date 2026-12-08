# Miriam Companion

Aplikacja PWA + backend Python ułatwiająca codzienne czytanie biuletynu Wspólnoty Miriam (`miriam.rzeszow.pl`), śledzenie nawyku czytania oraz podgląd ogłoszeń i najbliższych spotkań.

## Struktura projektu
- `docs/SPEC.md` — specyfikacja architektury, źródeł danych i etapów MVP.
- `backend/` — backend i pipeline ekstrakcji danych (Python 3.12+, `uv`, PydanticAI, FastAPI w Etapie 2).
- `frontend/` — planowana aplikacja Angular PWA (Etap 3).

## Szybki start (Etap 1 — Backend Parser PoC)

```bash
cd backend
uv sync
uv run ruff check .
uv run pytest
```

Skopiuj `.env.example` do `.env` i uzupełnij `GEMINI_API_KEY`, jeśli chcesz ręcznie przetestować parsowanie prawdziwych PDF-ów przez CLI:

```bash
uv run miriam-poc calendar
uv run miriam-poc list --year 2026
uv run miriam-poc parse --url https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf
```
