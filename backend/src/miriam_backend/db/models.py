"""SQLAlchemy 2.0 ORM models for bulletins, readings, calendar events, and push subscriptions."""

from datetime import UTC, date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from miriam_backend.db.base import Base


def _utcnow() -> datetime:
    return datetime.now(UTC)


class BulletinRow(Base):
    """Persisted weekly community bulletin."""

    __tablename__ = "bulletins"

    issue_number: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    issue_date: Mapped[date] = mapped_column(Date, index=True)
    kind: Mapped[str] = mapped_column(String(32))
    pdf_url: Mapped[str] = mapped_column(String(512))
    intro_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pastor_intro: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_warnings: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    readings: Mapped[list["DailyReadingRow"]] = relationship(
        back_populates="bulletin",
        cascade="all, delete-orphan",
        order_by="DailyReadingRow.reading_date",
    )
    announcements: Mapped[list["AnnouncementRow"]] = relationship(
        back_populates="bulletin",
        cascade="all, delete-orphan",
        order_by="AnnouncementRow.order",
    )


class DailyReadingRow(Base):
    """Single daily formation entry (Czwartek -> Wtorek) linked to a bulletin."""

    __tablename__ = "daily_readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bulletin_issue_number: Mapped[int] = mapped_column(
        ForeignKey("bulletins.issue_number", ondelete="CASCADE"),
        index=True,
    )
    day_of_week: Mapped[str] = mapped_column(String(24))
    reading_date: Mapped[date] = mapped_column(Date, unique=True, index=True)
    title: Mapped[str] = mapped_column(String(255))
    motto_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    scripture_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    scripture_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_markdown: Mapped[str] = mapped_column(Text)
    reflection_questions: Mapped[list[str]] = mapped_column(JSON, default=list)

    bulletin: Mapped[BulletinRow] = relationship(back_populates="readings")


class AnnouncementRow(Base):
    """Numbered weekly announcement extracted from a bulletin PDF."""

    __tablename__ = "announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bulletin_issue_number: Mapped[int] = mapped_column(
        ForeignKey("bulletins.issue_number", ondelete="CASCADE"),
        index=True,
    )
    order: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255))
    body_markdown: Mapped[str] = mapped_column(Text)
    links: Mapped[list[str]] = mapped_column(JSON, default=list)

    bulletin: Mapped[BulletinRow] = relationship(back_populates="announcements")


class CalendarEventRow(Base):
    """Upcoming community event synced from `/kalendarz/`."""

    __tablename__ = "calendar_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    raw_date: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255))
    details: Mapped[str] = mapped_column(Text, default="")
    is_closest: Mapped[bool] = mapped_column(Boolean, default=False)
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PushSubscriptionRow(Base):
    """Anonymous Web Push subscription keyed by browser-generated UUID (no PII)."""

    __tablename__ = "push_subscriptions"

    device_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(String(255))
    auth: Mapped[str] = mapped_column(String(255))
    morning_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    evening_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    angelus_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monthly_prayer_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Warsaw")
    last_read_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_notified_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_notified_slot: Mapped[str | None] = mapped_column(String(16), nullable=True)
    last_angelus_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_angelus_notified_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_monthly_prayer_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_monthly_prayer_notified_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    snooze_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    snooze_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    angelus_snooze_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    angelus_snooze_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    monthly_prayer_snooze_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    monthly_prayer_snooze_hour: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
    )


class NewsPostRow(Base):
    """News/announcement post synced from WordPress `/wp-json/wp/v2/posts`."""

    __tablename__ = "news_posts"

    wp_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    title: Mapped[str] = mapped_column(String(512))
    excerpt: Mapped[str] = mapped_column(Text, default="")
    url: Mapped[str] = mapped_column(String(512))
    synced_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class CommunityInfoRow(Base):
    """Singleton row storing the latest extracted community contacts and ministries."""

    __tablename__ = "community_info"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False, default=1)
    source_issue_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    payload: Mapped[dict[str, object]] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
    )


class MonthlyPrayerRow(Base):
    """Monthly prayer for the prayer ministry (Diakonia Modlitewna), updated once a month."""

    __tablename__ = "monthly_prayers"

    month_key: Mapped[str] = mapped_column(String(7), primary_key=True)  # YYYY-MM
    month_label: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255))
    intention: Mapped[str | None] = mapped_column(Text, nullable=True)
    body_markdown: Mapped[str] = mapped_column(Text)
    closing_invocation: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
    )


class CustomPushReminderRow(Base):
    """Optional user-defined daily Web Push reminder (e.g., Rosary decade, Loreto Litany)."""

    __tablename__ = "custom_push_reminders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(
        ForeignKey("push_subscriptions.device_id", ondelete="CASCADE"),
        index=True,
    )
    label: Mapped[str] = mapped_column(String(80))
    hour: Mapped[int] = mapped_column(Integer)
    last_notified_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        onupdate=_utcnow,
    )
