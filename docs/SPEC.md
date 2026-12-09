# Specyfikacja projektu: Miriam Companion (PWA)

Aplikacja mobilna (PWA) ułatwiająca codzienne czytanie tekstów formacyjnych z biuletynu Wspólnoty Miriam (`miriam.rzeszow.pl`), codzienną modlitwę **Anioł Pański**, śledzenie nawyków z przypomnieniami Web Push oraz szybki dostęp do ogłoszeń, aktualności, spotkań i kontaktów (w tym SMS-owego Pogotowia Modlitewnego).

> [!NOTE]
> **Strategia wdrożenia:** Najpierw jako lekka, prywatna aplikacja na Androida, zaprojektowana od pierwszego dnia tak, by po 2–3 tygodniach testów można ją było przekazać **diakonii medialnej** i udostępnić całej wspólnocie (Android + iOS) jednym linkiem / kodem QR — bez kont użytkowników i bez zmiany obecnego procesu publikacji PDF-ów.

---

## 1. Zweryfikowane źródła danych (`miriam.rzeszow.pl`)

| Źródło | URL | Format i zachowanie | Jak pobieramy |
| :--- | :--- | :--- | :--- |
| **Lista biuletynów w roku** | `/wp-json/wp/v2/pages?slug=rok-YYYY` | WP REST API zwraca pełny HTML (`content.rendered`) z `<ul class="wp-block-list">` i linkami do PDF-ów + pole `modified`. | `httpx` + `BeautifulSoup` na `content.rendered`. |
| **Plik biuletynu** | `/wp-content/uploads/YYYY/MM/<nr>.pdf` | PDF A4 wygenerowany z dwukolumnowego szablonu Worda (`szablon tradycyjny.docx`). Zawiera 6 dni formacyjnych (`Czwartek`–`Wtorek`), sekcję `Ogłoszenia`, lewy sidebar kontaktowy oraz regulamin Pogotowia Modlitewnego. | Pobranie bajtów PDF + ekstrakcja przez **PydanticAI** (`google:gemini-3.8-flash` + `BinaryContent`). |
| **Kalendarz spotkań** | `/kalendarz/` | WP REST API zwraca pusty `content.rendered` (custom template motywu). Bezpośredni HTML ma strukturę `div.Calendar__day` (`.Calendar__theClosest`, `.Calendar__dayDate`, `.Calendar__dayDescription`). | Bezpośredni `GET /kalendarz/` + `BeautifulSoup`. |
| **Aktualności ze strony** | `/wp-json/wp/v2/posts?_fields=...` | Standardowy WP REST API dla `/aktualnosci/` (tytuł, data, zajawka, link). | `httpx` (0 kosztów AI) + czyszczenie HTML/encji. |

### Ważne edge-case'y zweryfikowane na prawdziwych numerach (2026)
1. **Różne formaty tekstów formacyjnych w ciągu roku:**
   - Np. `765.pdf` (grudzień 2026): ciągła proza w 4–6 akapitach z nagłówkiem `Dzień: Tytuł – „cytat przewodni”` i wplecionym cytatem biblijnym.
   - Np. `728.pdf` (styczeń 2026): ustrukturyzowane podsekcje (`Modlitwa:`, `Fragment Biblii:`, `Nauczanie Kościoła:`, `Przykład z życia świętego:`, `Opis:`, `Pytania do refleksji: 1–3`, `Dobrowolna modlitwa...`).
2. **Wydania bez formacji (`announcements_only`):** np. `759.pdf` (2 strony, brak sekcji `Kochani!` i brak dni tygodnia, same `Ogłoszenia` + `Regulamin`).
3. **Literówki w linkach na stronie:** np. opis linku nr 765 podaje `10.11.2026`, podczas gdy nagłówek wewnątrz PDF-a to `09 grudzień 2026`. **Źródłem prawdy o dacie jest wnętrze PDF-a**, a daty dni `Czwartek`–`Wtorek` są wyliczane deterministycznie w Pythonie.
4. **Pogotowie Modlitewne (tylko SMS):** regulamin na str. 6 wskazuje wysyłanie **wyłącznie SMS-ów** (maks. 160 znaków / 1 SMS, godz. 08:00–20:00, w zagrożeniu życia całodobowo) na numer `884-315-151` — bez dzwonienia.

---

## 2. Architektura wysokopoziomowa

```mermaid
flowchart LR
    WP["miriam.rzeszow.pl (WP API + PDF + /kalendarz/)"]
    CRON["GitHub Actions Cron (sync 2x/dzień, push co 1h)"]
    LLM["Gemini Flash (PydanticAI Structured Output)"]
    DB[("SQLite / PostgreSQL")]
    API["FastAPI Backend + Static PWA"]
    PWA["Angular 20 PWA (Service Worker + localStorage)"]

    CRON --> API
    WP --> API
    API <--> LLM
    API <--> DB
    API <--> PWA
```

### Podział odpowiedzialności i brak logowania (Zero-Auth MVP)
- **Dane wspólnoty (read-only):** Biuletyny, czytania, ogłoszenia, aktualności, kalendarz i kontakty są wspólne dla wszystkich — backend parsuje każdy PDF dokładnie raz (idempotentnie) i zapisuje w bazie.
- **Stan przeczytania i Anioła Pańskiego (lokalny + anonimowy sync pod push):**
  - Historia odhaczonych dat żyje lokalnie w przeglądarce (`localStorage`) — zero rejestracji, haseł i danych osobowych.
  - Subskrypcja Web Push jest powiązana wyłącznie z losowym `device_id` (UUID), dowolnie wybranymi godzinami (`00:00`–`23:00`) dla biuletynu (2 sloty) i Anioła Pańskiego (1 slot) oraz ostatnią odhaczoną datą (`last_read_date`, `last_angelus_date`).
  - Przypomnienia są pomijane, jeśli dany dzień jest już odhaczony; przypomnienie o Aniele Pańskim działa codziennie (również w środy) i otwiera bezpośrednio `/aniol-panski`.

---

## 3. Schemat danych (Pydantic v2 / SQLAlchemy 2.0)

- **`bulletins` (`Bulletin`):** `issue_number` (PK), `issue_date`, `kind` (`formation` | `announcements_only`), `pdf_url`, `intro_title`, `pastor_intro`, `validation_warnings`.
- **`daily_readings` (`DailyReading`):** `bulletin_issue_number` (FK), `day_of_week`, `reading_date` (unique), `title`, `motto_quote`, `scripture_reference`, `scripture_text`, `body_markdown`, `reflection_questions`.
- **`announcements` (`Announcement`):** `bulletin_issue_number` (FK), `order`, `title`, `body_markdown`, `links`.
- **`calendar_events` (`CalendarEvent`):** `event_date`, `raw_date`, `title`, `details`, `is_closest`, `synced_at`.
- **`news_posts` (`NewsPost`):** `wp_id` (PK), `published_at`, `title`, `excerpt`, `url`, `synced_at`.
- **`community_info` (`CommunityInfo`, singleton `id=1`):** `source_issue_number`, `payload` (miejsce spotkań, numer SMS i regulamin Pogotowia Modlitewnego, e-mail wspólnoty, `leaders`, `ministries`).
- **`push_subscriptions`:** `device_id` (PK), `endpoint`, `p256dh`, `auth`, `morning_hour`, `evening_hour`, `angelus_hour`, `timezone`, `last_read_date`, `last_notified_date`, `last_notified_slot`, `last_angelus_date`, `last_angelus_notified_date`, `is_active`.

---

## 4. Widoki aplikacji (Angular 20 PWA — 5 zakładek)

1. **Dzisiaj (`/`):** czytanie na dziś (lub widok środy ze spotkaniem i słowem Pasterza / wydania ogłoszeniowego), regulacja fontu `A-`/`A+`, tryb jasny/ciemny, cytat biblijny, pytania do refleksji, przycisk `Oznacz jako przeczytane`, nawigacja między dniami (w tym cofanie z czwartku na środę), wyróżniony baner `Wróć do dziś` oraz link do PDF.
2. **Anioł Pański (`/aniol-panski`):** pełna treść *Anioł Pański* + przełącznik na *Królowo Nieba, wesel się* (Okres Wielkanocny), przycisk `Oznacz jako odmówiony dziś`, działanie 100% offline.
3. **Ogłoszenia (`/ogloszenia`):** przełącznik `Ogłoszenia i aktualności | Kalendarz spotkań` — skrót najbliższego spotkania, ogłoszenia z biuletynu, najnowsze wpisy z `/aktualnosci/` oraz pełna lista nadchodzących spotkań z `/kalendarz/`.
4. **Kontakt (`/kontakt`):** karta **Pogotowie Modlitewne (tylko SMS)** z polem intencji, licznikiem `0 / 160` znaków, przyciskiem `Wyślij intencję SMS-em` (`sms:...`) i rozwijanym regulaminem; Struktura Wspólnoty (`tel:` / `mailto:`), Animatorzy diakonii i link do zapisów na Modlitwę wstawienniczą.
5. **Postęp (`/postep`):** pasek postępu bieżącego tygodnia z listą dni oraz pełna konfiguracja przypomnień Web Push (`00:00`–`23:00` dla biuletynu i Anioła Pańskiego).

---

## 5. Status realizacji etapów

- [x] **Etap 1 — PoC parsera danych (Python):** WP REST API, `/kalendarz/`, multimodalny parser PDF (PydanticAI + `google:gemini-3.8-flash`), zweryfikowany na żywo na Biuletynie nr 765 (0 ostrzeżeń).
- [x] **Etap 2 — Backend API + DB + Web Push (FastAPI):** SQLAlchemy 2.0 async + Alembic (`0001`–`0003`), idempotentny sync, `pywebpush` przez `asyncio.to_thread`, chronione endpointy crona (`X-Sync-Key`).
- [x] **Etap 3 — Frontend (Angular 20 PWA):** 5 zakładek, tryb offline (`ngsw-config.json`), Anioł Pański, Aktualności ze strony, Kontakt z SMS-owym Pogotowiem Modlitewnym, przypomnienia 24h.
- [ ] **Etap 4 — Deploy & testy na telefonie:**
  1. Jeden kontener (FastAPI + zbudowany Angular PWA + SQLite na trwałym wolumenie) na **Fly.io** (`waw`, HTTPS, auto-stop) + darmowy cron w **GitHub Actions** (`.github/workflows/cron.yml`).
  2. 2–3 tygodnie testów na Androidzie, dopracowanie detali i prezentacja gotowego demo **diakonii medialnej**.

### Przyszła Faza (po akceptacji diakonii medialnej i modlitewnej)
- **Pogotowie Modlitewne 2.0 (w aplikacji):**
  - Zgłaszanie intencji w aplikacji z wyborem odbiorcy (*Cała wspólnota* vs *Diakonia Modlitwy*).
  - 1-klikowa moderacja dyżurnego przed rozesłaniem (ochrona przed spamem i nocnymi powiadomieniami).
  - Darmowa wysyłka przez Web Push do chętnych (osobny przełącznik w ustawieniach + kod dostępu dla Diakonii Modlitwy), anonimowy licznik „🙏 Modlę się” oraz automatyczne wygaszanie intencji po 7 dniach.
