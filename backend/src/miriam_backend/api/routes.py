"""Public PWA endpoints and cron-protected internal endpoints."""

from datetime import date, datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict
from pydantic_ai.models import Model
from sqlalchemy.ext.asyncio import AsyncSession

from miriam_backend.api.deps import (
    get_app_settings,
    get_fetcher,
    get_parser_model,
    get_push_sender,
    get_session,
    verify_sync_api_key,
)
from miriam_backend.config import Settings
from miriam_backend.fetcher import MiriamFetcher
from miriam_backend.models import Bulletin, CalendarEvent, CommunityInfo, NewsPost
from miriam_backend.services.content_service import (
    TodayPayload,
    get_community_info,
    get_current_bulletin,
    get_news_posts,
    get_today_payload,
    get_upcoming_calendar,
)
from miriam_backend.services.monthly_prayer_service import (
    MonthlyPrayerPayload,
    MonthlyPrayerUpsert,
    get_current_monthly_prayer,
    upsert_monthly_prayer,
)
from miriam_backend.services.push_service import (
    CustomReminderCreate,
    CustomReminderInfo,
    CustomReminderLimitError,
    CustomReminderUpdate,
    PushDeliveryError,
    PushDispatchSummary,
    PushSender,
    PushSubscriptionInfo,
    PushSubscriptionUpsert,
    ReadStatusUpdate,
    SnoozeRequest,
    SnoozeResponse,
    SnoozeUnavailableError,
    create_custom_reminder,
    delete_custom_reminder,
    delete_subscription,
    dispatch_due_reminders,
    get_subscription,
    list_custom_reminders,
    send_test_notification,
    snooze_reminder,
    update_custom_reminder,
    update_read_status,
    upsert_subscription,
)
from miriam_backend.services.sync_service import SyncSummary, run_full_sync

WARSAW_TZ = ZoneInfo("Europe/Warsaw")

router = APIRouter(prefix="/api")


class HealthResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: str = "ok"


class VapidPublicKeyResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    public_key: str


class TestPushResponse(BaseModel):
    model_config = ConfigDict(frozen=True)

    status: str = "sent"


def _today_warsaw() -> date:
    return datetime.now(WARSAW_TZ).date()


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health_check() -> HealthResponse:
    """Liveness check endpoint."""
    return HealthResponse(status="ok")


@router.get("/today", response_model=TodayPayload, tags=["content"])
async def read_today(
    session: Annotated[AsyncSession, Depends(get_session)],
    target_date: Annotated[date | None, Query(alias="date")] = None,
) -> TodayPayload:
    """Return the home screen payload for today (or an explicitly requested date)."""
    resolved_date = target_date or _today_warsaw()
    return await get_today_payload(session, target_date=resolved_date)


@router.get("/bulletins/current", response_model=Bulletin, tags=["content"])
async def read_current_bulletin(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Bulletin:
    """Return the latest stored community bulletin with all readings and announcements."""
    bulletin = await get_current_bulletin(session)
    if bulletin is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No bulletin has been synchronized yet.",
        )
    return bulletin


@router.get("/calendar", response_model=list[CalendarEvent], tags=["content"])
async def read_calendar(
    session: Annotated[AsyncSession, Depends(get_session)],
    from_date: date | None = None,
) -> list[CalendarEvent]:
    """Return upcoming community meetings from `from_date` (defaults to today in Warsaw)."""
    resolved_date = from_date or _today_warsaw()
    return await get_upcoming_calendar(session, from_date=resolved_date)


@router.get("/news", response_model=list[NewsPost], tags=["content"])
async def read_news(
    session: Annotated[AsyncSession, Depends(get_session)],
    limit: Annotated[int, Query(ge=1, le=30)] = 10,
) -> list[NewsPost]:
    """Return recent community news articles synced from `miriam.rzeszow.pl/aktualnosci/`."""
    return await get_news_posts(session, limit=limit)


@router.get("/contact", response_model=CommunityInfo, tags=["content"])
async def read_contact(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CommunityInfo:
    """Return community leadership, ministry animators, and SMS Prayer Emergency details."""
    info = await get_community_info(session)
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Community contact info has not been synchronized yet.",
        )
    return info


@router.get("/monthly-prayer", response_model=MonthlyPrayerPayload, tags=["content"])
async def read_monthly_prayer(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MonthlyPrayerPayload:
    """Return the current monthly prayer for Diakonia Modlitewna."""
    return await get_current_monthly_prayer(session)


@router.put(
    "/internal/monthly-prayer",
    response_model=MonthlyPrayerPayload,
    dependencies=[Depends(verify_sync_api_key)],
    tags=["internal"],
)
async def put_monthly_prayer(
    payload: MonthlyPrayerUpsert,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> MonthlyPrayerPayload:
    """Create or replace the monthly prayer for Diakonia Modlitewna (YYYY-MM)."""
    return await upsert_monthly_prayer(session, payload)


@router.get(
    "/push/vapid-public-key",
    response_model=VapidPublicKeyResponse,
    tags=["push"],
)
async def read_vapid_public_key(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> VapidPublicKeyResponse:
    """Return the VAPID public key needed by Angular `SwPush.requestSubscription`."""
    if not settings.vapid_public_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Web Push is not configured on the server.",
        )
    return VapidPublicKeyResponse(public_key=settings.vapid_public_key)


@router.get(
    "/push/subscriptions/{device_id}",
    response_model=PushSubscriptionInfo,
    tags=["push"],
)
async def read_push_subscription(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PushSubscriptionInfo:
    """Return current subscription status (`is_active`, hours) so PWAs can self-heal after 410."""
    info = await get_subscription(session, device_id=device_id)
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found.",
        )
    return info


@router.put(
    "/push/subscriptions/{device_id}",
    response_model=PushSubscriptionInfo,
    tags=["push"],
)
async def put_push_subscription(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    payload: PushSubscriptionUpsert,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PushSubscriptionInfo:
    """Register or update an anonymous Web Push subscription for a browser device."""
    return await upsert_subscription(session, device_id=device_id, payload=payload)


@router.delete(
    "/push/subscriptions/{device_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["push"],
)
async def remove_push_subscription(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Unsubscribe a browser device from Web Push reminders."""
    deleted = await delete_subscription(session, device_id=device_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/push/subscriptions/{device_id}/read-status",
    response_model=PushSubscriptionInfo,
    tags=["push"],
)
async def post_read_status(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    payload: ReadStatusUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> PushSubscriptionInfo:
    """Record whether a device has read a given date's entry so evening pushes stay quiet."""
    info = await update_read_status(session, device_id=device_id, update=payload)
    if info is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found.",
        )
    return info


@router.post(
    "/push/subscriptions/{device_id}/snooze",
    response_model=SnoozeResponse,
    tags=["push"],
)
async def post_snooze_reminder(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    session: Annotated[AsyncSession, Depends(get_session)],
    payload: SnoozeRequest | None = None,
) -> SnoozeResponse:
    """Schedule a one-time reading reminder N hours later without changing regular hours."""
    req = payload or SnoozeRequest()
    try:
        result = await snooze_reminder(
            session,
            device_id=device_id,
            hours=req.hours,
            kind=req.kind,
        )
    except SnoozeUnavailableError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    if result is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active push subscription not found for this device.",
        )
    return result


@router.get(
    "/push/subscriptions/{device_id}/custom-reminders",
    response_model=list[CustomReminderInfo],
    tags=["push"],
)
async def read_custom_reminders(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[CustomReminderInfo]:
    """List optional user-defined daily prayer reminders for a device."""
    return await list_custom_reminders(session, device_id=device_id)


@router.post(
    "/push/subscriptions/{device_id}/custom-reminders",
    response_model=CustomReminderInfo,
    status_code=status.HTTP_201_CREATED,
    tags=["push"],
)
async def post_custom_reminder(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    payload: CustomReminderCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CustomReminderInfo:
    """Create a user-defined daily prayer reminder for an active push subscription."""
    try:
        created = await create_custom_reminder(session, device_id=device_id, payload=payload)
    except CustomReminderLimitError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    if created is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active push subscription not found for this device.",
        )
    return created


@router.patch(
    "/push/subscriptions/{device_id}/custom-reminders/{reminder_id}",
    response_model=CustomReminderInfo,
    tags=["push"],
)
async def patch_custom_reminder(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    reminder_id: Annotated[int, Path(ge=1)],
    payload: CustomReminderUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
) -> CustomReminderInfo:
    """Update hour or label of a user-defined daily prayer reminder."""
    updated = await update_custom_reminder(
        session,
        device_id=device_id,
        reminder_id=reminder_id,
        payload=payload,
    )
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Custom reminder not found.",
        )
    return updated


@router.delete(
    "/push/subscriptions/{device_id}/custom-reminders/{reminder_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["push"],
)
async def remove_custom_reminder(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    reminder_id: Annotated[int, Path(ge=1)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> Response:
    """Delete a user-defined daily prayer reminder."""
    deleted = await delete_custom_reminder(
        session,
        device_id=device_id,
        reminder_id=reminder_id,
    )
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Custom reminder not found.",
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/internal/test-push/{device_id}",
    response_model=TestPushResponse,
    dependencies=[Depends(verify_sync_api_key)],
    tags=["internal"],
)
async def post_test_push(
    device_id: Annotated[str, Path(min_length=8, max_length=64)],
    session: Annotated[AsyncSession, Depends(get_session)],
    sender: Annotated[PushSender, Depends(get_push_sender)],
) -> TestPushResponse:
    """Send an immediate test push notification to verify Web Push end-to-end."""
    try:
        outcome = await send_test_notification(session, sender, device_id=device_id)
    except PushDeliveryError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Push delivery failed (status={exc.status_code}): {exc}",
        ) from exc

    if outcome == "not_found":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active push subscription not found for this device.",
        )
    if outcome == "deactivated":
        raise HTTPException(
            status_code=status.HTTP_410_GONE,
            detail="Push subscription expired. Please disable and re-enable reminders.",
        )
    return TestPushResponse(status="sent")


@router.post(
    "/internal/sync",
    response_model=SyncSummary,
    dependencies=[Depends(verify_sync_api_key)],
    tags=["internal"],
)
async def trigger_sync(
    session: Annotated[AsyncSession, Depends(get_session)],
    fetcher: Annotated[MiriamFetcher, Depends(get_fetcher)],
    model: Annotated[Model | str, Depends(get_parser_model)],
    settings: Annotated[Settings, Depends(get_app_settings)],
    year: int | None = None,
    force_bulletin: bool = False,
) -> SyncSummary:
    """Cron endpoint: synchronize latest bulletin PDF (if new) and `/kalendarz/` events."""
    return await run_full_sync(
        session,
        fetcher,
        year=year or _today_warsaw().year,
        model=model,
        settings=settings,
        force_bulletin=force_bulletin,
    )


@router.post(
    "/internal/dispatch-push",
    response_model=PushDispatchSummary,
    dependencies=[Depends(verify_sync_api_key)],
    tags=["internal"],
)
async def trigger_dispatch_push(
    session: Annotated[AsyncSession, Depends(get_session)],
    sender: Annotated[PushSender, Depends(get_push_sender)],
) -> PushDispatchSummary:
    """Cron endpoint: send due morning/evening Web Push reminders."""
    return await dispatch_due_reminders(session, sender)
