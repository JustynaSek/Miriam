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
    DEFAULT_PUSH_TTL_SECONDS,
    MAX_CUSTOM_REMINDERS_PER_DEVICE,
    CustomReminderCreate,
    CustomReminderLimitError,
    CustomReminderUpdate,
    PushDeliveryError,
    PushSubscriptionKeys,
    PushSubscriptionUpsert,
    PyWebPushSender,
    ReadStatusUpdate,
    SnoozeUnavailableError,
    create_custom_reminder,
    delete_custom_reminder,
    delete_subscription,
    dispatch_due_reminders,
    list_custom_reminders,
    snooze_reminder,
    update_custom_reminder,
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


async def test_rescheduling_hour_same_day_resets_dedup_and_fires_again(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-reschedule",
        payload=_make_sub("https://push.example/resched", morning=11, evening=None, angelus=None),
    )

    sender = FakePushSender()
    # 10:01 UTC == 11:01 Europe/Warsaw -> fires morning slot
    at_11 = datetime(2026, 12, 10, 10, 1, tzinfo=UTC)
    first = await dispatch_due_reminders(db_session, sender, now_utc=at_11)
    assert first.sent_count == 1

    # Re-saving SAME hour 11 must still deduplicate
    await upsert_subscription(
        db_session,
        device_id="device-reschedule",
        payload=_make_sub("https://push.example/resched", morning=11, evening=None, angelus=None),
    )
    same_hour = await dispatch_due_reminders(db_session, sender, now_utc=at_11)
    assert same_hour.sent_count == 0

    # User changes morning hour from 11 -> 12 on the same day -> must fire at 12:01!
    await upsert_subscription(
        db_session,
        device_id="device-reschedule",
        payload=_make_sub("https://push.example/resched", morning=12, evening=None, angelus=None),
    )
    at_12 = datetime(2026, 12, 10, 11, 1, tzinfo=UTC)
    rescheduled = await dispatch_due_reminders(db_session, sender, now_utc=at_12)
    assert rescheduled.sent_count == 1


async def test_one_time_snooze_fires_once_without_changing_regular_hour(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-snooze-1",
        payload=_make_sub("https://push.example/snooze", morning=11, evening=None, angelus=None),
    )

    sender = FakePushSender()
    # 11:01 Warsaw -> regular morning push fires (and includes "Za godzinę" snooze action)
    at_11 = datetime(2026, 12, 10, 10, 1, tzinfo=UTC)
    first = await dispatch_due_reminders(db_session, sender, now_utc=at_11)
    assert first.sent_count == 1
    assert sender.sent[0][1]["notification"]["actions"] == [
        {"action": "snooze", "title": "Za godzinę"}
    ]
    assert sender.sent[0][1]["notification"]["renotify"] is True
    assert sender.sent[0][1]["notification"]["icon"] == "/icons/icon-192x192.png"
    assert sender.sent[0][1]["notification"]["tag"].endswith("-morning")

    # At 11:10 Warsaw user clicks "Przypomnij za godzinę" -> snoozes to 12:00
    snooze = await snooze_reminder(
        db_session,
        device_id="device-snooze-1",
        hours=1,
        now_utc=datetime(2026, 12, 10, 10, 10, tzinfo=UTC),
    )
    assert snooze is not None
    assert snooze.snooze_date == date(2026, 12, 10)
    assert snooze.snooze_hour == 12

    # 12:01 Warsaw -> snoozed push fires and clears one-time snooze
    at_12 = datetime(2026, 12, 10, 11, 1, tzinfo=UTC)
    second = await dispatch_due_reminders(db_session, sender, now_utc=at_12)
    assert second.sent_count == 1

    row = await db_session.get(PushSubscriptionRow, "device-snooze-1")
    assert row is not None
    assert row.morning_hour == 11  # regular schedule preserved!
    assert row.snooze_date is None
    assert row.snooze_hour is None

    # User snoozes a second time at 12:05 -> 13:00, then marks read -> 13:01 skips!
    await snooze_reminder(
        db_session,
        device_id="device-snooze-1",
        hours=1,
        now_utc=datetime(2026, 12, 10, 11, 5, tzinfo=UTC),
    )
    await update_read_status(
        db_session,
        device_id="device-snooze-1",
        update=ReadStatusUpdate(read_date=date(2026, 12, 10), is_read=True),
    )
    at_13 = datetime(2026, 12, 10, 12, 1, tzinfo=UTC)
    third = await dispatch_due_reminders(db_session, sender, now_utc=at_13)
    assert third.sent_count == 0


async def test_pywebpush_sender_sets_nonzero_ttl_and_high_urgency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def _fake_webpush(**kwargs: Any) -> None:
        captured.update(kwargs)

    monkeypatch.setattr("miriam_backend.services.push_service.webpush", _fake_webpush)

    sender = PyWebPushSender(
        vapid_private_key="fake-private-key",
        vapid_subject="mailto:test@example.com",
    )
    await sender.send(
        endpoint="https://fcm.googleapis.com/fcm/send/demo",
        p256dh="p256dh-key",
        auth="auth-secret",
        payload={"notification": {"title": "Test"}},
    )

    assert captured["ttl"] == DEFAULT_PUSH_TTL_SECONDS
    assert captured["ttl"] > 0
    assert captured["headers"] == {"Urgency": "high"}


async def test_snooze_rejects_crossing_midnight_after_23(db_session: AsyncSession) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-late-night",
        payload=_make_sub("https://push.example/late", morning=9, evening=20, angelus=None),
    )

    # 22:15 UTC == 23:15 Europe/Warsaw -> +1h would be 00:15 next day -> rejected!
    late_utc = datetime(2026, 12, 10, 22, 15, tzinfo=UTC)
    with pytest.raises(SnoozeUnavailableError):
        await snooze_reminder(
            db_session,
            device_id="device-late-night",
            hours=1,
            now_utc=late_utc,
        )

    row = await db_session.get(PushSubscriptionRow, "device-late-night")
    assert row is not None
    assert row.snooze_date is None
    assert row.snooze_hour is None


async def test_angelus_one_time_snooze_fires_even_on_wednesday_and_clears_on_done(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-angelus-snooze",
        payload=_make_sub("https://push.example/ang-snz", morning=None, evening=None, angelus=12),
    )

    sender = FakePushSender()
    # Wednesday 2026-12-09 (no bulletin reading!) 12:01 Warsaw -> regular Angelus fires
    wed_12 = datetime(2026, 12, 9, 11, 1, tzinfo=UTC)
    first = await dispatch_due_reminders(db_session, sender, now_utc=wed_12)
    assert first.angelus_sent_count == 1
    assert sender.sent[0][1]["notification"]["actions"] == [
        {"action": "snooze", "title": "Za godzinę"}
    ]
    assert (
        sender.sent[0][1]["notification"]["data"]["onActionClick"]["snooze"]["url"]
        == "/aniol-panski?snooze=1"
    )

    # User snoozes Angelus at 12:10 -> 13:00 (regular angelus_hour=12 must stay untouched)
    snooze = await snooze_reminder(
        db_session,
        device_id="device-angelus-snooze",
        hours=1,
        kind="angelus",
        now_utc=datetime(2026, 12, 9, 11, 10, tzinfo=UTC),
    )
    assert snooze is not None
    assert snooze.kind == "angelus"
    assert snooze.snooze_date == date(2026, 12, 9)
    assert snooze.snooze_hour == 13

    # 13:01 Warsaw -> snoozed Angelus fires and clears one-time snooze
    wed_13 = datetime(2026, 12, 9, 12, 1, tzinfo=UTC)
    second = await dispatch_due_reminders(db_session, sender, now_utc=wed_13)
    assert second.angelus_sent_count == 1

    row = await db_session.get(PushSubscriptionRow, "device-angelus-snooze")
    assert row is not None
    assert row.angelus_hour == 12
    assert row.angelus_snooze_date is None
    assert row.angelus_snooze_hour is None

    # Snooze again at 13:15 -> 14:00, then mark Angelus done -> 14:01 skips!
    await snooze_reminder(
        db_session,
        device_id="device-angelus-snooze",
        hours=1,
        kind="angelus",
        now_utc=datetime(2026, 12, 9, 12, 15, tzinfo=UTC),
    )
    await update_read_status(
        db_session,
        device_id="device-angelus-snooze",
        update=ReadStatusUpdate(read_date=date(2026, 12, 9), is_read=True, kind="angelus"),
    )
    wed_14 = datetime(2026, 12, 9, 13, 1, tzinfo=UTC)
    third = await dispatch_due_reminders(db_session, sender, now_utc=wed_14)
    assert third.angelus_sent_count == 0


async def test_monthly_prayer_opt_in_push_snooze_and_preserves_hour_on_main_upsert(
    db_session: AsyncSession,
) -> None:
    await upsert_subscription(
        db_session,
        device_id="device-prayer-ministry",
        payload=PushSubscriptionUpsert(
            endpoint="https://push.example/monthly",
            keys=PushSubscriptionKeys(p256dh="p256dh-key", auth="auth-secret"),
            morning_hour=8,
            evening_hour=20,
            angelus_hour=12,
            monthly_prayer_hour=15,
            timezone="Europe/Warsaw",
        ),
    )

    # Updating main hours WITHOUT passing monthly_prayer_hour must preserve 15!
    updated = await upsert_subscription(
        db_session,
        device_id="device-prayer-ministry",
        payload=_make_sub("https://push.example/monthly", morning=9, evening=20, angelus=12),
    )
    assert updated.morning_hour == 9
    assert updated.monthly_prayer_hour == 15

    sender = FakePushSender()
    # 15:01 Warsaw -> monthly prayer push fires with /diakonia-modlitewna URL
    at_15 = datetime(2026, 12, 9, 14, 1, tzinfo=UTC)
    first = await dispatch_due_reminders(db_session, sender, now_utc=at_15)
    assert first.monthly_prayer_sent_count == 1
    assert (
        sender.sent[0][1]["notification"]["data"]["onActionClick"]["default"]["url"]
        == "/diakonia-modlitewna"
    )
    assert (
        sender.sent[0][1]["notification"]["data"]["onActionClick"]["snooze"]["url"]
        == "/diakonia-modlitewna?snooze=1"
    )

    # Snooze monthly prayer at 15:10 -> 16:00, then verify 16:01 fires and clears snooze
    snooze = await snooze_reminder(
        db_session,
        device_id="device-prayer-ministry",
        hours=1,
        kind="monthly_prayer",
        now_utc=datetime(2026, 12, 9, 14, 10, tzinfo=UTC),
    )
    assert snooze is not None
    assert snooze.kind == "monthly_prayer"
    assert snooze.snooze_hour == 16

    at_16 = datetime(2026, 12, 9, 15, 1, tzinfo=UTC)
    second = await dispatch_due_reminders(db_session, sender, now_utc=at_16)
    assert second.monthly_prayer_sent_count == 1

    # Snooze again -> mark done -> must skip
    await snooze_reminder(
        db_session,
        device_id="device-prayer-ministry",
        hours=1,
        kind="monthly_prayer",
        now_utc=datetime(2026, 12, 9, 15, 15, tzinfo=UTC),
    )
    await update_read_status(
        db_session,
        device_id="device-prayer-ministry",
        update=ReadStatusUpdate(
            read_date=date(2026, 12, 9),
            is_read=True,
            kind="monthly_prayer",
        ),
    )
    at_17 = datetime(2026, 12, 9, 16, 1, tzinfo=UTC)
    third = await dispatch_due_reminders(db_session, sender, now_utc=at_17)
    assert third.monthly_prayer_sent_count == 0


async def test_custom_reminders_dispatch_reschedule_limit_and_cascade(
    db_session: AsyncSession,
) -> None:
    device_id = "device-custom-prayers"
    await upsert_subscription(
        db_session,
        device_id=device_id,
        payload=_make_sub("https://push.example/custom", morning=None, evening=None, angelus=None),
    )

    rosary = await create_custom_reminder(
        db_session,
        device_id=device_id,
        payload=CustomReminderCreate(label="  Dziesiątek Różańca  ", hour=15),
    )
    assert rosary is not None
    assert rosary.label == "Dziesiątek Różańca"
    assert rosary.hour == 15

    litany = await create_custom_reminder(
        db_session,
        device_id=device_id,
        payload=CustomReminderCreate(label="Litania Loretańska", hour=15),
    )
    assert litany is not None

    sender = FakePushSender()
    # 15:01 Warsaw (14:01 UTC) -> both custom reminders fire with distinct tags
    at_15 = datetime(2026, 12, 19, 14, 1, tzinfo=UTC)
    first = await dispatch_due_reminders(db_session, sender, now_utc=at_15)
    assert first.custom_sent_count == 2
    assert first.sent_count == 2
    tags = {msg["notification"]["tag"] for _, msg in sender.sent}
    assert len(tags) == 2
    assert all(
        msg["notification"]["data"]["onActionClick"]["default"]["url"] == "/diakonia-modlitewna"
        for _, msg in sender.sent
    )
    assert any("Dziesiątek Różańca" in msg["notification"]["body"] for _, msg in sender.sent)

    # Same hour again -> deduplicated
    repeat = await dispatch_due_reminders(db_session, sender, now_utc=at_15)
    assert repeat.custom_sent_count == 0

    # Reschedule Rosary from 15 -> 16 -> fires again at 16:01 same day
    updated = await update_custom_reminder(
        db_session,
        device_id=device_id,
        reminder_id=rosary.id,
        payload=CustomReminderUpdate(hour=16),
    )
    assert updated is not None
    assert updated.hour == 16

    at_16 = datetime(2026, 12, 19, 15, 1, tzinfo=UTC)
    rescheduled = await dispatch_due_reminders(db_session, sender, now_utc=at_16)
    assert rescheduled.custom_sent_count == 1

    # Enforce per-device limit
    for idx in range(MAX_CUSTOM_REMINDERS_PER_DEVICE - 2):
        created = await create_custom_reminder(
            db_session,
            device_id=device_id,
            payload=CustomReminderCreate(label=f"Modlitwa {idx}", hour=10 + idx),
        )
        assert created is not None

    with pytest.raises(CustomReminderLimitError):
        await create_custom_reminder(
            db_session,
            device_id=device_id,
            payload=CustomReminderCreate(label="Za dużo", hour=19),
        )

    assert await delete_custom_reminder(db_session, device_id=device_id, reminder_id=litany.id)
    assert len(await list_custom_reminders(db_session, device_id=device_id)) == (
        MAX_CUSTOM_REMINDERS_PER_DEVICE - 1
    )

    # Deleting subscription removes all child custom reminders cleanly
    assert await delete_subscription(db_session, device_id=device_id)
    assert await list_custom_reminders(db_session, device_id=device_id) == []
