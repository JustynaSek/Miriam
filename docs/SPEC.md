# Specyfikacja projektu: Miriam Companion (PWA)

Aplikacja mobilna (PWA) ułatwiająca codzienne czytanie tekstów formacyjnych z biuletynu Wspólnoty Miriam (`miriam.rzeszow.pl`), śledzenie nawyku czytania z przypomnieniami oraz szybki podgląd najbliższych spotkań i ogłoszeń.

> [!NOTE]
> **Strategia wdrożenia:** Najpierw jako lekka, prywatna aplikacja na Androida, zaprojektowana od pierwszego dnia tak, by po 2–3 tygodniach testów można ją było przekazać **diakonii medialnej** i udostępnić całej wspólnocie (Android + iOS) jednym linkiem / kodem QR — bez kont użytkowników i bez zmiany obecnego procesu publikacji PDF-ów.

---

## 1. Zweryfikowane źródła danych (`miriam.rzeszow.pl`)

Podczas analizy technicznej strony potwierdzono następujące fakty, które determinują architekturę parsera:

| Źródło | URL | Format i zachowanie | Jak pobieramy |
| :--- | :--- | :--- | :--- |
| **Lista biuletynów w roku** | `/wp-json/wp/v2/pages?slug=rok-YYYY` | WP REST API zwraca pełny HTML (`content.rendered`) z `<ul class="wp-block-list">` i linkami do PDF-ów + pole `modified`. | `httpx` + `BeautifulSoup` na `content.rendered`. |
| **Plik biuletynu** | `/wp-content/uploads/YYYY/MM/<nr>.pdf` | PDF A4 wygenerowany z dwukolumnowego szablonu Worda (`szablon tradycyjny.docx`). | Pobranie bajtów PDF + ekstrakcja przez LLM (Structured Output). |
| **Kalendarz spotkań** | `/kalendarz/` | Uwaga: WP REST API zwraca pusty `content.rendered` (custom template motywu!). Bezpośredni HTML ma czystą strukturę `div.Calendar__day` (`.Calendar__theClosest`, `.Calendar__dayDate`, `.Calendar__dayDescription`). | Bezpośredni `GET /kalendarz/` + `BeautifulSoup`. |
| **Ogłoszenia tygodniowe** | Ostatnia strona PDF-a biuletynu | Brak osobnej zakładki w menu; ogłoszenia są w sekcji `Ogłoszenia` wewnątrz PDF (albo stanowią cały 2-stronicowy numer). | Wyciągane razem z parsowaniem PDF-a. |

### Ważne edge-case'y wykryte na prawdziwych numerach (2026)
1. **Różne formaty tekstów formacyjnych w ciągu roku:**
   - Np. `765.pdf` (grudzień 2026): ciągła proza w 4–6 akapitach z nagłówkiem `Dzień: Tytuł – „cytat przewodni”` i wplecionym cytatem biblijnym.
   - Np. `728.pdf` (styczeń 2026): ustrukturyzowane podsekcje (`Modlitwa:`, `Fragment Biblii:`, `Nauczanie Kościoła:`, `Przykład z życia świętego:`, `Opis:`, `Pytania do refleksji: 1–3`, `Dobrowolna modlitwa...`).
   - **Wniosek:** Sztywne regexy rozsypią się przy zmianie serii formacyjnej — parser musi bazować na **LLM ze Structured Output** + elastycznym modelu danych (np. Markdown w treści + opcjonalne pola na cytat i pytania).
2. **Wydania bez formacji (`announcements_only`):** np. `759.pdf` (2 strony, brak sekcji `Kochani!` i brak dni tygodnia, same `Ogłoszenia` + `Regulamin`).
3. **Literówki w linkach na stronie:** np. opis linku nr 765 podaje `10.11.2026`, podczas gdy nagłówek wewnątrz PDF-a to `09 grudzień 2026`. **Źródłem prawdy o dacie musi być wnętrze PDF-a**, a daty dni `Czwartek`–`Wtorek` wyliczamy deterministycznie względem daty wydania (środa + 1..6 dni).
4. **Drobne artefakty PDF:** brak spacji po kropkach w numeracji (`2.Posługa`), łamane URL-e w ogłoszeniach, lewa kolumna ze strukturą wspólnoty na str. 1–2 (którą trzeba odfiltrować od głównej treści).

---

## 2. Architektura wysokopoziomowa

```mermaid
flowchart LR
    WP["miriam.rzeszow.pl (WP API + PDF + /kalendarz/)"]
    SYNC["Python Sync Worker (Cron 2x/dzień)"]
    LLM["Gemini Flash (PydanticAI Structured Output)"]
    DB[("PostgreSQL / SQLite")]
    API["FastAPI Backend"]
    PUSH["Web Push Worker (pywebpush, co 1h)"]
    PWA["Angular PWA (Service Worker + IndexedDB)"]

    WP --> SYNC
    SYNC --> LLM
    LLM --> SYNC
    SYNC --> DB
    DB --> API
    API <--> PWA
    DB --> PUSH
    PUSH --> PWA
```

### Podział odpowiedzialności i brak logowania (Zero-Auth MVP)
- **Dane wspólnoty (read-only):** Biuletyny, czytania, ogłoszenia i kalendarz są wspólne dla wszystkich — backend parsuje każdy PDF dokładnie raz i zapisuje w bazie.
- **Stan przeczytania (lokalny + anonimowy sync pod push):**
  - Aplikacja trzyma pełną historię odhaczonych dat lokalnie w przeglądarce (`IndexedDB` / `localStorage`) — użytkownik nie zakłada konta ani nie podaje e-maila.
  - Po włączeniu powiadomień przeglądarka rejestruje subskrypcję **Web Push** powiązaną wyłącznie z losowym `device_id` (UUID), preferowaną godziną przypomnienia (np. `08:00` i opcjonalnie wieczorny fallback `20:30`) oraz ostatnią odhaczoną datą (`read_dates`).
  - Jeśli do wieczornej godziny dzisiejsza data nie jest oznaczona jako przeczytana, worker wysyła delikatny push; jeśli już przeczytałaś rano — milczy.

---

## 3. Schemat danych (Pydantic / DB)

Elastyczny schemat gotowy zarówno na wariant prozy (`765.pdf`), jak i podsekcji (`728.pdf`) oraz wydań samych ogłoszeń (`759.pdf`):

- **`Bulletin`:**
  - `issue_number: int` (unikalny klucz, np. `765`)
  - `issue_date: date` (wyciągnięta z nagłówka PDF, np. `2026-12-09`)
  - `kind: Literal["formation", "announcements_only"]`
  - `pdf_url: str` (do przycisku „Zobacz oryginalny PDF”)
  - `intro_title: str | None` / `pastor_intro: str | None`
  - `readings: list[DailyReading]` (pusta przy `announcements_only`)
  - `announcements: list[Announcement]`
- **`DailyReading`:**
  - `day_of_week: Literal["czwartek", "piatek", "sobota", "niedziela", "poniedzialek", "wtorek"]`
  - `reading_date: date` (wyliczona z `issue_date` + offset dnia)
  - `title: str`
  - `motto_quote: str | None` (opcjonalny cytat przewodni z nagłówka)
  - `scripture_reference: str | None` (np. `Ps 18,3`)
  - `scripture_text: str | None` (wyróżniony blok cytatu biblijnego)
  - `body_markdown: str` (oczyszczony tekst rozważania, zachowujący ewentualne podnagłówki jak `Nauczanie Kościoła` czy `Modlitwa`)
  - `reflection_questions: list[str]` (wyodrębnione pytania do refleksji, jeśli występują)
- **`Announcement`:**
  - `order: int`
  - `title: str` (krótki nagłówek podsumowujący)
  - `body_markdown: str` (oczyszczona treść z naprawionymi łamanymi linkami)
  - `links: list[str]`
- **`CalendarEvent`:**
  - `event_date: date`
  - `title: str`
  - `details: str` (lokalizacja, godziny z `/kalendarz/`)
  - `is_closest: bool`

---

## 4. Widoki aplikacji (Angular PWA)

Minimalny, czytelny interfejs z dolną nawigacją (3 zakładki):

1. **Dzisiaj (ekran startowy):**
   - Od razu ładuje czytanie na dzisiejszą datę — zero klikania w lata i numery PDF.
   - W **środę** (dzień bez wpisu formacyjnego): wyświetla kartę najbliższego spotkania wspólnoty, słowo wstępne Pasterza z nowego numeru (jeśli już wyszedł) oraz skrót do ewentualnych zaległych dni z mijającego tygodnia.
   - W tygodniu `announcements_only`: przyjazna informacja o przerwie w tekstach formacyjnych + bezpośredni podgląd bieżących ogłoszeń.
   - Pasek czytelniczy: regulacja rozmiaru fontu (`A-` / `A+`), tryb jasny/ciemny, wyróżniona ramka na cytat z Pisma Świętego, lista pytań do refleksji (jeśli są) i duży przycisk na dole: **`Oznacz jako przeczytane`**.
   - Dyskretna nawigacja `< Poprzedni dzień | Następny dzień >` w ramach bieżącego tygodnia + link `Zobacz oryginalny PDF`.
2. **Spotkania i Ogłoszenia:**
   - Sekcja górna: **Najbliższe spotkanie** (wyróżniona karta) + nadchodzące terminy z `/kalendarz/`.
   - Sekcja dolna: **Bieżące ogłoszenia** z najnowszego biuletynu (z klikalnymi linkami).
3. **Postęp i Ustawienia:**
   - Kalendarz / widok tygodniowy z zielonymi znacznikami przeczytanych dni (oraz szybkim powrotem do nieprzeczytanych).
   - Konfiguracja przypomnień **Web Push**: włącznik, godzina porannego przypomnienia (np. `08:00`) oraz włącznik/godzina wieczornego przypomnienia „jeśli jeszcze nie przeczytane” (np. `20:30`).

---

## 5. Plan realizacji (krok po kroku)

### Etap 1 — PoC parsera danych (Python)
Cel: potwierdzić 100% niezawodność ekstrakcji zanim napiszemy linijkę frontendu.
1. Inicjalizacja nowego, osobnego repozytorium (np. `miriam-companion/` z `backend/` na `uv` + Python 3.12+ i docelowo `frontend/` na Angular).
2. Moduł `fetcher.py`: pobieranie listy PDF-ów z WP API (`/wp-json/wp/v2/pages?slug=rok-YYYY`) oraz parsowanie `/kalendarz/`.
3. Moduł `pdf_parser.py`: modele Pydantic + agent **PydanticAI** parsujący PDF do `Bulletin` + walidacja (m.in. spójność dat, detekcja `announcements_only`).
4. Testy (z mockami `TestModel` w `pytest`) + jednorazowy, świadomy test na żywo na 3 wybranych PDF-ach (`765.pdf`, `728.pdf`, `759.pdf`) za Twoją zgodą, żeby zweryfikować jakość JSON-a.

### Etap 2 — Backend API + Web Push (FastAPI)
1. Baza SQLite (łatwa migracja do PostgreSQL) z SQLAlchemy 2.0 async + Alembic.
2. Endpointy REST (`/api/today`, `/api/bulletins/current`, `/api/calendar`, `/api/push/subscribe`, `/api/push/read-status`).
3. Zadanie cykliczne synchronizacji (2x dziennie) i wysyłki Web Push (`pywebpush`, klucze VAPID).

### Etap 3 — Frontend (Angular PWA)
1. Aplikacja Angular (standalone, Signals, `@angular/pwa`, Tailwind lub lekki własny CSS z motywem jasnym/ciemnym).
2. Widoki: `Dzisiaj`, `Spotkania i Ogłoszenia`, `Postęp i Ustawienia`.
3. Obsługa offline cache (Service Worker) + rejestracja `SwPush` + zapis postępu w `localStorage`/`IndexedDB`.

### Etap 4 — Deploy & testy na telefonie
1. Deploy (np. jeden kontener FastAPI + zbudowany Angular PWA + SQLite na wolumenie na Fly.io) z HTTPS (wymagane dla PWA i Web Push) + darmowy cron w GitHub Actions.
2. 2–3 tygodnie używania na własnym Androidzie, dopracowanie detali i prezentacja gotowego demo **diakonii medialnej**.

### Przyszła Faza (po akceptacji diakonii medialnej i modlitewnej)
- **Pogotowie Modlitewne 2.0 (w aplikacji):**
  - Zgłaszanie intencji w aplikacji z wyborem odbiorcy (*Cała wspólnota* vs *Diakonia Modlitwy*).
  - 1-klikowa moderacja dyżurnego przed rozesłaniem (ochrona przed spamem i nocnymi powiadomieniami).
  - Darmowa wysyłka przez Web Push do chętnych (osobny przełącznik w ustawieniach + kod dostępu dla Diakonii Modlitwy), anonimowy licznik „🙏 Modlę się” oraz automatyczne wygaszanie intencji po 7 dniach.
