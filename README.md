# Biuletyn Miriam (Miriam Companion PWA)

Aplikacja mobilna **PWA** (Angular 20) + lekki backend **Python** (FastAPI + PydanticAI), która ułatwia członkom **Wspólnoty Miriam w Rzeszowie** (`miriam.rzeszow.pl`) codzienne czytanie biuletynu formacyjnego, odmawianie modlitwy Anioł Pański oraz szybki podgląd ogłoszeń, aktualności, spotkań i kontaktów — bez logowania i bez konieczności ręcznego szukania PDF-ów.

## Co już działa w aplikacji

1. **Dzisiaj (`/`):**
   - Od razu otwiera czytanie formacyjne na dzisiejszą datę (z regulacją rozmiaru fontu `A-`/`A+`, trybem jasnym/ciemnym, wyróżnionym cytatem biblijnym, pytaniami do refleksji i linkiem do oryginalnego PDF-a).
   - W **środy** (dzień spotkania wspólnoty) pokazuje kartę najbliższego spotkania oraz słowo wstępne Pasterza.
   - Obsługuje tygodnie ogłoszeniowe (`announcements_only`), płynną nawigację `← Poprzedni dzień | Następny dzień →` (w tym powrót na środę) i przycisk **`Oznacz jako przeczytane`**.
2. **Anioł Pański (`/aniol-panski`):**
   - Pełna treść modlitwy **Anioł Pański** w intencji wspólnoty + przełącznik na **Królowo Nieba, wesel się** (Okres Wielkanocny).
   - Działa 100% offline, ma przycisk **`✓ Odmówiony dziś`** oraz niezależne codzienne przypomnienie Web Push (kliknięcie powiadomienia otwiera od razu treść modlitwy).
3. **Ogłoszenia i spotkania (`/ogloszenia`):**
   - Przełącznik **`Ogłoszenia i aktualności | Kalendarz spotkań`**.
   - Łączy tygodniowe ogłoszenia wyciągnięte z PDF-a biuletynu, najnowsze posty z `miriam.rzeszow.pl/aktualnosci/` (WP REST API) oraz pełny kalendarz nadchodzących spotkań z `/kalendarz/`.
4. **Kontakt (`/kontakt`):**
   - **Pogotowie Modlitewne (wyłącznie SMS, bez dzwonienia):** pole do napisania intencji z licznikiem **`0 / 160` znaków (1 SMS)**, przycisk **`Wyślij intencję SMS-em`** (`sms:...`), kopiowanie numeru oraz rozwijany regulamin.
   - **Struktura Wspólnoty** (klikalne `tel:` i `mailto:`), **Animatorzy diakonii**, miejsce spotkań oraz link do zapisów na Modlitwę wstawienniczą.
5. **Postęp i przypomnienia (`/postep`):**
   - Pasek postępu bieżącego tygodnia z szybką listą dni (klikalny skok do zaległego wpisu).
   - Anonimowe powiadomienia **Web Push** bez zakładania konta — pełny wybór dowolnej godziny **`00:00`–`23:00`** (osobno: główne przypomnienie o biuletynie, opcjonalne drugie przypomnienie oraz codzienne przypomnienie o Aniele Pańskim). Powiadomienie nie przychodzi, jeśli dany wpis lub modlitwa zostały już odhaczone.

---

## Architektura i stack technologiczny

- **Backend (`backend/`):** Python 3.12+, `uv`, **FastAPI**, **SQLAlchemy 2.0 async** (`aiosqlite` / gotowe na PostgreSQL), **Alembic** (migracje `0001`–`0003`), **Pydantic v2**, **PydanticAI** (`google:gemini-3.8-flash` + multimodalne `BinaryContent` do parsowania dwukolumnowych PDF-ów), `httpx`, `BeautifulSoup4`, `pywebpush`.
- **Frontend (`frontend/`):** **Angular 20** (standalone, Signals, lazy loading), czysty **SCSS** ze zmiennymi CSS (tryb jasny/ciemny), **`@angular/pwa`** (`SwPush`, `SwUpdate`, offline cache `ngsw-config.json` dla `/api/*`).
- **Brak kont (Zero-Auth):** postęp czytania żyje w `localStorage`, a przypomnienia Web Push używają wyłącznie losowego `device_id` (UUID).
- **Synchronizacja i cron:** chronione nagłówkiem `X-Sync-Key` endpointy `POST /api/internal/sync` (idempotentny — parsuje PDF przez Gemini tylko raz na nowy numer) oraz `POST /api/internal/dispatch-push`.

### Główne endpointy API
- Publiczne: `GET /api/health`, `GET /api/today`, `GET /api/bulletins/current`, `GET /api/calendar`, `GET /api/news`, `GET /api/contact`
- Web Push: `GET /api/push/vapid-public-key`, `PUT/DELETE /api/push/subscriptions/{device_id}`, `POST /api/push/subscriptions/{device_id}/read-status`
- Wewnętrzne (cron, `X-Sync-Key`): `POST /api/internal/sync`, `POST /api/internal/dispatch-push`

---

## Struktura repozytorium
- `docs/SPEC.md` — specyfikacja źródeł danych, schematów, architektury i roadmapy (w tym Przyszła Faza: Pogotowie Modlitewne 2.0).
- `docs/DEPLOY_FLY.md` — instrukcja wdrożenia na Fly.io (1 kontener, bez lokalnego Dockera) + darmowy cron w GitHub Actions.
- `Dockerfile`, `docker-entrypoint.sh`, `fly.toml` — konfiguracja produkcyjnego kontenera (Angular PWA + FastAPI + SQLite na wolumenie `/data`).
- `.github/workflows/cron.yml` — automatyczna synchronizacja (2× dziennie) i wysyłka Web Push (co godzinę).
- `backend/` — API FastAPI, modele ORM, migracje Alembic, parser PDF/HTML i testy `pytest`.
- `frontend/` — aplikacja mobilna Angular 20 PWA i testy Jasmine/Karma.

---

## Uruchomienie lokalne

### 1. Backend (FastAPI + SQLite)

```bash
cd backend
uv sync
cp .env.example .env
```

Uzupełnij w `backend/.env` przynajmniej `GEMINI_API_KEY` i lokalne `SYNC_API_KEY` *(domyślna baza to `MIRIAM_DATABASE_URL=sqlite+aiosqlite:///./miriam.db`, izolowana od globalnego `DATABASE_URL`)*.

```bash
uv run alembic upgrade head
uv run uvicorn miriam_backend.api.app:app --reload
```

- Dokumentacja OpenAPI (Swagger): `http://127.0.0.1:8000/docs`
- Pierwsze zaciągnięcie danych z `miriam.rzeszow.pl`: w Swaggerze wywołaj `POST /api/internal/sync` z nagłówkiem `X-Sync-Key`.

Linter i testy backendu (zero płatnych wywołań AI, in-memory SQLite + `TestModel`):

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

Aplikacja dev działa pod `http://localhost:4200` i przekierowuje `/api/*` do lokalnego FastAPI (`proxy.conf.json`).

Build produkcyjny (z Service Workerem `ngsw.json`) i testy:

```bash
cd frontend
npm run build
npx ng test --watch=false --browsers=ChromeHeadless
```

### 3. Ręczny PoC CLI

```bash
cd backend
uv run miriam-poc calendar
uv run miriam-poc list --year 2026
uv run miriam-poc parse --url https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf
```
