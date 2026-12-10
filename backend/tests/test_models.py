"""Unit tests for Pydantic domain models and deterministic date calculations."""

from datetime import date

import pytest
from pydantic import ValidationError

from miriam_backend.models import (
    Announcement,
    Bulletin,
    BulletinExtraction,
    ExtractedDailyReading,
    compute_reading_date,
)


def _make_reading(day: str, title: str = "Tytuł") -> ExtractedDailyReading:
    return ExtractedDailyReading(
        day_of_week=day,  # type: ignore[arg-type]
        title=title,
        body_markdown="Treść rozważania na dziś.",
    )


def test_compute_reading_date_for_wednesday_issue() -> None:
    issue = date(2026, 12, 9)  # Wednesday (Biuletyn nr 765)
    assert compute_reading_date(issue, "czwartek") == date(2026, 12, 10)
    assert compute_reading_date(issue, "piatek") == date(2026, 12, 11)
    assert compute_reading_date(issue, "sobota") == date(2026, 12, 12)
    assert compute_reading_date(issue, "niedziela") == date(2026, 12, 13)
    assert compute_reading_date(issue, "poniedzialek") == date(2026, 12, 14)
    assert compute_reading_date(issue, "wtorek") == date(2026, 12, 15)


def test_compute_reading_date_handles_thursday_and_tuesday_issue_dates() -> None:
    thursday_issue = date(2026, 12, 10)
    assert compute_reading_date(thursday_issue, "czwartek") == date(2026, 12, 10)
    assert compute_reading_date(thursday_issue, "wtorek") == date(2026, 12, 15)

    tuesday_issue = date(2026, 12, 8)
    assert compute_reading_date(tuesday_issue, "czwartek") == date(2026, 12, 10)
    assert compute_reading_date(tuesday_issue, "wtorek") == date(2026, 12, 15)


def test_announcements_only_cannot_contain_readings() -> None:
    with pytest.raises(ValidationError, match="cannot contain daily readings"):
        BulletinExtraction(
            issue_number=759,
            issue_date=date(2026, 10, 28),
            kind="announcements_only",
            readings=[_make_reading("czwartek")],
            announcements=[],
        )


def test_formation_requires_at_least_one_reading() -> None:
    with pytest.raises(ValidationError, match="at least one daily reading"):
        BulletinExtraction(
            issue_number=765,
            issue_date=date(2026, 12, 9),
            kind="formation",
            readings=[],
        )


def test_formation_rejects_duplicate_days() -> None:
    with pytest.raises(ValidationError, match="Duplicate daily reading"):
        BulletinExtraction(
            issue_number=765,
            issue_date=date(2026, 12, 9),
            kind="formation",
            readings=[_make_reading("czwartek"), _make_reading("czwartek")],
        )


def test_bulletin_from_extraction_sorts_days_and_emits_soft_warnings() -> None:
    extraction = BulletinExtraction(
        issue_number=728,
        issue_date=date(2026, 1, 8),  # Thursday (non-Wednesday)
        kind="formation",
        readings=[_make_reading("wtorek"), _make_reading("czwartek")],
        announcements=[
            Announcement(order=1, title="Spotkanie", body_markdown="Środa 18:00."),
        ],
    )

    bulletin = Bulletin.from_extraction(
        extraction,
        pdf_url="https://miriam.rzeszow.pl/wp-content/uploads/2026/01/728.pdf",
    )

    assert [r.day_of_week for r in bulletin.readings] == ["czwartek", "wtorek"]
    assert bulletin.readings[0].reading_date == date(2026, 1, 8)
    assert bulletin.readings[1].reading_date == date(2026, 1, 13)
    assert len(bulletin.validation_warnings) == 2
    assert any("not a Wednesday" in w for w in bulletin.validation_warnings)
    assert any("Expected 6 formation days" in w for w in bulletin.validation_warnings)


def test_settings_ignores_unrelated_global_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    from miriam_backend.config import Settings

    monkeypatch.setenv("DATABASE_URL", "postgresql://other-project/db")
    monkeypatch.delenv("MIRIAM_DATABASE_URL", raising=False)

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.database_url == "sqlite+aiosqlite:///./miriam.db"


def test_settings_strips_accidental_whitespace_from_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from miriam_backend.config import Settings

    monkeypatch.setenv("VAPID_PUBLIC_KEY", "  BJeEag_key  \n")
    monkeypatch.setenv("VAPID_PRIVATE_KEY", "\tsecret-priv  ")
    monkeypatch.setenv("SYNC_API_KEY", " my-sync-key ")
    monkeypatch.setenv("GEMINI_API_KEY", "   ")

    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.vapid_public_key == "BJeEag_key"
    assert settings.vapid_private_key == "secret-priv"
    assert settings.sync_api_key == "my-sync-key"
    assert settings.gemini_api_key is None
