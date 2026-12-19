"""End-to-end FastAPI tests using ASGITransport, in-memory SQLite, and DI overrides."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from httpx import ASGITransport
from pydantic_ai.models.test import TestModel

from miriam_backend.api.app import create_app
from miriam_backend.api.deps import get_fetcher, get_parser_model, get_push_sender
from miriam_backend.config import Settings
from miriam_backend.db.base import Base
from miriam_backend.fetcher import MiriamFetcher
from miriam_backend.models import DAY_ORDER

YEAR_HTML = """
<ul class="wp-block-list">
  <li>
    <a href="https://miriam.rzeszow.pl/wp-content/uploads/2026/12/765.pdf">Biuletyn nr 765</a>
    – „Teksty do formacji od 10.12.2026”
  </li>
</ul>
"""

CALENDAR_HTML = """
<div class="Calendar">
  <div class="Calendar__day">
    <div class="Calendar__theClosest">Najbliższe spotkanie:</div>
    <div class="Calendar__dayDate">9 grudnia 2026</div>
    <div class="Calendar__dayDescription">Wieczór Charyzmatyczny - DD Tabor</div>
  </div>
</div>
"""


class RecordingPushSender:
    """Stub push sender for FastAPI internal dispatch tests."""

    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    async def send(
        self,
        *,
        endpoint: str,
        p256dh: str,
        auth: str,
        payload: dict[str, Any],
    ) -> None:
        self.calls.append({"endpoint": endpoint, "payload": payload})


def _mock_formation_args() -> dict[str, object]:
    return {
        "issue_number": 765,
        "issue_date": "2026-12-09",
        "kind": "formation",
        "intro_title": "Kochani!",
        "pastor_intro": "Słowo Pasterza.",
        "readings": [
            {
                "day_of_week": day,
                "title": f"Tytuł {day}",
                "motto_quote": None,
                "scripture_reference": "J 14,23",
                "scripture_text": "Jeśli Mnie kto miłuje...",
                "body_markdown": f"Rozważanie na {day}.",
                "reflection_questions": [],
            }
            for day in DAY_ORDER
        ],
        "announcements": [
            {
                "order": 1,
                "title": "Spotkanie",
                "body_markdown": "Środa 18:00.",
                "links": [],
            }
        ],
        "community_info": {
            "meeting_place": "DD Tabor",
            "prayer_emergency_sms_number": "884-315-151",
            "prayer_emergency_rules": ["Max 160 znaków (1 SMS)."],
            "community_email": "miriam.rzeszow@gmail.com",
            "leaders": [{"role": "Pasterz", "name": "ks. Damian Ziemba", "phone": "791-386-047"}],
            "ministries": [
                {"ministry": "diakonia medialna", "animator": "Klaudia Winiarska – Przydział"}
            ],
        },
    }


@pytest.fixture
async def api_client() -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        miriam_database_url="sqlite+aiosqlite:///:memory:",
        sync_api_key="super-secret-cron-key",
        vapid_public_key="test-vapid-public-key",
        vapid_private_key="test-vapid-private-key",
        cors_origins="http://localhost:4200",
    )
    app = create_app(settings)

    def wp_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/wp-json/wp/v2/pages":
            return httpx.Response(200, json=[{"id": 2500, "content": {"rendered": YEAR_HTML}}])
        if request.url.path == "/wp-json/wp/v2/posts":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 3412,
                        "date_gmt": "2026-12-03T18:30:00",
                        "link": "https://miriam.rzeszow.pl/2026/12/relacja/",
                        "title": {"rendered": "Aktualność ze strony"},
                        "excerpt": {"rendered": "<p>Opis wpisu.</p>"},
                    }
                ],
            )
        if request.url.path == "/kalendarz/":
            return httpx.Response(200, text=CALENDAR_HTML)
        if request.url.path.endswith("/765.pdf"):
            return httpx.Response(200, content=b"%PDF-1.7\n%mock")
        return httpx.Response(404)

    mock_http_client = httpx.AsyncClient(transport=httpx.MockTransport(wp_handler))
    fake_sender = RecordingPushSender()

    app.dependency_overrides[get_fetcher] = lambda: MiriamFetcher(
        base_url="https://miriam.rzeszow.pl",
        client=mock_http_client,
    )
    app.dependency_overrides[get_parser_model] = lambda: TestModel(
        custom_output_args=_mock_formation_args()
    )
    app.dependency_overrides[get_push_sender] = lambda: fake_sender

    async with app.router.lifespan_context(app):
        async with app.state.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

        transport = ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client

    await mock_http_client.aclose()


async def test_health_and_empty_state_responses(api_client: httpx.AsyncClient) -> None:
    health = await api_client.get("/api/health")
    assert health.status_code == 200
    assert health.json() == {"status": "ok"}

    current = await api_client.get("/api/bulletins/current")
    assert current.status_code == 404

    today = await api_client.get("/api/today", params={"date": "2026-12-10"})
    assert today.status_code == 200
    assert today.json()["status"] == "no_data"


async def test_internal_sync_requires_valid_key_and_populates_content_endpoints(
    api_client: httpx.AsyncClient,
) -> None:
    unauthorized = await api_client.post("/api/internal/sync")
    assert unauthorized.status_code == 401

    wrong_key = await api_client.post(
        "/api/internal/sync",
        headers={"X-Sync-Key": "wrong-key"},
    )
    assert wrong_key.status_code == 401

    synced = await api_client.post(
        "/api/internal/sync",
        params={"year": 2026},
        headers={"X-Sync-Key": "super-secret-cron-key"},
    )
    assert synced.status_code == 200
    assert synced.json()["latest_issue_number"] == 765
    assert synced.json()["bulletin_parsed"] is True
    assert synced.json()["calendar_events_count"] == 1

    today = await api_client.get("/api/today", params={"date": "2026-12-10"})
    assert today.status_code == 200
    body = today.json()
    assert body["status"] == "reading"
    assert body["reading"]["day_of_week"] == "czwartek"
    assert body["reading"]["title"] == "Tytuł czwartek"

    current = await api_client.get("/api/bulletins/current")
    assert current.status_code == 200
    assert current.json()["issue_number"] == 765

    calendar = await api_client.get("/api/calendar", params={"from_date": "2026-12-09"})
    assert calendar.status_code == 200
    assert len(calendar.json()) == 1
    assert calendar.json()[0]["title"] == "Wieczór Charyzmatyczny"

    news = await api_client.get("/api/news")
    assert news.status_code == 200
    assert len(news.json()) == 1
    assert news.json()[0]["title"] == "Aktualność ze strony"

    contact = await api_client.get("/api/contact")
    assert contact.status_code == 200
    assert contact.json()["prayer_emergency_sms_number"] == "884-315-151"
    assert contact.json()["leaders"][0]["name"] == "ks. Damian Ziemba"

    default_prayer = await api_client.get("/api/monthly-prayer")
    assert default_prayer.status_code == 200
    assert default_prayer.json()["month_key"] == "2026-12"
    assert "Niepokalanie Poczętej" in default_prayer.json()["title"]

    put_prayer = await api_client.put(
        "/api/internal/monthly-prayer",
        headers={"X-Sync-Key": "super-secret-cron-key"},
        json={
            "month_key": "2027-01",
            "month_label": "Styczeń 2027",
            "title": "Modlitwa o jedność",
            "body_markdown": "Panie Jezu, prosimy o jedność wspólnoty.",
            "closing_invocation": "Amen.",
        },
    )
    assert put_prayer.status_code == 200
    assert put_prayer.json()["month_key"] == "2027-01"

    updated_prayer = await api_client.get("/api/monthly-prayer")
    assert updated_prayer.status_code == 200
    assert updated_prayer.json()["month_key"] == "2027-01"
    assert updated_prayer.json()["title"] == "Modlitwa o jedność"


async def test_push_subscription_lifecycle_and_dispatch(api_client: httpx.AsyncClient) -> None:
    vapid = await api_client.get("/api/push/vapid-public-key")
    assert vapid.status_code == 200
    assert vapid.json() == {"public_key": "test-vapid-public-key"}

    device_id = "11111111-2222-3333-4444-555555555555"
    put_resp = await api_client.put(
        f"/api/push/subscriptions/{device_id}",
        json={
            "endpoint": "https://push.example/device-1",
            "keys": {"p256dh": "pub", "auth": "sec"},
            "morning_hour": 8,
            "evening_hour": 20,
            "angelus_hour": 12,
            "timezone": "Europe/Warsaw",
        },
    )
    assert put_resp.status_code == 200
    assert put_resp.json()["device_id"] == device_id
    assert put_resp.json()["angelus_hour"] == 12

    get_resp = await api_client.get(f"/api/push/subscriptions/{device_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["is_active"] is True
    assert get_resp.json()["morning_hour"] == 8

    read_resp = await api_client.post(
        f"/api/push/subscriptions/{device_id}/read-status",
        json={"read_date": "2026-12-10", "is_read": True},
    )
    assert read_resp.status_code == 200
    assert read_resp.json()["last_read_date"] == "2026-12-10"

    angelus_resp = await api_client.post(
        f"/api/push/subscriptions/{device_id}/read-status",
        json={"read_date": "2026-12-09", "is_read": True, "kind": "angelus"},
    )
    assert angelus_resp.status_code == 200
    assert angelus_resp.json()["last_angelus_date"] == "2026-12-09"

    dispatch_resp = await api_client.post(
        "/api/internal/dispatch-push",
        headers={"X-Sync-Key": "super-secret-cron-key"},
    )
    assert dispatch_resp.status_code == 200
    assert dispatch_resp.json()["checked_subscriptions"] == 1

    test_push_resp = await api_client.post(
        f"/api/internal/test-push/{device_id}",
        headers={"X-Sync-Key": "super-secret-cron-key"},
    )
    assert test_push_resp.status_code == 200
    assert test_push_resp.json() == {"status": "sent"}

    snooze_resp = await api_client.post(
        f"/api/push/subscriptions/{device_id}/snooze",
        json={"hours": 1},
    )
    assert snooze_resp.status_code in (200, 400)
    if snooze_resp.status_code == 200:
        assert 1 <= snooze_resp.json()["snooze_hour"] <= 23

    create_custom_resp = await api_client.post(
        f"/api/push/subscriptions/{device_id}/custom-reminders",
        json={"label": "Dziesiątek Różańca", "hour": 15},
    )
    assert create_custom_resp.status_code == 201
    custom_id = create_custom_resp.json()["id"]
    assert create_custom_resp.json()["label"] == "Dziesiątek Różańca"
    assert create_custom_resp.json()["hour"] == 15

    list_custom_resp = await api_client.get(
        f"/api/push/subscriptions/{device_id}/custom-reminders",
    )
    assert list_custom_resp.status_code == 200
    assert len(list_custom_resp.json()) == 1

    patch_custom_resp = await api_client.patch(
        f"/api/push/subscriptions/{device_id}/custom-reminders/{custom_id}",
        json={"hour": 16},
    )
    assert patch_custom_resp.status_code == 200
    assert patch_custom_resp.json()["hour"] == 16

    delete_custom_resp = await api_client.delete(
        f"/api/push/subscriptions/{device_id}/custom-reminders/{custom_id}",
    )
    assert delete_custom_resp.status_code == 204

    delete_resp = await api_client.delete(f"/api/push/subscriptions/{device_id}")
    assert delete_resp.status_code == 204

    missing_read = await api_client.post(
        f"/api/push/subscriptions/{device_id}/read-status",
        json={"read_date": "2026-12-10", "is_read": True},
    )
    assert missing_read.status_code == 404


async def test_spa_static_serving_and_api_404_isolation(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<html><body>Miriam PWA</body></html>", encoding="utf-8")
    (tmp_path / "manifest.webmanifest").write_text('{"name":"Miriam"}', encoding="utf-8")
    (tmp_path / "main-abc123.js").write_text("console.log('ok');", encoding="utf-8")

    settings = Settings(
        miriam_database_url="sqlite+aiosqlite:///:memory:",
        static_dir=str(tmp_path),
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app):
        transport = ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            home = await client.get("/")
            assert home.status_code == 200
            assert "Miriam PWA" in home.text
            assert home.headers["cache-control"] == "no-cache"

            spa_route = await client.get("/aniol-panski")
            assert spa_route.status_code == 200
            assert "Miriam PWA" in spa_route.text

            manifest = await client.get("/manifest.webmanifest")
            assert manifest.status_code == 200
            assert manifest.headers["cache-control"] == "no-cache"

            asset = await client.get("/main-abc123.js")
            assert asset.status_code == 200
            assert "immutable" in asset.headers["cache-control"]

            missing_api = await client.get("/api/does-not-exist")
            assert missing_api.status_code == 404
