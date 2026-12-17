"""Monthly prayer storage and retrieval for Diakonia Modlitewna."""

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from miriam_backend.db.models import MonthlyPrayerRow

DEFAULT_MONTHLY_PRAYER_DATA = {
    "month_key": "2026-12",
    "month_label": "Grudzień 2026",
    "title": "Modlitwa do Maryi Niepokalanie Poczętej",
    "intention": None,
    "body_markdown": (
        "Maryjo Niepokalanie Poczęta, razem z Tobą uwielbiam miłosiernego Boga, "
        "który od pierwszej chwili Twojego istnienia zachował Cię od grzechu pierworodnego "
        "i obdarzył pełnią łaski.\n\n"
        "Niech Święty Początek Twojego życia będzie dla mnie znakiem darmowej miłości Boga "
        "i zwycięstwa dobra nad złem.\n\n"
        "Maryjo, Jutrzenko zbawienia, wspieraj mnie w dążeniu do świętości. "
        "Pomagaj mi otwierać się na działanie Ducha Świętego. "
        "Ucz mnie bezgranicznego zaufania w moc Chrystusowego Odkupienia.\n\n"
        "Niech każdego dnia pociąga mnie przykład Twojego pięknego życia, "
        "abym coraz bardziej stawał się święty i nieskalany przed Obliczem Pana. Amen."
    ),
    "closing_invocation": (
        "Niepokalane Poczęcie Maryi Dziewicy,\n"
        "niech nam będzie zbawieniem i obroną!"
    ),
}


class MonthlyPrayerPayload(BaseModel):
    """Public response describing the current monthly prayer for Diakonia Modlitewna."""

    model_config = ConfigDict(frozen=True)

    month_key: str
    month_label: str
    title: str
    intention: str | None = None
    body_markdown: str
    closing_invocation: str | None = None


class MonthlyPrayerUpsert(BaseModel):
    """Protected admin payload for updating the monthly prayer without redeploying."""

    model_config = ConfigDict(frozen=True)

    month_key: str = Field(
        pattern=r"^\d{4}-\d{2}$",
        examples=["2027-01"],
        description="Month key in YYYY-MM format (e.g. 2027-01).",
    )
    month_label: str = Field(min_length=2, max_length=64, examples=["Styczeń 2027"])
    title: str = Field(min_length=2, max_length=255)
    intention: str | None = None
    body_markdown: str = Field(min_length=5)
    closing_invocation: str | None = None


def get_default_monthly_prayer() -> MonthlyPrayerPayload:
    """Return built-in December 2026 prayer used until a newer entry is stored in DB."""
    return MonthlyPrayerPayload.model_validate(DEFAULT_MONTHLY_PRAYER_DATA)


async def get_current_monthly_prayer(session: AsyncSession) -> MonthlyPrayerPayload:
    """Return the latest stored monthly prayer, falling back to the built-in default."""
    row = await session.scalar(
        select(MonthlyPrayerRow).order_by(desc(MonthlyPrayerRow.month_key)).limit(1)
    )
    if row is None:
        return get_default_monthly_prayer()
    return MonthlyPrayerPayload(
        month_key=row.month_key,
        month_label=row.month_label,
        title=row.title,
        intention=row.intention,
        body_markdown=row.body_markdown,
        closing_invocation=row.closing_invocation,
    )


async def upsert_monthly_prayer(
    session: AsyncSession,
    payload: MonthlyPrayerUpsert,
) -> MonthlyPrayerPayload:
    """Create or replace a monthly prayer entry for `payload.month_key`."""
    row = await session.get(MonthlyPrayerRow, payload.month_key)
    now = datetime.now(UTC)
    if row is None:
        row = MonthlyPrayerRow(
            month_key=payload.month_key,
            month_label=payload.month_label.strip(),
            title=payload.title.strip(),
            intention=payload.intention.strip() if payload.intention else None,
            body_markdown=payload.body_markdown.strip(),
            closing_invocation=(
                payload.closing_invocation.strip() if payload.closing_invocation else None
            ),
            updated_at=now,
        )
        session.add(row)
    else:
        row.month_label = payload.month_label.strip()
        row.title = payload.title.strip()
        row.intention = payload.intention.strip() if payload.intention else None
        row.body_markdown = payload.body_markdown.strip()
        row.closing_invocation = (
            payload.closing_invocation.strip() if payload.closing_invocation else None
        )
        row.updated_at = now

    await session.commit()
    return MonthlyPrayerPayload(
        month_key=row.month_key,
        month_label=row.month_label,
        title=row.title,
        intention=row.intention,
        body_markdown=row.body_markdown,
        closing_invocation=row.closing_invocation,
    )
