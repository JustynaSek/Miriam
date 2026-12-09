"""Async HTTP fetcher and HTML parsers for miriam.rzeszow.pl."""

import html as html_lib
import re
from datetime import UTC, date, datetime
from typing import Any
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from miriam_backend.models import BulletinLink, CalendarEvent, NewsPost

POLISH_MONTHS: dict[str, int] = {
    # Genitive (used in /kalendarz/, e.g. "9 grudnia 2026")
    "stycznia": 1,
    "lutego": 2,
    "marca": 3,
    "kwietnia": 4,
    "maja": 5,
    "czerwca": 6,
    "lipca": 7,
    "sierpnia": 8,
    "września": 9,
    "października": 10,
    "listopada": 11,
    "grudnia": 12,
    # Nominative (occasionally used in PDF headers, e.g. "09 grudzień 2026")
    "styczeń": 1,
    "luty": 2,
    "marzec": 3,
    "kwiecień": 4,
    "maj": 5,
    "czerwiec": 6,
    "lipiec": 7,
    "sierpień": 8,
    "wrzesień": 9,
    "październik": 10,
    "listopad": 11,
    "grudzień": 12,
}

_DATE_PATTERN = re.compile(r"^\s*(\d{1,2})\s+([a-ząćęłńóśźż]+)\s+(\d{4})\s*(?:r\.?)?\s*$")
_ISSUE_IN_TEXT_PATTERN = re.compile(r"nr\s*(\d+)", re.IGNORECASE)
_ISSUE_IN_FILENAME_PATTERN = re.compile(r"(\d+)\.pdf$", re.IGNORECASE)
_WHITESPACE_PATTERN = re.compile(r"\s+")
_SPACE_BEFORE_PUNCT_PATTERN = re.compile(r"\s+([.,;:!?])")
_EVENT_SPLIT_PATTERN = re.compile(r"\s+[-–—]\s+")
_WARSAW_TZ = ZoneInfo("Europe/Warsaw")


class MiriamFetchError(RuntimeError):
    """Raised when fetching or parsing data from miriam.rzeszow.pl fails."""


def _normalize_ws(text: str) -> str:
    return _WHITESPACE_PATTERN.sub(" ", text).strip()


def parse_polish_date(raw: str) -> date:
    """Parse a Polish date string like '9 grudnia 2026' or '09 grudzień 2026'."""
    normalized = _normalize_ws(raw).lower()
    match = _DATE_PATTERN.match(normalized)
    if not match:
        raise ValueError(f"Unable to parse Polish date: {raw!r}")

    day_str, month_name, year_str = match.groups()
    month = POLISH_MONTHS.get(month_name)
    if month is None:
        raise ValueError(f"Unknown Polish month name {month_name!r} in {raw!r}")

    return date(int(year_str), month, int(day_str))


def _extract_issue_number(link_text: str, pdf_url: str) -> int | None:
    text_match = _ISSUE_IN_TEXT_PATTERN.search(link_text)
    if text_match:
        return int(text_match.group(1))

    path = urlparse(pdf_url).path
    filename_match = _ISSUE_IN_FILENAME_PATTERN.search(path)
    if filename_match:
        return int(filename_match.group(1))

    return None


def _infer_label_hint(full_label: str) -> str | None:
    lowered = full_label.lower()
    if "formacj" in lowered:
        return "formation"
    if "ogłoszen" in lowered or "ogloszen" in lowered:
        return "announcements_only"
    return None


def parse_year_page_html(html: str, *, year: int, base_url: str) -> list[BulletinLink]:
    """Extract bulletin PDF links from WordPress `content.rendered` HTML of a year page."""
    soup = BeautifulSoup(html, "html.parser")
    by_issue: dict[int, BulletinLink] = {}

    for anchor in soup.find_all("a", href=True):
        href = str(anchor["href"]).strip()
        if not href.lower().endswith(".pdf"):
            continue

        pdf_url = urljoin(f"{base_url.rstrip('/')}/", href)
        anchor_text = _normalize_ws(anchor.get_text(" ", strip=True))
        issue_number = _extract_issue_number(anchor_text, pdf_url)
        if issue_number is None:
            continue

        parent_li = anchor.find_parent("li")
        full_title = (
            _normalize_ws(parent_li.get_text(" ", strip=True))
            if parent_li is not None
            else anchor_text
        )

        by_issue[issue_number] = BulletinLink(
            issue_number=issue_number,
            title=full_title or f"Biuletyn nr {issue_number}",
            pdf_url=pdf_url,
            year=year,
            label_hint=_infer_label_hint(full_title),
        )

    return sorted(by_issue.values(), key=lambda item: item.issue_number, reverse=True)


def parse_calendar_html(html: str) -> list[CalendarEvent]:
    """Parse upcoming community events from the `/kalendarz/` HTML page."""
    soup = BeautifulSoup(html, "html.parser")
    events: list[CalendarEvent] = []

    for card in soup.select("div.Calendar__day"):
        date_el = card.select_one(".Calendar__dayDate")
        desc_el = card.select_one(".Calendar__dayDescription")
        if date_el is None or desc_el is None:
            continue

        raw_date = _normalize_ws(date_el.get_text(" ", strip=True))
        description = _normalize_ws(desc_el.get_text(" ", strip=True))
        if not raw_date or not description:
            continue

        event_date = parse_polish_date(raw_date)
        parts = _EVENT_SPLIT_PATTERN.split(description, maxsplit=1)
        title = parts[0].strip()
        details = parts[1].strip() if len(parts) > 1 else ""

        events.append(
            CalendarEvent(
                event_date=event_date,
                raw_date=raw_date,
                title=title,
                details=details,
                is_closest=card.select_one(".Calendar__theClosest") is not None,
            )
        )

    return events


def _strip_html(raw_html: str) -> str:
    if not raw_html:
        return ""
    text = BeautifulSoup(raw_html, "html.parser").get_text(" ", strip=True)
    text = html_lib.unescape(text)
    text = _normalize_ws(text).replace("[…]", "…").replace("[...]", "…")
    return _SPACE_BEFORE_PUNCT_PATTERN.sub(r"\1", text)


def _parse_wp_datetime(item: dict[str, Any]) -> datetime:
    raw_gmt = item.get("date_gmt")
    if isinstance(raw_gmt, str) and raw_gmt.strip():
        dt = datetime.fromisoformat(raw_gmt.strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)

    raw_local = str(item.get("date", "")).strip()
    dt = datetime.fromisoformat(raw_local.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=_WARSAW_TZ)
    return dt.astimezone(UTC)


def parse_wp_posts_json(posts: list[dict[str, Any]]) -> list[NewsPost]:
    """Convert raw WordPress `/wp-json/wp/v2/posts` payload into clean `NewsPost` models."""
    result: list[NewsPost] = []
    for item in posts:
        wp_id = item.get("id")
        link = str(item.get("link", "")).strip()
        raw_title = item.get("title", {})
        title_html = raw_title.get("rendered", "") if isinstance(raw_title, dict) else ""
        raw_excerpt = item.get("excerpt", {})
        excerpt_html = raw_excerpt.get("rendered", "") if isinstance(raw_excerpt, dict) else ""

        title = _strip_html(str(title_html))
        excerpt = _strip_html(str(excerpt_html))
        if not isinstance(wp_id, int) or not title or not link:
            continue

        result.append(
            NewsPost(
                wp_id=wp_id,
                published_at=_parse_wp_datetime(item),
                title=title,
                excerpt=excerpt,
                url=link,
            )
        )

    return sorted(result, key=lambda post: post.published_at, reverse=True)


class MiriamFetcher:
    """Async client for fetching bulletin metadata, PDFs, and calendar events."""

    def __init__(
        self,
        *,
        base_url: str = "https://miriam.rzeszow.pl",
        client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 20.0,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._external_client = client
        self._timeout_seconds = timeout_seconds

    async def _get(self, url: str, *, params: dict[str, str] | None = None) -> httpx.Response:
        if self._external_client is not None:
            response = await self._external_client.get(url, params=params)
        else:
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds,
                follow_redirects=True,
                headers={"User-Agent": "MiriamCompanionBot/0.1 (+https://miriam.rzeszow.pl)"},
            ) as client:
                response = await client.get(url, params=params)

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise MiriamFetchError(
                f"HTTP {exc.response.status_code} while fetching {url}"
            ) from exc

        return response

    async def fetch_bulletin_links(self, year: int) -> list[BulletinLink]:
        """Fetch and parse all bulletin links for a given year via WP REST API."""
        url = f"{self._base_url}/wp-json/wp/v2/pages"
        response = await self._get(url, params={"slug": f"rok-{year}"})
        pages = response.json()

        if not isinstance(pages, list) or not pages:
            raise MiriamFetchError(f"WordPress page 'rok-{year}' not found.")

        rendered_html = pages[0].get("content", {}).get("rendered", "")
        if not rendered_html:
            raise MiriamFetchError(f"WordPress page 'rok-{year}' returned empty content.")

        return parse_year_page_html(rendered_html, year=year, base_url=self._base_url)

    async def fetch_calendar_events(self) -> list[CalendarEvent]:
        """Fetch and parse upcoming events directly from `/kalendarz/` HTML."""
        url = f"{self._base_url}/kalendarz/"
        response = await self._get(url)
        return parse_calendar_html(response.text)

    async def fetch_news_posts(self, *, per_page: int = 10) -> list[NewsPost]:
        """Fetch recent community news posts from WordPress REST API (`/aktualnosci/`)."""
        url = f"{self._base_url}/wp-json/wp/v2/posts"
        response = await self._get(
            url,
            params={
                "per_page": str(per_page),
                "_fields": "id,date,date_gmt,link,title,excerpt",
            },
        )
        payload = response.json()
        if not isinstance(payload, list):
            raise MiriamFetchError("Unexpected non-list response from WordPress posts API.")
        return parse_wp_posts_json(payload)

    async def download_pdf(self, pdf_url: str) -> bytes:
        """Download raw PDF bytes into memory and verify PDF header signature."""
        response = await self._get(pdf_url)
        pdf_bytes = response.content
        if not pdf_bytes.startswith(b"%PDF-"):
            raise MiriamFetchError(
                f"Expected PDF binary from {pdf_url}, got non-PDF payload ({len(pdf_bytes)} bytes)."
            )
        return pdf_bytes
