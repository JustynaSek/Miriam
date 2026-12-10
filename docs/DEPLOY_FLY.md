# Wdrożenie na Fly.io + darmowy cron w GitHub Actions

Cała aplikacja (FastAPI + zbudowane Angular 20 PWA + SQLite na trwałym wolumenie `/data`) działa w **jednym kontenerze** na Fly.io z darmowym HTTPS. Nie potrzebujesz lokalnego Docker Desktop — Fly.io buduje obraz w chmurze (`--remote-only`).

---

## Krok 1: Konto i CLI `flyctl` (jednorazowo)

1. Załóż konto na [fly.io](https://fly.io).
2. Zainstaluj `flyctl` w PowerShell i zaloguj się:

```powershell
pwsh -Command "iwr https://fly.io/install.ps1 -useb | iex"
fly auth login
```

---

## Krok 2: Wygeneruj klucze Web Push (VAPID) i hasło crona

W katalogu `backend/` uruchom:

```powershell
cd c:\work\ai-projects\miriam-companion\backend
uv run miriam-poc generate-vapid
```

Wypisze dwie linijki (`VAPID_PUBLIC_KEY=...` oraz `VAPID_PRIVATE_KEY=...`) — zachowaj je na chwilę do kroku 4.
Przygotuj też jedno losowe hasło dla `SYNC_API_KEY` (możesz je wygenerować w PowerShell):

```powershell
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
```

---

## Krok 3: Utwórz aplikację i trwały dysk we Frankfurcie (`fra`)

Przejdź do głównego katalogu projektu:

```powershell
cd c:\work\ai-projects\miriam-companion
```

1. Utwórz aplikację (jeśli nazwa `miriam-companion` jest już zajęta na Fly.io, wybierz własną, np. `miriam-rzeszow-app`, i wpisz ją w pierwszej linijce `fly.toml`):

```powershell
fly apps create miriam-companion
```

2. Utwórz trwały wolumen 1 GB na bazę `miriam.db` w regionie Frankfurt (`fra`):

```powershell
fly volumes create miriam_data --region fra --size 1
```

---

## Krok 4: Ustaw sekrety i zrób pierwszy deploy

Podstaw swoje wartości w miejsce `...` i uruchom:

```powershell
fly secrets set `
  GEMINI_API_KEY="TU_KLUCZ_GEMINI" `
  SYNC_API_KEY="TU_LOSOWE_HASLO_CRONA" `
  VAPID_PUBLIC_KEY="TU_VAPID_PUBLIC_KEY" `
  VAPID_PRIVATE_KEY="TU_VAPID_PRIVATE_KEY"
```

Teraz zbuduj i wypchnij aplikację w chmurze Fly.io (bez lokalnego Dockera, 1 maszyna pod 1 wolumen SQLite):

```powershell
fly deploy --remote-only --ha=false
```

Po zakończeniu aplikacja będzie dostępna pod adresem `https://miriam-companion.fly.dev` (lub `https://<twoja-nazwa>.fly.dev`).
Sprawdź, czy działa: `https://<twoja-nazwa>.fly.dev/api/health` powinno zwrócić `{"status":"ok"}`.

---

## Krok 5: Włącz darmowy harmonogram w GitHub Actions

1. Na GitHubie wejdź w swoje repozytorium → **Settings → Secrets and variables → Actions → New repository secret**.
2. Dodaj dwa sekrety:
   - `MIRIAM_APP_URL` = `https://<twoja-nazwa>.fly.dev` *(bez ukośnika na końcu)*
   - `SYNC_API_KEY` = dokładnie to samo hasło, które wpisałaś w `fly secrets set`.
3. Wejdź w zakładkę **Actions → Miriam Scheduled Sync & Web Push → Run workflow** (wybierz `sync`) — po ~15 sekundach w bazie na produkcji pojawią się bieżący biuletyn, 47 spotkań, 10 aktualności i kontakty!

Od tego momentu GitHub Actions sam będzie:
- 2× dziennie (+ w środy wieczorem) sprawdzał nowy biuletyn, kalendarz i aktualności,
- co godzinę wysyłał zaplanowane powiadomienia Web Push (biuletyn + Anioł Pański).

> **Ważne o punktualności powiadomień (rekomendowany cron-job.org):**
> Darmowy `schedule` w GitHub Actions potrafi opóźniać lub pomijać godzinowe zadania w godzinach szczytu. Aby powiadomienia (np. Anioł Pański o 12:00 i Biuletyn o 14:00) przychodziły **punktualnie co do minuty**, dodaj darmowe zadanie na [cron-job.org](https://cron-job.org) (bez karty):
> 1. **Create cronjob** → Title: `Miriam Web Push`, URL: `https://<twoja-nazwa>.fly.dev/api/internal/dispatch-push`
> 2. **Execution schedule:** Every hour at minute `01` (np. `12:01`, `14:01`…)
> 3. Zakładka **Advanced** → Request method: **`POST`**, Headers: Key = `X-Sync-Key`, Value = Twój `SYNC_API_KEY` → **Save**.
> *(Analogicznie możesz dodać drugi job dla `POST .../api/internal/sync` np. o `06:00` i `21:30`).*

---

## Krok 6: Instalacja na Androidzie

1. Otwórz `https://<twoja-nazwa>.fly.dev` w **Chrome** na telefonie.
2. Kliknij menu `⋮` → **Zainstaluj aplikację** (pojawi się ikona na ekranie głównym).
3. Otwórz zainstalowaną aplikację → zakładka **Postęp** → wybierz swoje godziny (np. **Biuletyn `14:00`**, **Anioł Pański `12:00`**) → kliknij **Włącz przypomnienia** i zaakceptuj uprawnienie powiadomień.

---

## Przydatne komendy na przyszłość

- Kolejny deploy po zmianach w kodzie: `fly deploy --remote-only`
- Podgląd logów na żywo: `fly logs`
- Podmiana klucza Gemini (rotacja): `fly secrets set GEMINI_API_KEY="NOWY_KLUCZ"`
