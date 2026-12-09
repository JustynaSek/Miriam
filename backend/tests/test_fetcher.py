"""Unit tests for WordPress API fetcher, Polish date parser, and calendar HTML parser."""

from datetime import date

import httpx
import pytest

from miriam_backend.fetcher import (
    MiriamFetcher,
    MiriamFetchError,
    parse_calendar_html,
    parse_polish_date,
    parse_wp_posts_json,
    parse_year_page_html,
)

SAMPLE_YEAR_HTML = """
<ul class="wp-block-list">
  <li>
    <a href="https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf">Biuletyn nr 765</a>
    &#8211; &#8222;Teksty do formacji od 10.11.2026&#8221;
  </li>
  <li>
    <a href="/wp-content/uploads/2026/10/759.pdf">Biuletyn nr 759</a>
    &#8211; &#8222;Ogłoszenia &#8211; 28.10.2026&#8221;
  </li>
  <li>
    <a href="https://miriam.rzeszow.pl/wp-content/uploads/2026/01/728.pdf">Biuletyn nr 728</a>
    &#8211; &#8222;Teksty do formacji od 08.01.2026&#8221;
  </li>
  <li>
    <a href="https://miriam.rzeszow.pl/kontakt/">Nie PDF</a>
  </li>
</ul>
"""

SAMPLE_CALENDAR_HTML = """
<div class="single__content">
  <div class="Calendar">
    <div class="Calendar__month">
      <div class="Calendar__day">
        <div class="Calendar__theClosest">Najbliższe spotkanie:</div>
        <div class="Calendar__dayDate">9 grudnia 2026</div>
        <div class="Calendar__dayDescription">
          Wieczór Charyzmatyczny - aula w budynku C DD Tabor - godz. 18.00 konferencja
        </div>
      </div>
      <div class="Calendar__day">
        <div class="Calendar__dayDate">12 grudnia 2026</div>
        <div class="Calendar__dayDescription">Post Wspólnotowy</div>
      </div>
      <div class="Calendar__day">
        <div class="Calendar__dayDate">16 grudnia 2026</div>
        <div class="Calendar__dayDescription">
          Posługa modlitwą wstawienniczą - w godz. 17.00-18.00 - salka Miriam
        </div>
      </div>
    </div>
  </div>
</div>
"""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("9 grudnia 2026", date(2026, 12, 9)),
        ("09 grudzień 2026", date(2026, 12, 9)),
        ("7 stycznia 2026 r.", date(2026, 1, 7)),
        ("28 październik 2026", date(2026, 10, 28)),
        ("  12  lipca  2027 ", date(2027, 7, 12)),
    ],
)
def test_parse_polish_date_valid(raw: str, expected: date) -> None:
    assert parse_polish_date(raw) == expected


@pytest.mark.parametrize("raw", ["", "2026-12-09", "9 smarch 2026", "nie data"])
def test_parse_polish_date_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_polish_date(raw)


def test_parse_year_page_html_extracts_and_sorts_links() -> None:
    links = parse_year_page_html(
        SAMPLE_YEAR_HTML,
        year=2026,
        base_url="https://miriam.rzeszow.pl",
    )

    assert [link.issue_number for link in links] == [765, 759, 728]
    assert links[0].label_hint == "formation"
    assert links[1].label_hint == "announcements_only"
    assert links[1].pdf_url == "https://miriam.rzeszow.pl/wp-content/uploads/2026/10/759.pdf"


def test_parse_calendar_html_extracts_events_and_closest_flag() -> None:
    events = parse_calendar_html(SAMPLE_CALENDAR_HTML)

    assert len(events) == 3
    assert events[0].is_closest is True
    assert events[0].event_date == date(2026, 12, 9)
    assert events[0].title == "Wieczór Charyzmatyczny"
    assert "aula w budynku C DD Tabor" in events[0].details

    assert events[1].is_closest is False
    assert events[1].title == "Post Wspólnotowy"
    assert events[1].details == ""

    assert events[2].event_date == date(2026, 12, 16)
    assert events[2].title == "Posługa modlitwą wstawienniczą"


async def test_fetcher_async_methods_with_mock_transport() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        slug = request.url.params.get("slug")
        if request.url.path == "/wp-json/wp/v2/pages" and slug == "rok-2026":
            payload = [{"id": 2500, "content": {"rendered": SAMPLE_YEAR_HTML}}]
            return httpx.Response(200, json=payload)
        if request.url.path == "/wp-json/wp/v2/pages" and slug == "rok-2099":
            return httpx.Response(200, json=[])
        if request.url.path == "/kalendarz/":
            return httpx.Response(200, text=SAMPLE_CALENDAR_HTML)
        if request.url.path == "/wp-content/uploads/2026/12/765.pdf":
            return httpx.Response(200, content=b"%PDF-1.7\n%mock pdf content")
        if request.url.path == "/wp-content/uploads/2026/12/broken.pdf":
            return httpx.Response(200, text="<html>Not a PDF</html>")
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        fetcher = MiriamFetcher(base_url="https://miriam.rzeszow.pl", client=client)

        links = await fetcher.fetch_bulletin_links(2026)
        assert len(links) == 3
        assert links[0].issue_number == 765

        events = await fetcher.fetch_calendar_events()
        assert len(events) == 3
        assert events[0].is_closest is True

        pdf_bytes = await fetcher.download_pdf(
            "https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf"
        )
        assert pdf_bytes.startswith(b"%PDF-")

        with pytest.raises(MiriamFetchError, match="not found"):
            await fetcher.fetch_bulletin_links(2099)

        with pytest.raises(MiriamFetchError, match="non-PDF payload"):
            await fetcher.download_pdf(
                "https://miriam.rzeszow.pl/wp-content/uploads/2026/12/broken.pdf"
            )


def test_parse_wp_posts_json_cleans_html_and_sorts_newest_first() -> None:
    raw_posts = [
        {
            "id": 3400,
            "date_gmt": "2026-11-20T10:00:00",
            "link": "https://miriam.rzeszow.pl/2026/11/stary-post/",
            "title": {"rendered": "Starszy wpis &#8211; relacja"},
            "excerpt": {"rendered": "<p>Treść &amp; podsumowanie [&hellip;]</p>"},
        },
        {
            "id": 3412,
            "date_gmt": "2026-12-03T18:30:00",
            "link": "https://miriam.rzeszow.pl/2026/12/nowy-post/",
            "title": {"rendered": "Nasycić głód serca"},
            "excerpt": {"rendered": "<p>Spotkanie wspólnoty <b>2 grudnia</b>.</p>"},
        },
    ]

    posts = parse_wp_posts_json(raw_posts)
    assert [p.wp_id for p in posts] == [3412, 3400]
    assert posts[0].title == "Nasycić głód serca"
    assert posts[0].excerpt == "Spotkanie wspólnoty 2 grudnia."
    assert posts[1].title == "Starszy wpis – relacja"
    assert posts[1].excerpt == "Treść & podsumowanie …"
