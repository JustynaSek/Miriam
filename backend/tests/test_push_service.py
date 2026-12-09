"""Unit tests for anonymous Web Push subscriptions and smart reminder dispatch."""

from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from miriam_backend.db.base import Base
from miriam_backend.db.models import PushSubscriptionRow
from miriam_backend.db.session import create_engine, create_session_factory
from miriam_backend.models import Bulletin, DailyReading
from miriam_backend.services.push_service import (
    PushDeliveryError,
    PushSubscriptionKeys,
    PushSubscriptionUpsert,
    ReadStatusUpdate,
    dispatch_due_reminders,
    update_read_status,
    upsert_subscription,
)
from miriam_backend.services.sync_service import save_bulletin


class FakePushSender:
    """In-memory PushSender double capturing payloads and optionally simulating errors."""

    def __init__(self, *, fail_status_by_endpoint: dict[str, int] | None = None) -> None:
        self.sent: list[tuple[str, dict[str, Any]]] = []
        self._fail_status = fail_status_by_endpoint or {}

    async def send(
        self,
        *,
        endpoint: str,
        p256dh: str,
        auth: str,
        payload: dict[str, Any],
    ) -> None:
        if endpoint in self._fail_status:
            raise PushDeliveryError(
                "Simulated push failure",
                status_code=self._fail_status[endpoint],
            )
        self.sent.append((endpoint, payload))


@pytest.fixture
async def db_session() -> AsyncIterator[AsyncSession]:
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = create_session_factory(engine)
    async with session_factory() as session:
        bulletin = Bulletin(
            issue_number=765,
            issue_date=date(2026, 12, 9),
            kind="formation",
            pdf_url="https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf",
            readings=[
                DailyReading(
                    day_of_week="czwartek",
                    reading_date=date(2026, 12, 10),
                    title="Wieżo Dawidowa",
                    body_markdown="Bóg jest naszą największą siłą.",
                )
            ],
        )
        await save_bulletin(session, bulletin)
        await session.commit()
        yield session

    await engine.dispose()


def _make_sub(
    endpoint: str,
    morning: int | None = 8,
    evening: int | None = 20,
    angelus: int | None = 12,
) -> PushSubscriptionUpsert:
    return PushSubscriptionUpsert(
        endpoint=endpoint,
        keys=PushSubscriptionKeys(p256dh="p256dh-key", auth="auth-secret"),
        morning_hour=morning,
        evening_hour=evening,
        angelus_hour=angelus,
        timezone="Europe/Warsaw",
    )


async def test_morning_push_sends_ngsw_payload_and_deduplicates_same_hour(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-11111111",
        payload=_make_sub("https://push.example/sub-1"),
    )

    sender = FakePushSender()
    # 07:00 UTC in December == 08:00 Europe/Warsaw (CET)
    morning_utc = datetime(2026, 12, 10, 7, 15, tzinfo=UTC)

    first = await dispatch_due_reminders(db_session, sender, now_utc=morning_utc)
    assert first.sent_count == 1
    assert len(sender.sent) == 1
    endpoint, payload = sender.sent[0]
    assert endpoint == "https://push.example/sub-1"
    assert "notification" in payload
    assert "Wieżo Dawidowa" in payload["notification"]["body"]

    # Calling again in the same hour must not send a duplicate notification.
    second = await dispatch_due_reminders(db_session, sender, now_utc=morning_utc)
    assert second.sent_count == 0
    assert len(sender.sent) == 1


async def test_evening_push_skips_devices_that_already_read_today(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-read-1111",
        payload=_make_sub("https://push.example/read"),
    )
    await upsert_subscription(
        db_session,
        device_id="device-unread-22",
        payload=_make_sub("https://push.example/unread"),
    )

    await update_read_status(
        db_session,
        device_id="device-read-1111",
        update=ReadStatusUpdate(read_date=date(2026, 12, 10), is_read=True),
    )

    sender = FakePushSender()
    # 19:00 UTC in December == 20:00 Europe/Warsaw
    evening_utc = datetime(2026, 12, 10, 19, 0, tzinfo=UTC)

    summary = await dispatch_due_reminders(db_session, sender, now_utc=evening_utc)
    assert summary.sent_count == 1
    assert summary.skipped_already_read == 1
    assert [ep for ep, _ in sender.sent] == ["https://push.example/unread"]


async def test_push_skips_wednesday_without_reading_and_deactivates_410_gone(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-gone-1111",
        payload=_make_sub("https://push.example/gone"),
    )

    sender = FakePushSender(fail_status_by_endpoint={"https://push.example/gone": 410})

    # Wednesday 2026-12-09 has no daily reading -> skipped cleanly
    wednesday_morning = datetime(2026, 12, 9, 7, 0, tzinfo=UTC)
    wed_summary = await dispatch_due_reminders(db_session, sender, now_utc=wednesday_morning)
    assert wed_summary.skipped_no_reading == 1
    assert wed_summary.sent_count == 0

    # Thursday 2026-12-10 triggers delivery -> 410 Gone -> subscription deactivated
    thursday_morning = datetime(2026, 12, 10, 7, 0, tzinfo=UTC)
    thu_summary = await dispatch_due_reminders(db_session, sender, now_utc=thursday_morning)
    assert thu_summary.deactivated_count == 1
    assert thu_summary.sent_count == 0

    row = await db_session.get(PushSubscriptionRow, "device-gone-1111")
    assert row is not None
    assert row.is_active is False


async def test_upsert_replaces_stale_device_id_sharing_same_endpoint(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="old-device-1111",
        payload=_make_sub("https://push.example/same-browser"),
    )
    info = await upsert_subscription(
        db_session,
        device_id="new-device-2222",
        payload=_make_sub("https://push.example/same-browser", morning=9),
    )

    assert info.device_id == "new-device-2222"
    assert info.morning_hour == 9
    assert await db_session.get(PushSubscriptionRow, "old-device-1111") is None


async def test_custom_afternoon_hour_14_triggers_reminder(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-afternoon-14",
        payload=_make_sub("https://push.example/afternoon", morning=14, evening=None),
    )

    sender = FakePushSender()
    # 13:00 UTC in December == 14:00 Europe/Warsaw (CET)
    afternoon_utc = datetime(2026, 12, 10, 13, 5, tzinfo=UTC)

    summary = await dispatch_due_reminders(db_session, sender, now_utc=afternoon_utc)
    assert summary.sent_count == 1
    assert [ep for ep, _ in sender.sent] == ["https://push.example/afternoon"]


async def test_angelus_push_fires_on_wednesday_and_skips_when_already_prayed(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-angelus-1",
        payload=_make_sub("https://push.example/angelus-1", morning=14, evening=None, angelus=12),
    )
    await upsert_subscription(
        db_session,
        device_id="device-angelus-done",
        payload=_make_sub(
            "https://push.example/angelus-done",
            morning=14,
            evening=None,
            angelus=12,
        ),
    )
    await update_read_status(
        db_session,
        device_id="device-angelus-done",
        update=ReadStatusUpdate(read_date=date(2026, 12, 9), is_read=True, kind="angelus"),
    )

    sender = FakePushSender()
    # Wednesday 2026-12-09 11:00 UTC == 12:00 Europe/Warsaw (no daily reading, but Angelus fires!)
    wednesday_noon = datetime(2026, 12, 9, 11, 0, tzinfo=UTC)

    first = await dispatch_due_reminders(db_session, sender, now_utc=wednesday_noon)
    assert first.sent_count == 1
    assert first.angelus_sent_count == 1
    assert first.skipped_already_read == 1
    assert len(sender.sent) == 1
    endpoint, payload = sender.sent[0]
    assert endpoint == "https://push.example/angelus-1"
    assert payload["notification"]["data"]["onActionClick"]["default"]["url"] == "/aniol-panski"

    # Deduplicated on second run in the same hour
    second = await dispatch_due_reminders(db_session, sender, now_utc=wednesday_noon)
    assert second.sent_count == 0
    assert second.angelus_sent_count == 0


def test_generate_vapid_keys_are_accepted_by_pywebpush() -> None:
    import base64

    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from py_vapid import Vapid

    from miriam_backend.cli import generate_vapid_keys

    public_key, private_key = generate_vapid_keys()
    vapid = Vapid.from_string(private_key)
    derived_pub = base64.urlsafe_b64encode(
        vapid.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    ).rstrip(b"=").decode("ascii")

    assert derived_pub == public_key
