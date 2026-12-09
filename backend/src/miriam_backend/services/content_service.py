"""Read-side queries powering the Angular PWA screens (`Today`, `Current Bulletin`, `Calendar`)."""

from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from miriam_backend.db.models import (
    AnnouncementRow,
    BulletinRow,
    CalendarEventRow,
    CommunityInfoRow,
    DailyReadingRow,
    NewsPostRow,
)
from miriam_backend.models import (
    WEDNESDAY_WEEKDAY,
    Announcement,
    Bulletin,
    CalendarEvent,
    CommunityInfo,
    DailyReading,
    NewsPost,
)

TodayStatus = Literal["reading", "wednesday_meeting", "announcements_only", "no_data"]


class TodayPayload(BaseModel):
    """Unified payload for the PWA 'Dzisiaj' home screen."""

    model_config = ConfigDict(frozen=True)

    requested_date: date
    status: TodayStatus
    bulletin_issue_number: int | None = None
    bulletin_pdf_url: str | None = None
    reading: DailyReading | None = None
    previous_reading_date: date | None = None
    next_reading_date: date | None = None
    pastor_intro_title: str | None = None
    pastor_intro: str | None = None
    next_meeting: CalendarEvent | None = None
    announcements: list[Announcement] = Field(default_factory=list)


def _reading_row_to_domain(row: DailyReadingRow) -> DailyReading:
    return DailyReading(
        day_of_week=row.day_of_week,  # type: ignore[arg-type]
        reading_date=row.reading_date,
        title=row.title,
        motto_quote=row.motto_quote,
        scripture_reference=row.scripture_reference,
        scripture_text=row.scripture_text,
        body_markdown=row.body_markdown,
        reflection_questions=list(row.reflection_questions),
    )


def _announcement_row_to_domain(row: AnnouncementRow) -> Announcement:
    return Announcement(
        order=row.order,
        title=row.title,
        body_markdown=row.body_markdown,
        links=list(row.links),
    )


def _bulletin_row_to_domain(row: BulletinRow) -> Bulletin:
    return Bulletin(
        issue_number=row.issue_number,
        issue_date=row.issue_date,
        kind=row.kind,  # type: ignore[arg-type]
        pdf_url=row.pdf_url,
        intro_title=row.intro_title,
        pastor_intro=row.pastor_intro,
        readings=[_reading_row_to_domain(r) for r in row.readings],
        announcements=[_announcement_row_to_domain(a) for a in row.announcements],
        validation_warnings=list(row.validation_warnings),
    )


def _event_row_to_domain(row: CalendarEventRow) -> CalendarEvent:
    return CalendarEvent(
        event_date=row.event_date,
        raw_date=row.raw_date,
        title=row.title,
        details=row.details,
        is_closest=row.is_closest,
    )


async def get_current_bulletin(session: AsyncSession) -> Bulletin | None:
    """Return the most recent bulletin (highest issue number) with readings and announcements."""
    stmt = (
        select(BulletinRow)
        .options(
            selectinload(BulletinRow.readings),
            selectinload(BulletinRow.announcements),
        )
        .order_by(BulletinRow.issue_number.desc())
        .limit(1)
    )
    row = await session.scalar(stmt)
    return _bulletin_row_to_domain(row) if row is not None else None


async def get_upcoming_calendar(
    session: AsyncSession,
    *,
    from_date: date,
) -> list[CalendarEvent]:
    """Return calendar events on or after `from_date`, sorted chronologically."""
    stmt = (
        select(CalendarEventRow)
        .where(CalendarEventRow.event_date >= from_date)
        .order_by(CalendarEventRow.event_date.asc(), CalendarEventRow.id.asc())
    )
    rows = (await session.scalars(stmt)).all()
    return [_event_row_to_domain(row) for row in rows]


async def get_news_posts(session: AsyncSession, *, limit: int = 10) -> list[NewsPost]:
    """Return latest WordPress news posts sorted newest-first."""
    stmt = (
        select(NewsPostRow)
        .order_by(NewsPostRow.published_at.desc(), NewsPostRow.wp_id.desc())
        .limit(limit)
    )
    rows = (await session.scalars(stmt)).all()
    return [
        NewsPost(
            wp_id=row.wp_id,
            published_at=row.published_at,
            title=row.title,
            excerpt=row.excerpt,
            url=row.url,
        )
        for row in rows
    ]


async def get_community_info(session: AsyncSession) -> CommunityInfo | None:
    """Return the latest stored community contact & ministry info."""
    row = await session.get(CommunityInfoRow, 1)
    if row is None or not row.payload:
        return None
    return CommunityInfo.model_validate(row.payload)


async def _find_adjacent_reading_dates(
    session: AsyncSession,
    target_date: date,
) -> tuple[date | None, date | None]:
    """Find previous and next navigable dates across both daily readings and Wednesday issues."""
    prev_reading = await session.scalar(
        select(DailyReadingRow.reading_date)
        .where(DailyReadingRow.reading_date < target_date)
        .order_by(DailyReadingRow.reading_date.desc())
        .limit(1)
    )
    prev_issue = await session.scalar(
        select(BulletinRow.issue_date)
        .where(BulletinRow.issue_date < target_date)
        .order_by(BulletinRow.issue_date.desc())
        .limit(1)
    )
    next_reading = await session.scalar(
        select(DailyReadingRow.reading_date)
        .where(DailyReadingRow.reading_date > target_date)
        .order_by(DailyReadingRow.reading_date.asc())
        .limit(1)
    )
    next_issue = await session.scalar(
        select(BulletinRow.issue_date)
        .where(BulletinRow.issue_date > target_date)
        .order_by(BulletinRow.issue_date.asc())
        .limit(1)
    )

    prev_candidates = [d for d in (prev_reading, prev_issue) if d is not None]
    next_candidates = [d for d in (next_reading, next_issue) if d is not None]

    prev_date = max(prev_candidates) if prev_candidates else None
    next_date = min(next_candidates) if next_candidates else None
    return prev_date, next_date


async def get_today_payload(session: AsyncSession, *, target_date: date) -> TodayPayload:
    """Build the home screen payload for `target_date`."""
    next_meeting_row = await session.scalar(
        select(CalendarEventRow)
        .where(CalendarEventRow.event_date >= target_date)
        .order_by(CalendarEventRow.event_date.asc(), CalendarEventRow.id.asc())
        .limit(1)
    )
    next_meeting = _event_row_to_domain(next_meeting_row) if next_meeting_row else None

    reading_row = await session.scalar(
        select(DailyReadingRow)
        .options(
            selectinload(DailyReadingRow.bulletin).selectinload(BulletinRow.announcements)
        )
        .where(DailyReadingRow.reading_date == target_date)
    )

    prev_date, next_date = await _find_adjacent_reading_dates(session, target_date)

    if reading_row is not None:
        bulletin = reading_row.bulletin
        return TodayPayload(
            requested_date=target_date,
            status="reading",
            bulletin_issue_number=bulletin.issue_number,
            bulletin_pdf_url=bulletin.pdf_url,
            reading=_reading_row_to_domain(reading_row),
            previous_reading_date=prev_date,
            next_reading_date=next_date,
            pastor_intro_title=bulletin.intro_title,
            pastor_intro=bulletin.pastor_intro,
            next_meeting=next_meeting,
            announcements=[_announcement_row_to_domain(a) for a in bulletin.announcements],
        )

    latest = await get_current_bulletin(session)
    if latest is None:
        return TodayPayload(
            requested_date=target_date,
            status="no_data",
            previous_reading_date=prev_date,
            next_reading_date=next_date,
            next_meeting=next_meeting,
        )

    if latest.kind == "announcements_only":
        status: TodayStatus = "announcements_only"
    elif target_date.weekday() == WEDNESDAY_WEEKDAY:
        status = "wednesday_meeting"
    else:
        status = "no_data"

    return TodayPayload(
        requested_date=target_date,
        status=status,
        bulletin_issue_number=latest.issue_number,
        bulletin_pdf_url=latest.pdf_url,
        previous_reading_date=prev_date,
        next_reading_date=next_date,
        pastor_intro_title=latest.intro_title,
        pastor_intro=latest.pastor_intro,
        next_meeting=next_meeting,
        announcements=latest.announcements,
    )
