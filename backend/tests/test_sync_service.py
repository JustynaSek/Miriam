"""Unit and integration tests for sync_service and content_service on in-memory SQLite."""

from collections.abc import AsyncIterator
from datetime import date

import httpx
import pytest
from pydantic_ai.models.test import TestModel
from sqlalchemy.ext.asyncio import AsyncSession

from miriam_backend.db.base import Base
from miriam_backend.db.session import create_engine, create_session_factory
from miriam_backend.fetcher import MiriamFetcher
from miriam_backend.models import DAY_ORDER, Announcement, Bulletin
from miriam_backend.services.content_service import (
    get_community_info,
    get_current_bulletin,
    get_news_posts,
    get_today_payload,
    get_upcoming_calendar,
)
from miriam_backend.services.sync_service import run_full_sync, save_bulletin

YEAR_HTML = """
<ul class="wp-block-list">
  <li>
    <a href="https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf">Biuletyn nr 765</a>
    – „Teksty do formacji od 10.12.2026”
  </li>
</ul>
"""

CALENDAR_HTML = """
<div class="Calendar">
  <div class="Calendar__day">
    <div class="Calendar__theClosest">Najbliższe spotkanie:</div>
    <div class="Calendar__dayDate">9 grudnia 2026</div>
    <div class="Calendar__dayDescription">Wieczór Charyzmatyczny - aula DD Tabor</div>
  </div>
  <div class="Calendar__day">
    <div class="Calendar__dayDate">16 grudnia 2026</div>
    <div class="Calendar__dayDescription">Spotkanie modlitewne Wspólnoty Miriam</div>
  </div>
</div>
"""


def _formation_output() -> dict[str, object]:
    return {
        "issue_number": 765,
        "issue_date": "2026-12-09",
        "kind": "formation",
        "intro_title": "Kochani!",
        "pastor_intro": "Zapraszam na nowy tydzień formacji.",
        "readings": [
            {
                "day_of_week": day,
                "title": f"Dzień {day}",
                "motto_quote": "Cytat przewodni.",
                "scripture_reference": "Ps 18,3",
                "scripture_text": "Pan moją opoką.",
                "body_markdown": f"Treść na {day}.",
                "reflection_questions": ["Pytanie 1?"],
            }
            for day in DAY_ORDER
        ],
        "announcements": [
            {
                "order": 1,
                "title": "Wieczór Charyzmatyczny",
                "body_markdown": "Środa o 18:00 w DD Tabor.",
                "links": ["https://miriam.rzeszow.pl/kalendarz/"],
            }
        ],
        "community_info": {
            "meeting_place": "Dom Diecezjalny Tabor, ul. Połonińska 25",
            "prayer_emergency_sms_number": "884-315-151",
            "prayer_emergency_rules": ["Max. liczba znaków 160 (1 SMS)."],
            "community_email": "miriam.rzeszow@gmail.com",
            "leaders": [
                {
                    "role": "Lider",
                    "name": "Marcin Zacharski",
                    "phone": "668-451-691",
                    "email": "marcin.zacharski@interia.pl",
                }
            ],
            "ministries": [
                {"ministry": "diakonia medialna", "animator": "Klaudia Winiarska – Przydział"}
            ],
        },
    }


@pytest.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = create_session_factory(engine)
    async with session_factory() as session:
        yield session

    await engine.dispose()


async def test_run_full_sync_is_idempotent_and_powers_content_queries(
    db_session: AsyncSession,
) -> None:
    pdf_download_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal pdf_download_calls
        if request.url.path == "/wp-json/wp/v2/pages":
            return httpx.Response(200, json=[{"id": 2500, "content": {"rendered": YEAR_HTML}}])
        if request.url.path == "/wp-json/wp/v2/posts":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 3412,
                        "date_gmt": "2026-12-03T18:30:00",
                        "link": "https://miriam.rzeszow.pl/2026/12/relacja/",
                        "title": {"rendered": "Relacja ze spotkania"},
                        "excerpt": {"rendered": "<p>Krótki opis spotkania.</p>"},
                    }
                ],
            )
        if request.url.path == "/kalendarz/":
            return httpx.Response(200, text=CALENDAR_HTML)
        if request.url.path.endswith("/765.pdf"):
            pdf_download_calls += 1
            return httpx.Response(200, content=b"%PDF-1.7\n%mock")
        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        fetcher = MiriamFetcher(base_url="https://miriam.rzeszow.pl", client=client)
        model = TestModel(custom_output_args=_formation_output())

        first = await run_full_sync(db_session, fetcher, year=2026, model=model)
        assert first.latest_issue_number == 765
        assert first.bulletin_parsed is True
        assert first.calendar_events_count == 2
        assert first.news_posts_count == 1
        assert pdf_download_calls == 1

        # Second sync must skip PDF download & LLM call because issue 765 is already stored.
        second = await run_full_sync(db_session, fetcher, year=2026, model=model)
        assert second.latest_issue_number == 765
        assert second.bulletin_parsed is False
        assert pdf_download_calls == 1

    current = await get_current_bulletin(db_session)
    assert current is not None
    assert current.issue_number == 765
    assert len(current.readings) == 6

    thursday = await get_today_payload(db_session, target_date=date(2026, 12, 10))
    assert thursday.status == "reading"
    assert thursday.reading is not None
    assert thursday.reading.day_of_week == "czwartek"
    assert thursday.previous_reading_date == date(2026, 12, 9)
    assert thursday.next_reading_date == date(2026, 12, 11)

    wednesday = await get_today_payload(db_session, target_date=date(2026, 12, 9))
    assert wednesday.status == "wednesday_meeting"
    assert wednesday.reading is None
    assert wednesday.pastor_intro == "Zapraszam na nowy tydzień formacji."
    assert wednesday.next_meeting is not None
    assert wednesday.next_meeting.title == "Wieczór Charyzmatyczny"
    assert wednesday.next_reading_date == date(2026, 12, 10)

    upcoming = await get_upcoming_calendar(db_session, from_date=date(2026, 12, 10))
    assert len(upcoming) == 1
    assert upcoming[0].event_date == date(2026, 12, 16)

    news = await get_news_posts(db_session)
    assert len(news) == 1
    assert news[0].title == "Relacja ze spotkania"

    contact = await get_community_info(db_session)
    assert contact is not None
    assert contact.prayer_emergency_sms_number == "884-315-151"
    assert contact.source_issue_number == 765
    assert contact.ministries[0].ministry == "diakonia medialna"


async def test_today_payload_handles_announcements_only_week(db_session: AsyncSession) -> None:
    bulletin = Bulletin(
        issue_number=759,
        issue_date=date(2026, 10, 28),
        kind="announcements_only",
        pdf_url="https://miriam.rzeszow.pl/wp-content/uploads/2026/10/759.pdf",
        readings=[],
        announcements=[
            Announcement(order=1, title="Przerwa", body_markdown="Same ogłoszenia w tym tygodniu.")
        ],
    )
    await save_bulletin(db_session, bulletin)
    await db_session.commit()

    payload = await get_today_payload(db_session, target_date=date(2026, 10, 29))
    assert payload.status == "announcements_only"
    assert payload.reading is None
    assert len(payload.announcements) == 1
    assert payload.announcements[0].title == "Przerwa"
