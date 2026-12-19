"""Anonymous Web Push subscription management and smart reminder dispatch."""

import asyncio
import json
import logging
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal, Protocol
from urllib.parse import urlparse
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pywebpush import WebPushException, webpush
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from miriam_backend.db.models import CustomPushReminderRow, DailyReadingRow, PushSubscriptionRow
from miriam_backend.services.monthly_prayer_service import get_current_monthly_prayer

logger = logging.getLogger(__name__)

ReminderSlot = Literal["morning", "evening", "snooze"]
ReadStatusKind = Literal["reading", "angelus", "monthly_prayer"]
TestPushStatus = Literal["sent", "not_found", "deactivated"]
MAX_CUSTOM_REMINDERS_PER_DEVICE = 5

# Keep Web Push queued up to 4 hours if the phone is offline or in Android Doze mode,
# and mark Urgency=high so FCM/APNs delivers immediately instead of deferring/dropping.
DEFAULT_PUSH_TTL_SECONDS = 4 * 60 * 60
DEFAULT_PUSH_HEADERS: dict[str, str] = {"Urgency": "high"}


class PushDeliveryError(RuntimeError):
    """Raised when delivering a Web Push message fails."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class SnoozeUnavailableError(ValueError):
    """Raised when a snooze would cross midnight into the next day."""


class CustomReminderLimitError(ValueError):
    """Raised when a device reaches the maximum allowed number of custom reminders."""


class PushSender(Protocol):
    """Injectable transport abstraction for Web Push delivery (DI-friendly for tests)."""

    async def send(
        self,
        *,
        endpoint: str,
        p256dh: str,
        auth: str,
        payload: dict[str, Any],
    ) -> None:
        """Deliver a JSON payload to a Web Push subscription endpoint."""


class PyWebPushSender:
    """Async wrapper around synchronous `pywebpush.webpush` using a worker thread."""

    def __init__(self, *, vapid_private_key: str, vapid_subject: str) -> None:
        self._vapid_private_key = vapid_private_key
        self._vapid_subject = vapid_subject

    async def send(
        self,
        *,
        endpoint: str,
        p256dh: str,
        auth: str,
        payload: dict[str, Any],
    ) -> None:
        subscription_info = {
            "endpoint": endpoint,
            "keys": {"p256dh": p256dh, "auth": auth},
        }
        vapid_claims = {"sub": self._vapid_subject}
        serialized = json.dumps(payload, ensure_ascii=False)

        def _send_sync() -> int | None:
            try:
                response = webpush(
                    subscription_info=subscription_info,
                    data=serialized,
                    vapid_private_key=self._vapid_private_key,
                    vapid_claims=vapid_claims,
                    ttl=DEFAULT_PUSH_TTL_SECONDS,
                    headers=DEFAULT_PUSH_HEADERS,
                    timeout=10,
                )
            except WebPushException as exc:
                status_code = exc.response.status_code if exc.response is not None else None
                raise PushDeliveryError(str(exc), status_code=status_code) from exc
            return getattr(response, "status_code", None)

        status_code = await asyncio.to_thread(_send_sync)
        logger.info(
            "Web Push delivered to push_host=%s status=%s",
            urlparse(endpoint).netloc or "unknown",
            status_code,
        )


class PushSubscriptionKeys(BaseModel):
    """Browser PushSubscription encryption keys."""

    model_config = ConfigDict(frozen=True)

    p256dh: str = Field(min_length=1)
    auth: str = Field(min_length=1)


class PushSubscriptionUpsert(BaseModel):
    """Request payload for creating or updating an anonymous device push subscription."""

    model_config = ConfigDict(frozen=True)

    endpoint: str = Field(min_length=1)
    keys: PushSubscriptionKeys
    morning_hour: int | None = Field(default=8, ge=0, le=23)
    evening_hour: int | None = Field(default=20, ge=0, le=23)
    angelus_hour: int | None = Field(default=12, ge=0, le=23)
    monthly_prayer_hour: int | None = Field(default=None, ge=0, le=23)
    timezone: str = Field(default="Europe/Warsaw", min_length=1, max_length=64)

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"Unknown IANA timezone: {value!r}") from exc
        return value


class PushSubscriptionInfo(BaseModel):
    """Public response summarizing a device's reminder preferences."""

    model_config = ConfigDict(frozen=True)

    device_id: str
    morning_hour: int | None
    evening_hour: int | None
    angelus_hour: int | None
    monthly_prayer_hour: int | None = None
    timezone: str
    last_read_date: date | None
    last_angelus_date: date | None
    last_monthly_prayer_date: date | None = None
    snooze_date: date | None = None
    snooze_hour: int | None = None
    angelus_snooze_date: date | None = None
    angelus_snooze_hour: int | None = None
    monthly_prayer_snooze_date: date | None = None
    monthly_prayer_snooze_hour: int | None = None
    is_active: bool


class SnoozeRequest(BaseModel):
    """Request payload for a one-time reading or Angelus reminder snooze."""

    model_config = ConfigDict(frozen=True)

    hours: int = Field(default=1, ge=1, le=6)
    kind: ReadStatusKind = "reading"


class SnoozeResponse(BaseModel):
    """Response confirming the one-time snoozed reminder target date and hour."""

    model_config = ConfigDict(frozen=True)

    snooze_date: date
    snooze_hour: int
    kind: ReadStatusKind = "reading"


class ReadStatusUpdate(BaseModel):
    """Anonymous signal indicating whether today's reading or Angelus was completed on a device."""

    model_config = ConfigDict(frozen=True)

    read_date: date
    is_read: bool = True
    kind: ReadStatusKind = "reading"


class CustomReminderCreate(BaseModel):
    """Request payload for creating an optional daily custom prayer reminder."""

    model_config = ConfigDict(frozen=True)

    label: str = Field(min_length=1, max_length=60)
    hour: int = Field(ge=0, le=23)

    @field_validator("label")
    @classmethod
    def normalize_label(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Nazwa przypomnienia nie może być pusta.")
        return cleaned


class CustomReminderUpdate(BaseModel):
    """Partial update payload for a custom prayer reminder."""

    model_config = ConfigDict(frozen=True)

    label: str | None = Field(default=None, min_length=1, max_length=60)
    hour: int | None = Field(default=None, ge=0, le=23)

    @field_validator("label")
    @classmethod
    def normalize_label(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("Nazwa przypomnienia nie może być pusta.")
        return cleaned


class CustomReminderInfo(BaseModel):
    """Public representation of a user-defined daily prayer reminder."""

    model_config = ConfigDict(frozen=True)

    id: int
    label: str
    hour: int


class PushDispatchSummary(BaseModel):
    """Metrics returned by a reminder dispatch pass."""

    model_config = ConfigDict(frozen=True)

    checked_subscriptions: int
    sent_count: int
    angelus_sent_count: int = 0
    monthly_prayer_sent_count: int = 0
    custom_sent_count: int = 0
    skipped_already_read: int
    skipped_no_reading: int
    deactivated_count: int
    failed_count: int


def _row_to_info(row: PushSubscriptionRow) -> PushSubscriptionInfo:
    return PushSubscriptionInfo(
        device_id=row.device_id,
        morning_hour=row.morning_hour,
        evening_hour=row.evening_hour,
        angelus_hour=row.angelus_hour,
        monthly_prayer_hour=row.monthly_prayer_hour,
        timezone=row.timezone,
        last_read_date=row.last_read_date,
        last_angelus_date=row.last_angelus_date,
        last_monthly_prayer_date=row.last_monthly_prayer_date,
        snooze_date=row.snooze_date,
        snooze_hour=row.snooze_hour,
        angelus_snooze_date=row.angelus_snooze_date,
        angelus_snooze_hour=row.angelus_snooze_hour,
        monthly_prayer_snooze_date=row.monthly_prayer_snooze_date,
        monthly_prayer_snooze_hour=row.monthly_prayer_snooze_hour,
        is_active=row.is_active,
    )


async def upsert_subscription(
    session: AsyncSession,
    *,
    device_id: str,
    payload: PushSubscriptionUpsert,
) -> PushSubscriptionInfo:
    """Create or update a browser's anonymous Web Push subscription."""
    existing_by_endpoint = await session.scalar(
        select(PushSubscriptionRow).where(
            PushSubscriptionRow.endpoint == payload.endpoint,
            PushSubscriptionRow.device_id != device_id,
        )
    )
    if existing_by_endpoint is not None:
        await session.execute(
            delete(CustomPushReminderRow).where(
                CustomPushReminderRow.device_id == existing_by_endpoint.device_id
            )
        )
        await session.delete(existing_by_endpoint)
        await session.flush()

    row = await session.get(PushSubscriptionRow, device_id)
    now = datetime.now(UTC)
    if row is None:
        row = PushSubscriptionRow(
            device_id=device_id,
            endpoint=payload.endpoint,
            p256dh=payload.keys.p256dh,
            auth=payload.keys.auth,
            morning_hour=payload.morning_hour,
            evening_hour=payload.evening_hour,
            angelus_hour=payload.angelus_hour,
            monthly_prayer_hour=payload.monthly_prayer_hour,
            timezone=payload.timezone,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        session.add(row)
    else:
        morning_changed = row.morning_hour != payload.morning_hour
        evening_changed = row.evening_hour != payload.evening_hour
        angelus_changed = row.angelus_hour != payload.angelus_hour
        monthly_hour_provided = "monthly_prayer_hour" in payload.model_fields_set
        monthly_changed = (
            monthly_hour_provided and row.monthly_prayer_hour != payload.monthly_prayer_hour
        )

        row.endpoint = payload.endpoint
        row.p256dh = payload.keys.p256dh
        row.auth = payload.keys.auth
        row.morning_hour = payload.morning_hour
        row.evening_hour = payload.evening_hour
        row.angelus_hour = payload.angelus_hour
        if monthly_hour_provided:
            row.monthly_prayer_hour = payload.monthly_prayer_hour
        row.timezone = payload.timezone
        row.is_active = True
        row.updated_at = now

        if (morning_changed and row.last_notified_slot == "morning") or (
            evening_changed and row.last_notified_slot == "evening"
        ):
            row.last_notified_date = None
            row.last_notified_slot = None
        if angelus_changed:
            row.last_angelus_notified_date = None
        if monthly_changed:
            row.last_monthly_prayer_notified_date = None

    await session.commit()
    return _row_to_info(row)


async def get_subscription(
    session: AsyncSession,
    *,
    device_id: str,
) -> PushSubscriptionInfo | None:
    """Return a device's push subscription metadata, or None if not found."""
    row = await session.get(PushSubscriptionRow, device_id)
    if row is None:
        return None
    return _row_to_info(row)


async def delete_subscription(session: AsyncSession, *, device_id: str) -> bool:
    """Delete a device's push subscription. Returns True if a row was removed."""
    row = await session.get(PushSubscriptionRow, device_id)
    if row is None:
        return False
    await session.execute(
        delete(CustomPushReminderRow).where(CustomPushReminderRow.device_id == device_id)
    )
    await session.delete(row)
    await session.commit()
    return True


def _custom_row_to_info(row: CustomPushReminderRow) -> CustomReminderInfo:
    return CustomReminderInfo(id=row.id, label=row.label, hour=row.hour)


async def list_custom_reminders(
    session: AsyncSession,
    *,
    device_id: str,
) -> list[CustomReminderInfo]:
    """List optional user-defined daily reminders for a device."""
    rows = (
        await session.scalars(
            select(CustomPushReminderRow)
            .where(CustomPushReminderRow.device_id == device_id)
            .order_by(CustomPushReminderRow.hour, CustomPushReminderRow.id)
        )
    ).all()
    return [_custom_row_to_info(row) for row in rows]


async def create_custom_reminder(
    session: AsyncSession,
    *,
    device_id: str,
    payload: CustomReminderCreate,
) -> CustomReminderInfo | None:
    """Create an optional custom reminder for an active push subscription."""
    sub = await session.get(PushSubscriptionRow, device_id)
    if sub is None or not sub.is_active:
        return None

    existing_count = await session.scalar(
        select(func.count())
        .select_from(CustomPushReminderRow)
        .where(CustomPushReminderRow.device_id == device_id)
    )
    if (existing_count or 0) >= MAX_CUSTOM_REMINDERS_PER_DEVICE:
        raise CustomReminderLimitError(
            f"Możesz dodać maksymalnie {MAX_CUSTOM_REMINDERS_PER_DEVICE} własnych przypomnień."
        )

    now = datetime.now(UTC)
    row = CustomPushReminderRow(
        device_id=device_id,
        label=payload.label,
        hour=payload.hour,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    return _custom_row_to_info(row)


async def update_custom_reminder(
    session: AsyncSession,
    *,
    device_id: str,
    reminder_id: int,
    payload: CustomReminderUpdate,
) -> CustomReminderInfo | None:
    """Update label or hour of a custom reminder (resets same-day dedup when hour changes)."""
    row = await session.scalar(
        select(CustomPushReminderRow).where(
            CustomPushReminderRow.id == reminder_id,
            CustomPushReminderRow.device_id == device_id,
        )
    )
    if row is None:
        return None

    if payload.label is not None:
        row.label = payload.label
    if payload.hour is not None and payload.hour != row.hour:
        row.hour = payload.hour
        row.last_notified_date = None
    row.updated_at = datetime.now(UTC)

    await session.commit()
    return _custom_row_to_info(row)


async def delete_custom_reminder(
    session: AsyncSession,
    *,
    device_id: str,
    reminder_id: int,
) -> bool:
    """Delete a custom reminder belonging to `device_id`. Returns True if removed."""
    row = await session.scalar(
        select(CustomPushReminderRow).where(
            CustomPushReminderRow.id == reminder_id,
            CustomPushReminderRow.device_id == device_id,
        )
    )
    if row is None:
        return False
    await session.delete(row)
    await session.commit()
    return True


async def update_read_status(
    session: AsyncSession,
    *,
    device_id: str,
    update: ReadStatusUpdate,
) -> PushSubscriptionInfo | None:
    """Update `last_read_date` for a device so evening reminders know when to stay quiet."""
    row = await session.get(PushSubscriptionRow, device_id)
    if row is None:
        return None

    if update.kind == "angelus":
        if update.is_read:
            if row.last_angelus_date is None or update.read_date >= row.last_angelus_date:
                row.last_angelus_date = update.read_date
            if row.angelus_snooze_date == update.read_date:
                row.angelus_snooze_date = None
                row.angelus_snooze_hour = None
        elif row.last_angelus_date == update.read_date:
            row.last_angelus_date = None
    elif update.kind == "monthly_prayer":
        if update.is_read:
            if (
                row.last_monthly_prayer_date is None
                or update.read_date >= row.last_monthly_prayer_date
            ):
                row.last_monthly_prayer_date = update.read_date
            if row.monthly_prayer_snooze_date == update.read_date:
                row.monthly_prayer_snooze_date = None
                row.monthly_prayer_snooze_hour = None
        elif row.last_monthly_prayer_date == update.read_date:
            row.last_monthly_prayer_date = None
    else:
        if update.is_read:
            if row.last_read_date is None or update.read_date >= row.last_read_date:
                row.last_read_date = update.read_date
            if row.snooze_date == update.read_date:
                row.snooze_date = None
                row.snooze_hour = None
        elif row.last_read_date == update.read_date:
            row.last_read_date = None

    row.updated_at = datetime.now(UTC)
    await session.commit()
    return _row_to_info(row)


async def snooze_reminder(
    session: AsyncSession,
    *,
    device_id: str,
    hours: int = 1,
    kind: ReadStatusKind = "reading",
    now_utc: datetime | None = None,
) -> SnoozeResponse | None:
    """Schedule a one-time reading or Angelus reminder `hours` later."""
    row = await session.get(PushSubscriptionRow, device_id)
    if row is None or not row.is_active:
        return None

    current_utc = now_utc or datetime.now(UTC)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=UTC)

    try:
        tz = ZoneInfo(row.timezone)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("Europe/Warsaw")

    local_now = current_utc.astimezone(tz)
    target_local = local_now + timedelta(hours=hours)
    if target_local.date() != local_now.date():
        raise SnoozeUnavailableError(
            "Nie można ustawić drzemki po godzinie 23:00 (następna godzina wypada już po północy)."
        )

    if kind == "angelus":
        row.angelus_snooze_date = target_local.date()
        row.angelus_snooze_hour = target_local.hour
    elif kind == "monthly_prayer":
        row.monthly_prayer_snooze_date = target_local.date()
        row.monthly_prayer_snooze_hour = target_local.hour
    else:
        row.snooze_date = target_local.date()
        row.snooze_hour = target_local.hour
        if row.last_notified_slot == "snooze":
            row.last_notified_date = None
            row.last_notified_slot = None
    row.updated_at = current_utc

    await session.commit()
    return SnoozeResponse(
        snooze_date=target_local.date(),
        snooze_hour=target_local.hour,
        kind=kind,
    )


def _build_ngsw_notification_payload(
    *,
    slot: ReminderSlot,
    reading: DailyReadingRow,
) -> dict[str, Any]:
    """Build a Web Push payload formatted for Angular's `ngsw-worker.js`."""
    if slot == "morning":
        title = "Biuletyn Miriam — czytanie na dziś"
        body = f"{reading.title} (10–15 min formacji)"
    elif slot == "snooze":
        title = "Przypomnienie — dzisiejsze czytanie"
        body = f"Wracamy do dzisiejszego wpisu: „{reading.title}”."
    else:
        title = "Przypomnienie — dzisiejsze czytanie"
        body = f"Czeka jeszcze dzisiejszy wpis: „{reading.title}”."

    return {
        "notification": {
            "title": title,
            "body": body,
            "icon": "/icons/icon-192x192.png",
            "badge": "/icons/icon-96x96.png",
            "tag": f"miriam-reading-{reading.reading_date.isoformat()}-{slot}",
            "renotify": True,
            "actions": [{"action": "snooze", "title": "Za godzinę"}],
            "data": {
                "date": reading.reading_date.isoformat(),
                "onActionClick": {
                    "default": {
                        "operation": "navigateLastFocusedOrOpen",
                        "url": "/",
                    },
                    "snooze": {
                        "operation": "navigateLastFocusedOrOpen",
                        "url": "/?snooze=1",
                    },
                },
            },
        }
    }


def _build_angelus_notification_payload(
    local_date: date,
    *,
    is_snooze: bool = False,
) -> dict[str, Any]:
    """Build a Web Push payload for the daily Angelus prayer opening `/aniol-panski`."""
    body = (
        "Wracamy do modlitwy Anioł Pański za wspólnotę — kliknij, aby otworzyć treść."
        if is_snooze
        else "Chwila modlitwy w intencji wspólnoty — kliknij, aby otworzyć treść."
    )
    suffix = "snooze" if is_snooze else "daily"
    return {
        "notification": {
            "title": "Anioł Pański za Wspólnotę Miriam",
            "body": body,
            "icon": "/icons/icon-192x192.png",
            "badge": "/icons/icon-96x96.png",
            "tag": f"miriam-angelus-{local_date.isoformat()}-{suffix}",
            "renotify": True,
            "actions": [{"action": "snooze", "title": "Za godzinę"}],
            "data": {
                "date": local_date.isoformat(),
                "kind": "angelus",
                "onActionClick": {
                    "default": {
                        "operation": "navigateLastFocusedOrOpen",
                        "url": "/aniol-panski",
                    },
                    "snooze": {
                        "operation": "navigateLastFocusedOrOpen",
                        "url": "/aniol-panski?snooze=1",
                    },
                },
            },
        }
    }


def _build_monthly_prayer_notification_payload(
    local_date: date,
    *,
    prayer_title: str,
    is_snooze: bool = False,
) -> dict[str, Any]:
    """Build a Web Push payload for the monthly prayer opening `/diakonia-modlitewna`."""
    body = (
        f"Wracamy do modlitwy miesiąca: „{prayer_title}”."
        if is_snooze
        else f"Modlitwa miesiąca: „{prayer_title}” — kliknij, aby otworzyć treść."
    )
    suffix = "snooze" if is_snooze else "daily"
    return {
        "notification": {
            "title": "Diakonia modlitewna — modlitwa miesiąca",
            "body": body,
            "icon": "/icons/icon-192x192.png",
            "badge": "/icons/icon-96x96.png",
            "tag": f"miriam-monthly-prayer-{local_date.isoformat()}-{suffix}",
            "renotify": True,
            "actions": [{"action": "snooze", "title": "Za godzinę"}],
            "data": {
                "date": local_date.isoformat(),
                "kind": "monthly_prayer",
                "onActionClick": {
                    "default": {
                        "operation": "navigateLastFocusedOrOpen",
                        "url": "/diakonia-modlitewna",
                    },
                    "snooze": {
                        "operation": "navigateLastFocusedOrOpen",
                        "url": "/diakonia-modlitewna?snooze=1",
                    },
                },
            },
        }
    }


def _build_custom_reminder_notification_payload(
    local_date: date,
    *,
    reminder_id: int,
    label: str,
) -> dict[str, Any]:
    """Build a Web Push payload for a custom prayer reminder opening `/diakonia-modlitewna`."""
    return {
        "notification": {
            "title": "Przypomnienie modlitewne",
            "body": f"Czas na modlitwę: {label}.",
            "icon": "/icons/icon-192x192.png",
            "badge": "/icons/icon-96x96.png",
            "tag": f"miriam-custom-{reminder_id}-{local_date.isoformat()}",
            "renotify": True,
            "data": {
                "date": local_date.isoformat(),
                "kind": "custom",
                "reminder_id": reminder_id,
                "onActionClick": {
                    "default": {
                        "operation": "navigateLastFocusedOrOpen",
                        "url": "/diakonia-modlitewna",
                    },
                },
            },
        }
    }


def _match_reminder_slot(
    sub: PushSubscriptionRow,
    local_date: date,
    local_hour: int,
) -> ReminderSlot | None:
    if sub.snooze_date == local_date and sub.snooze_hour == local_hour:
        return "snooze"
    if sub.morning_hour is not None and sub.morning_hour == local_hour:
        return "morning"
    if sub.evening_hour is not None and sub.evening_hour == local_hour:
        return "evening"
    return None


async def dispatch_due_reminders(
    session: AsyncSession,
    sender: PushSender,
    *,
    now_utc: datetime | None = None,
) -> PushDispatchSummary:
    """Send Web Push reminders (bulletin readings & daily Angelus) due at `now_utc`."""
    current_utc = now_utc or datetime.now(UTC)
    if current_utc.tzinfo is None:
        current_utc = current_utc.replace(tzinfo=UTC)

    subs = (
        await session.scalars(
            select(PushSubscriptionRow).where(PushSubscriptionRow.is_active.is_(True))
        )
    ).all()

    custom_by_device: dict[str, list[CustomPushReminderRow]] = {}
    if subs:
        active_device_ids = [sub.device_id for sub in subs]
        custom_rows = (
            await session.scalars(
                select(CustomPushReminderRow)
                .where(CustomPushReminderRow.device_id.in_(active_device_ids))
                .order_by(CustomPushReminderRow.id)
            )
        ).all()
        for custom_row in custom_rows:
            custom_by_device.setdefault(custom_row.device_id, []).append(custom_row)

    reading_cache: dict[date, DailyReadingRow | None] = {}
    monthly_prayer_title_cache: str | None = None
    sent_count = 0
    angelus_sent_count = 0
    monthly_prayer_sent_count = 0
    custom_sent_count = 0
    skipped_already_read = 0
    skipped_no_reading = 0
    deactivated_count = 0
    failed_count = 0

    for sub in subs:
        try:
            tz = ZoneInfo(sub.timezone)
        except ZoneInfoNotFoundError:
            tz = ZoneInfo("Europe/Warsaw")

        local_now = current_utc.astimezone(tz)
        local_date = local_now.date()

        # 1) Daily formation reading reminder (only on days with a bulletin reading)
        slot = _match_reminder_slot(sub, local_date, local_now.hour)
        if slot is not None and not (
            sub.last_notified_date == local_date and sub.last_notified_slot == slot
        ):
            if sub.last_read_date == local_date:
                if slot == "snooze":
                    sub.snooze_date = None
                    sub.snooze_hour = None
                skipped_already_read += 1
            else:
                if local_date not in reading_cache:
                    reading_cache[local_date] = await session.scalar(
                        select(DailyReadingRow).where(DailyReadingRow.reading_date == local_date)
                    )
                reading = reading_cache[local_date]
                if reading is None:
                    if slot == "snooze":
                        sub.snooze_date = None
                        sub.snooze_hour = None
                    skipped_no_reading += 1
                else:
                    payload = _build_ngsw_notification_payload(slot=slot, reading=reading)
                    try:
                        await sender.send(
                            endpoint=sub.endpoint,
                            p256dh=sub.p256dh,
                            auth=sub.auth,
                            payload=payload,
                        )
                    except PushDeliveryError as exc:
                        logger.warning(
                            "Web Push reading delivery failed for device=%s status=%s: %s",
                            sub.device_id,
                            exc.status_code,
                            exc,
                        )
                        if exc.status_code in (404, 410):
                            sub.is_active = False
                            sub.updated_at = current_utc
                            deactivated_count += 1
                            continue
                        failed_count += 1
                    else:
                        sub.last_notified_date = local_date
                        sub.last_notified_slot = slot
                        if slot == "snooze":
                            sub.snooze_date = None
                            sub.snooze_hour = None
                        sub.updated_at = current_utc
                        sent_count += 1

        # 2) Daily Angelus prayer reminder (every day, including Wednesdays)
        angelus_snooze_due = (
            sub.angelus_snooze_date == local_date and sub.angelus_snooze_hour == local_now.hour
        )
        angelus_regular_due = (
            sub.angelus_hour is not None
            and sub.angelus_hour == local_now.hour
            and sub.last_angelus_notified_date != local_date
        )
        if sub.is_active and (angelus_snooze_due or angelus_regular_due):
            if sub.last_angelus_date == local_date:
                if angelus_snooze_due:
                    sub.angelus_snooze_date = None
                    sub.angelus_snooze_hour = None
                skipped_already_read += 1
            else:
                angelus_payload = _build_angelus_notification_payload(
                    local_date,
                    is_snooze=angelus_snooze_due,
                )
                try:
                    await sender.send(
                        endpoint=sub.endpoint,
                        p256dh=sub.p256dh,
                        auth=sub.auth,
                        payload=angelus_payload,
                    )
                except PushDeliveryError as exc:
                    logger.warning(
                        "Web Push Angelus delivery failed for device=%s status=%s: %s",
                        sub.device_id,
                        exc.status_code,
                        exc,
                    )
                    if exc.status_code in (404, 410):
                        sub.is_active = False
                        sub.updated_at = current_utc
                        deactivated_count += 1
                    else:
                        failed_count += 1
                else:
                    sub.last_angelus_notified_date = local_date
                    if angelus_snooze_due:
                        sub.angelus_snooze_date = None
                        sub.angelus_snooze_hour = None
                    sub.updated_at = current_utc
                    sent_count += 1
                    angelus_sent_count += 1

        # 3) Optional monthly prayer ministry reminder (only for opted-in devices)
        monthly_snooze_due = (
            sub.monthly_prayer_snooze_date == local_date
            and sub.monthly_prayer_snooze_hour == local_now.hour
        )
        monthly_regular_due = (
            sub.monthly_prayer_hour is not None
            and sub.monthly_prayer_hour == local_now.hour
            and sub.last_monthly_prayer_notified_date != local_date
        )
        if sub.is_active and (monthly_snooze_due or monthly_regular_due):
            if sub.last_monthly_prayer_date == local_date:
                if monthly_snooze_due:
                    sub.monthly_prayer_snooze_date = None
                    sub.monthly_prayer_snooze_hour = None
                skipped_already_read += 1
            else:
                if monthly_prayer_title_cache is None:
                    monthly_prayer = await get_current_monthly_prayer(session)
                    monthly_prayer_title_cache = monthly_prayer.title
                monthly_payload = _build_monthly_prayer_notification_payload(
                    local_date,
                    prayer_title=monthly_prayer_title_cache,
                    is_snooze=monthly_snooze_due,
                )
                try:
                    await sender.send(
                        endpoint=sub.endpoint,
                        p256dh=sub.p256dh,
                        auth=sub.auth,
                        payload=monthly_payload,
                    )
                except PushDeliveryError as exc:
                    logger.warning(
                        "Web Push monthly prayer delivery failed for device=%s status=%s: %s",
                        sub.device_id,
                        exc.status_code,
                        exc,
                    )
                    if exc.status_code in (404, 410):
                        sub.is_active = False
                        sub.updated_at = current_utc
                        deactivated_count += 1
                    else:
                        failed_count += 1
                else:
                    sub.last_monthly_prayer_notified_date = local_date
                    if monthly_snooze_due:
                        sub.monthly_prayer_snooze_date = None
                        sub.monthly_prayer_snooze_hour = None
                    sub.updated_at = current_utc
                    sent_count += 1
                    monthly_prayer_sent_count += 1

        # 4) Optional user-defined custom prayer reminders (e.g., Rosary decade, Loreto Litany)
        for custom in custom_by_device.get(sub.device_id, ()):
            if not sub.is_active:
                break
            if custom.hour != local_now.hour or custom.last_notified_date == local_date:
                continue
            custom_payload = _build_custom_reminder_notification_payload(
                local_date,
                reminder_id=custom.id,
                label=custom.label,
            )
            try:
                await sender.send(
                    endpoint=sub.endpoint,
                    p256dh=sub.p256dh,
                    auth=sub.auth,
                    payload=custom_payload,
                )
            except PushDeliveryError as exc:
                logger.warning(
                    "Web Push custom reminder delivery failed for device=%s id=%d status=%s: %s",
                    sub.device_id,
                    custom.id,
                    exc.status_code,
                    exc,
                )
                if exc.status_code in (404, 410):
                    sub.is_active = False
                    sub.updated_at = current_utc
                    deactivated_count += 1
                    break
                failed_count += 1
            else:
                custom.last_notified_date = local_date
                custom.updated_at = current_utc
                sent_count += 1
                custom_sent_count += 1

    await session.commit()
    summary = PushDispatchSummary(
        checked_subscriptions=len(subs),
        sent_count=sent_count,
        angelus_sent_count=angelus_sent_count,
        monthly_prayer_sent_count=monthly_prayer_sent_count,
        custom_sent_count=custom_sent_count,
        skipped_already_read=skipped_already_read,
        skipped_no_reading=skipped_no_reading,
        deactivated_count=deactivated_count,
        failed_count=failed_count,
    )
    logger.info(
        "Web Push dispatch complete: checked=%d sent=%d angelus=%d monthly_prayer=%d "
        "custom=%d skipped_read=%d skipped_no_reading=%d deactivated=%d failed=%d",
        summary.checked_subscriptions,
        summary.sent_count,
        summary.angelus_sent_count,
        summary.monthly_prayer_sent_count,
        summary.custom_sent_count,
        summary.skipped_already_read,
        summary.skipped_no_reading,
        summary.deactivated_count,
        summary.failed_count,
    )
    return summary


async def send_test_notification(
    session: AsyncSession,
    sender: PushSender,
    *,
    device_id: str,
) -> TestPushStatus:
    """Send an immediate test Web Push notification to a single subscribed device."""
    row = await session.get(PushSubscriptionRow, device_id)
    if row is None or not row.is_active:
        return "not_found"

    payload: dict[str, Any] = {
        "notification": {
            "title": "Biuletyn Miriam — test powiadomień",
            "body": "Powiadomienia działają poprawnie! Kliknij, aby otworzyć aplikację.",
            "icon": "/icons/icon-192x192.png",
            "badge": "/icons/icon-96x96.png",
            "tag": "miriam-test-notification",
            "renotify": True,
            "data": {
                "kind": "test",
                "onActionClick": {
                    "default": {
                        "operation": "navigateLastFocusedOrOpen",
                        "url": "/",
                    }
                },
            },
        }
    }

    try:
        await sender.send(
            endpoint=row.endpoint,
            p256dh=row.p256dh,
            auth=row.auth,
            payload=payload,
        )
    except PushDeliveryError as exc:
        logger.warning(
            "Test Web Push delivery failed for device=%s status=%s: %s",
            device_id,
            exc.status_code,
            exc,
        )
        if exc.status_code in (404, 410):
            row.is_active = False
            row.updated_at = datetime.now(UTC)
            await session.commit()
            return "deactivated"
        raise

    return "sent"
