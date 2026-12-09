"""Idempotent synchronization of bulletins and calendar events into the database."""

from datetime import UTC, date, datetime

from pydantic import BaseModel, ConfigDict
from pydantic_ai.models import Model
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from miriam_backend.config import Settings
from miriam_backend.db.models import (
    AnnouncementRow,
    BulletinRow,
    CalendarEventRow,
    DailyReadingRow,
)
from miriam_backend.fetcher import MiriamFetcher
from miriam_backend.models import Bulletin
from miriam_backend.pdf_parser import parse_bulletin_pdf


class SyncSummary(BaseModel):
    """Result summary returned after running a sync cycle."""

    model_config = ConfigDict(frozen=True)

    year_checked: int
    latest_issue_number: int | None
    bulletin_parsed: bool
    calendar_events_count: int
    input_tokens: int | None = None
    output_tokens: int | None = None


async def save_bulletin(
    session: AsyncSession,
    bulletin: Bulletin,
    *,
    replace_existing: bool = False,
) -> BulletinRow:
    """Persist a validated `Bulletin` along with its daily readings and announcements."""
    existing = await session.get(BulletinRow, bulletin.issue_number)
    if existing is not None:
        if not replace_existing:
            return existing
        await session.delete(existing)
        await session.flush()

    reading_dates = [r.reading_date for r in bulletin.readings]
    if reading_dates:
        await session.execute(
            delete(DailyReadingRow).where(DailyReadingRow.reading_date.in_(reading_dates))
        )

    row = BulletinRow(
        issue_number=bulletin.issue_number,
        issue_date=bulletin.issue_date,
        kind=bulletin.kind,
        pdf_url=bulletin.pdf_url,
        intro_title=bulletin.intro_title,
        pastor_intro=bulletin.pastor_intro,
        validation_warnings=list(bulletin.validation_warnings),
        readings=[
            DailyReadingRow(
                day_of_week=reading.day_of_week,
                reading_date=reading.reading_date,
                title=reading.title,
                motto_quote=reading.motto_quote,
                scripture_reference=reading.scripture_reference,
                scripture_text=reading.scripture_text,
                body_markdown=reading.body_markdown,
                reflection_questions=list(reading.reflection_questions),
            )
            for reading in bulletin.readings
        ],
        announcements=[
            AnnouncementRow(
                order=ann.order,
                title=ann.title,
                body_markdown=ann.body_markdown,
                links=list(ann.links),
            )
            for ann in bulletin.announcements
        ],
    )
    session.add(row)
    await session.flush()
    return row


async def sync_latest_bulletin(
    session: AsyncSession,
    fetcher: MiriamFetcher,
    *,
    year: int | None = None,
    model: Model | str | None = None,
    settings: Settings | None = None,
    force: bool = False,
) -> tuple[int | None, bool, int | None, int | None]:
    """Check WP API for the newest bulletin PDF and parse it only if not already stored."""
    target_year = year if year is not None else date.today().year
    links = await fetcher.fetch_bulletin_links(target_year)
    if not links:
        return None, False, None, None

    latest = links[0]
    existing_issue = await session.scalar(
        select(BulletinRow.issue_number).where(BulletinRow.issue_number == latest.issue_number)
    )
    if existing_issue is not None and not force:
        return latest.issue_number, False, None, None

    pdf_bytes = await fetcher.download_pdf(latest.pdf_url)
    parse_result = await parse_bulletin_pdf(
        pdf_bytes,
        pdf_url=latest.pdf_url,
        model=model,
        settings=settings,
    )
    await save_bulletin(session, parse_result.bulletin, replace_existing=force)
    await session.commit()

    return (
        parse_result.bulletin.issue_number,
        True,
        parse_result.input_tokens,
        parse_result.output_tokens,
    )


async def sync_calendar(session: AsyncSession, fetcher: MiriamFetcher) -> int:
    """Replace stored calendar events with the latest snapshot from `/kalendarz/`."""
    events = await fetcher.fetch_calendar_events()
    now = datetime.now(UTC)

    await session.execute(delete(CalendarEventRow))
    session.add_all(
        [
            CalendarEventRow(
                event_date=event.event_date,
                raw_date=event.raw_date,
                title=event.title,
                details=event.details,
                is_closest=event.is_closest,
                synced_at=now,
            )
            for event in events
        ]
    )
    await session.commit()
    return len(events)


async def run_full_sync(
    session: AsyncSession,
    fetcher: MiriamFetcher,
    *,
    year: int | None = None,
    model: Model | str | None = None,
    settings: Settings | None = None,
    force_bulletin: bool = False,
) -> SyncSummary:
    """Synchronize both the latest bulletin PDF and the community calendar."""
    target_year = year if year is not None else date.today().year
    issue_number, parsed, input_tokens, output_tokens = await sync_latest_bulletin(
        session,
        fetcher,
        year=target_year,
        model=model,
        settings=settings,
        force=force_bulletin,
    )
    events_count = await sync_calendar(session, fetcher)

    return SyncSummary(
        year_checked=target_year,
        latest_issue_number=issue_number,
        bulletin_parsed=parsed,
        calendar_events_count=events_count,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
