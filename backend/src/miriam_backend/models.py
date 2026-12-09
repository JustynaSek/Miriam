"""Domain and extraction Pydantic v2 models for Miriam Companion."""

from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

DayOfWeek = Literal[
    "czwartek",
    "piatek",
    "sobota",
    "niedziela",
    "poniedzialek",
    "wtorek",
]

BulletinKind = Literal["formation", "announcements_only"]

DAY_ORDER: tuple[DayOfWeek, ...] = (
    "czwartek",
    "piatek",
    "sobota",
    "niedziela",
    "poniedzialek",
    "wtorek",
)

DAY_OFFSET_FROM_THURSDAY: dict[DayOfWeek, int] = {
    day: index for index, day in enumerate(DAY_ORDER)
}

THURSDAY_WEEKDAY = 3
WEDNESDAY_WEEKDAY = 2


def compute_reading_date(issue_date: date, day_of_week: DayOfWeek) -> date:
    """Compute calendar date for a formation day relative to the bulletin issue date.

    Weekly bulletins are normally published on Wednesday and cover the 6 days
    starting on the following Thursday (Czwartek -> Wtorek). Anchoring on the
    first Thursday on or after `issue_date` guarantees monotonic dates even if
    an issue is dated on Tuesday or Thursday around holidays.
    """
    days_until_thursday = (THURSDAY_WEEKDAY - issue_date.weekday()) % 7
    first_thursday = issue_date + timedelta(days=days_until_thursday)
    return first_thursday + timedelta(days=DAY_OFFSET_FROM_THURSDAY[day_of_week])


class BulletinLink(BaseModel):
    """Reference to a bulletin PDF discovered on a yearly WordPress page."""

    model_config = ConfigDict(frozen=True)

    issue_number: int = Field(ge=1)
    title: str = Field(min_length=1)
    pdf_url: str = Field(min_length=1)
    year: int = Field(ge=2012, le=2100)
    label_hint: str | None = None


class CalendarEvent(BaseModel):
    """Single event parsed from the community `/kalendarz/` page."""

    model_config = ConfigDict(frozen=True)

    event_date: date
    raw_date: str = Field(min_length=1)
    title: str = Field(min_length=1)
    details: str = ""
    is_closest: bool = False


class NewsPost(BaseModel):
    """Community news/announcement article fetched from WordPress `/aktualnosci/`."""

    model_config = ConfigDict(frozen=True)

    wp_id: int = Field(ge=1)
    published_at: datetime
    title: str = Field(min_length=1)
    excerpt: str = ""
    url: str = Field(min_length=1)


class CommunityLeader(BaseModel):
    """Role in the community leadership structure (Pasterz, Lider, V-ce lider)."""

    model_config = ConfigDict(frozen=True)

    role: str = Field(min_length=1)
    name: str = Field(min_length=1)
    phone: str | None = None
    email: str | None = None


class MinistryAnimator(BaseModel):
    """Ministry (diakonia) and its animator listed in the bulletin sidebar."""

    model_config = ConfigDict(frozen=True)

    ministry: str = Field(min_length=1)
    animator: str = Field(min_length=1)


class CommunityInfo(BaseModel):
    """Community contacts, leadership, ministry animators, and SMS Prayer Emergency info."""

    model_config = ConfigDict(frozen=True)

    meeting_place: str | None = None
    prayer_emergency_sms_number: str | None = None
    prayer_emergency_rules: list[str] = Field(default_factory=list)
    community_email: str | None = None
    website_url: str | None = None
    facebook_url: str | None = None
    intercessory_prayer_url: str = "https://miriam.rzeszow.pl/modlitwa-wstawiennicza/"
    editor_name: str | None = None
    leaders: list[CommunityLeader] = Field(default_factory=list)
    ministries: list[MinistryAnimator] = Field(default_factory=list)
    source_issue_number: int | None = None

    def has_meaningful_data(self) -> bool:
        """Return True if at least one core contact field was extracted."""
        return bool(
            self.prayer_emergency_sms_number
            or self.leaders
            or self.ministries
            or self.community_email
        )


class Announcement(BaseModel):
    """Single community announcement extracted from a bulletin PDF."""

    model_config = ConfigDict(frozen=True)

    order: int = Field(ge=1)
    title: str = Field(min_length=1)
    body_markdown: str = Field(min_length=1)
    links: list[str] = Field(default_factory=list)


class ExtractedDailyReading(BaseModel):
    """Daily formation entry produced directly by the LLM extractor (without calendar math)."""

    model_config = ConfigDict(frozen=True)

    day_of_week: DayOfWeek
    title: str = Field(min_length=1)
    motto_quote: str | None = None
    scripture_reference: str | None = None
    scripture_text: str | None = None
    body_markdown: str = Field(min_length=1)
    reflection_questions: list[str] = Field(default_factory=list)


class DailyReading(ExtractedDailyReading):
    """Enriched daily formation entry with deterministically computed calendar date."""

    reading_date: date


class BulletinExtraction(BaseModel):
    """Structured output schema returned by the PydanticAI PDF extraction agent."""

    model_config = ConfigDict(frozen=True)

    issue_number: int = Field(ge=1)
    issue_date: date
    kind: BulletinKind
    intro_title: str | None = None
    pastor_intro: str | None = None
    readings: list[ExtractedDailyReading] = Field(default_factory=list)
    announcements: list[Announcement] = Field(default_factory=list)
    community_info: CommunityInfo | None = None

    @model_validator(mode="after")
    def validate_readings_consistency(self) -> "BulletinExtraction":
        if self.kind == "announcements_only" and self.readings:
            raise ValueError("Announcements-only bulletin cannot contain daily readings.")

        if self.kind == "formation":
            if not self.readings:
                raise ValueError("Formation bulletin must contain at least one daily reading.")

            seen_days: set[DayOfWeek] = set()
            for reading in self.readings:
                if reading.day_of_week in seen_days:
                    raise ValueError(f"Duplicate daily reading for day '{reading.day_of_week}'.")
                seen_days.add(reading.day_of_week)

        return self


class Bulletin(BaseModel):
    """Final validated and date-enriched community bulletin."""

    model_config = ConfigDict(frozen=True)

    issue_number: int = Field(ge=1)
    issue_date: date
    kind: BulletinKind
    pdf_url: str = Field(min_length=1)
    intro_title: str | None = None
    pastor_intro: str | None = None
    readings: list[DailyReading] = Field(default_factory=list)
    announcements: list[Announcement] = Field(default_factory=list)
    community_info: CommunityInfo | None = None
    validation_warnings: list[str] = Field(default_factory=list)

    @classmethod
    def from_extraction(cls, extraction: BulletinExtraction, *, pdf_url: str) -> "Bulletin":
        """Enrich LLM extraction with deterministic dates, canonical order, and soft warnings."""
        warnings: list[str] = []

        if extraction.issue_date.weekday() != WEDNESDAY_WEEKDAY:
            warnings.append(
                f"Issue date {extraction.issue_date.isoformat()} is not a Wednesday; "
                "dates were anchored to the next Thursday."
            )

        sorted_readings = sorted(
            extraction.readings,
            key=lambda r: DAY_OFFSET_FROM_THURSDAY[r.day_of_week],
        )

        enriched_readings = [
            DailyReading(
                **reading.model_dump(),
                reading_date=compute_reading_date(extraction.issue_date, reading.day_of_week),
            )
            for reading in sorted_readings
        ]

        if extraction.kind == "formation" and len(enriched_readings) != len(DAY_ORDER):
            missing = [
                day
                for day in DAY_ORDER
                if day not in {reading.day_of_week for reading in enriched_readings}
            ]
            warnings.append(
                f"Expected {len(DAY_ORDER)} formation days, got {len(enriched_readings)} "
                f"(missing: {', '.join(missing)})."
            )

        community_info = (
            extraction.community_info.model_copy(
                update={"source_issue_number": extraction.issue_number}
            )
            if extraction.community_info is not None
            else None
        )

        return cls(
            issue_number=extraction.issue_number,
            issue_date=extraction.issue_date,
            kind=extraction.kind,
            pdf_url=pdf_url,
            intro_title=extraction.intro_title,
            pastor_intro=extraction.pastor_intro,
            readings=enriched_readings,
            announcements=extraction.announcements,
            community_info=community_info,
            validation_warnings=warnings,
        )
