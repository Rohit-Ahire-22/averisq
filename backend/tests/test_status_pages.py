from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import insert, select
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.security import create_access_token
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.status_page import StatusPage, status_page_monitors
from app.models.user import User
from app.api import status_pages as status_pages_api
from app.schemas.analytics import AnalyticsRange
from app.schemas.monitor import MonitorUpdate
from app.schemas.status_page import StatusPageUpdate
from app.services import monitor_service, monitoring
from app.services import status_page_service
from app.services.monitoring import check_monitor


BASE_URL = "/api/v1/status-pages"
AUTH_EMAIL = "auth_test@example.com"
FIXED_NOW = datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc)

MANAGEMENT_RESPONSE_KEYS = {
    "id",
    "name",
    "description",
    "slug",
    "is_published",
    "public_path",
    "selected_monitors",
    "created_at",
    "updated_at",
}
SUMMARY_KEYS = {
    "monitor_id",
    "name",
    "health",
    "last_check_at",
    "uptime_percentage",
}
PUBLIC_RESPONSE_KEYS = {
    "name",
    "description",
    "slug",
    "is_published",
    "overall_status",
    "last_updated_at",
    "generated_at",
    "last_check_at",
    "is_stale",
    "monitors",
    "incidents",
    "incident_total",
    "incident_limit",
    "incident_offset",
}
PUBLIC_MONITOR_KEYS = {
    "name",
    "health",
    "last_check_at",
    "last_successful_check_at",
    "uptime_percentage",
    "insufficient_history",
}
PUBLIC_INCIDENT_KEYS = {
    "monitor_name",
    "status",
    "opened_at",
    "resolved_at",
    "timeline",
}

FORBIDDEN_KEYS = {
    "id",
    "incident_id",
    "monitor_id",
    "user_id",
    "owner_id",
    "result_id",
    "check_id",
    "url",
    "endpoint",
    "request_headers",
    "headers",
    "request_body",
    "body",
    "failure_reason",
    "error_message",
    "last_error",
    "raw_error",
    "error",
    "email",
    "status_code",
    "authorization",
    "token",
    "access_token",
    "api_key",
    "apikey",
    "password",
    "cookie",
}
SENSITIVE_KEY_PARTS = (
    "email",
    "token",
    "secret",
    "password",
    "authorization",
    "cookie",
    "api_key",
    "apikey",
)


def _parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _freeze_public_status_now(monkeypatch):
    monkeypatch.setattr(status_page_service, "_utcnow", lambda: FIXED_NOW)


def _assert_no_private_fields(value, secrets=()):
    if isinstance(value, dict):
        for key, item in value.items():
            lowered_key = str(key).lower()
            assert lowered_key not in FORBIDDEN_KEYS
            assert not any(part in lowered_key for part in SENSITIVE_KEY_PARTS)
            _assert_no_private_fields(item, secrets)
    elif isinstance(value, list):
        for item in value:
            _assert_no_private_fields(item, secrets)
    elif isinstance(value, str):
        for secret in secrets:
            assert secret not in value


def _auth_user(db_session) -> User:
    return db_session.scalar(select(User).where(User.email == AUTH_EMAIL))


def _create_user(db_session, *, email=None) -> User:
    user = User(
        id=uuid4(),
        email=email or f"status-page-{uuid4()}@example.com",
        password_hash="test_hash",
    )
    db_session.add(user)
    db_session.flush()
    return user


def _other_headers(db_session):
    other = _create_user(db_session)
    token = create_access_token(other.id)
    return {"Authorization": f"Bearer {token}"}


def _create_monitor(
    db_session,
    user: User,
    *,
    name="Target",
    status="active",
    interval=60,
    failure_threshold=3,
    url="https://example.com/health",
) -> Monitor:
    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name=name,
        url=url,
        interval=interval,
        status=status,
        failure_threshold=failure_threshold,
        recovery_threshold=2,
    )
    db_session.add(monitor)
    db_session.flush()
    return monitor


def _create_result(
    db_session,
    monitor: Monitor,
    *,
    is_success=True,
    checked_at=None,
    response_time_ms=100,
    error_message=None,
) -> MonitorResult:
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor.id,
        status_code=200 if is_success else 500,
        response_time_ms=response_time_ms,
        is_success=is_success,
        error_message=error_message,
        checked_at=checked_at or datetime.now(timezone.utc) - timedelta(minutes=1),
    )
    db_session.add(result)
    db_session.flush()
    return result


def _create_incident(
    db_session,
    monitor: Monitor,
    *,
    incident_status="OPEN",
    opened_at=None,
    resolved_at=None,
    failure_reason="secret-failure-reason",
) -> Incident:
    incident = Incident(
        id=uuid4(),
        monitor_id=monitor.id,
        status=incident_status,
        opened_at=opened_at or datetime.now(timezone.utc),
        resolved_at=resolved_at,
        failure_reason=failure_reason,
    )
    db_session.add(incident)
    db_session.flush()
    return incident


def _create_page_via_api(
    client,
    *,
    name="Status Page",
    slug="status-page",
    description="Public status",
    monitor_ids=None,
    is_published=False,
):
    response = client.post(
        f"{BASE_URL}/",
        json={
            "name": name,
            "description": description,
            "slug": slug,
            "monitor_ids": [str(item) for item in (monitor_ids or [])],
            "is_published": is_published,
        },
    )
    assert response.status_code == 201
    return response.json()


def _create_page_directly(
    db_session,
    user: User,
    *,
    slug="public-status",
    monitor_ids=None,
    is_published=True,
    name="Public Status",
    description="Current service status",
) -> StatusPage:
    page = StatusPage(
        id=uuid4(),
        user_id=user.id,
        name=name,
        description=description,
        slug=slug,
        is_published=is_published,
        updated_at=datetime.now(timezone.utc),
    )
    db_session.add(page)
    db_session.flush()

    selected_ids = monitor_ids or []
    if selected_ids:
        db_session.execute(
            insert(status_page_monitors).values(
                [
                    {
                        "status_page_id": page.id,
                        "monitor_id": monitor_id,
                    }
                    for monitor_id in selected_ids
                ]
            )
        )
    db_session.commit()
    return page


def _selected_monitor_ids(db_session, page_id) -> list:
    return list(
        db_session.scalars(
            select(status_page_monitors.c.monitor_id).where(
                status_page_monitors.c.status_page_id == page_id
            )
        ).all()
    )


def test_create_status_page_shape_defaults_and_associations(
    authenticated_client,
    db_session,
):
    user = _auth_user(db_session)
    monitor = _create_monitor(db_session, user, name="API")

    page = _create_page_via_api(
        authenticated_client,
        name="  My Status  ",
        description="  Public description  ",
        slug="  My-Status  ",
        monitor_ids=[monitor.id, monitor.id],
    )

    assert set(page) == MANAGEMENT_RESPONSE_KEYS
    assert page["name"] == "My Status"
    assert page["description"] == "Public description"
    assert page["slug"] == "my-status"
    assert page["is_published"] is False
    assert page["public_path"] == "/status/my-status"
    assert [item["monitor_id"] for item in page["selected_monitors"]] == [
        str(monitor.id)
    ]
    assert set(page["selected_monitors"][0]) == SUMMARY_KEYS
    assert page["selected_monitors"][0]["name"] == "API"
    assert page["selected_monitors"][0]["health"] == "no_data"
    assert page["selected_monitors"][0]["last_check_at"] is None
    assert page["selected_monitors"][0]["uptime_percentage"] is None

    stored = db_session.get(StatusPage, page["id"])
    assert stored is not None
    assert stored.user_id == user.id
    assert stored.name == "My Status"
    assert _selected_monitor_ids(db_session, stored.id) == [monitor.id]

    listing = authenticated_client.get(f"{BASE_URL}/").json()
    assert set(listing) == {"items", "total", "limit", "offset"}
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == page["id"]


def test_duplicate_slug_conflict_slug_normalization_and_validation(
    authenticated_client,
    db_session,
    monkeypatch,
):
    monkeypatch.setattr(settings, "max_status_pages_per_user", 5)
    user = _auth_user(db_session)
    _create_monitor(db_session, user)

    first = _create_page_via_api(authenticated_client, slug="shared-slug")

    duplicate = authenticated_client.post(
        f"{BASE_URL}/",
        json={"name": "Other Page", "slug": " SHARED-SLUG "},
    )
    assert duplicate.status_code == 409
    assert duplicate.json() == {"detail": "Slug is already in use."}

    normalized = authenticated_client.post(
        f"{BASE_URL}/",
        json={"name": "Another Page", "slug": "  ANOTHER-SLUG  "},
    )
    assert normalized.status_code == 201
    assert normalized.json()["slug"] == "another-slug"

    for bad_slug in ("bad_slug", "ab", "-leading", "trailing-", "two words"):
        response = authenticated_client.post(
            f"{BASE_URL}/",
            json={"name": "Bad Slug", "slug": bad_slug},
        )
        assert response.status_code == 422

    uppercase = authenticated_client.post(
        f"{BASE_URL}/",
        json={"name": "Upper Slug", "slug": "UPPER"},
    )
    assert uppercase.status_code == 201
    assert uppercase.json()["slug"] == "upper"

    assert authenticated_client.get(f"{BASE_URL}/").json()["total"] == 3
    assert db_session.get(StatusPage, first["id"]) is not None


def test_selected_monitor_ownership_is_validated(
    authenticated_client,
    db_session,
):
    user = _auth_user(db_session)
    other = _create_user(db_session)
    foreign_monitor = _create_monitor(db_session, other, name="Foreign")

    foreign_response = authenticated_client.post(
        f"{BASE_URL}/",
        json={
            "name": "Ownership Page",
            "slug": "ownership-page",
            "monitor_ids": [str(foreign_monitor.id)],
        },
    )
    assert foreign_response.status_code == 422
    assert foreign_response.json() == {
        "detail": "One or more selected monitors are invalid or unavailable."
    }

    missing_response = authenticated_client.post(
        f"{BASE_URL}/",
        json={
            "name": "Missing Page",
            "slug": "missing-page",
            "monitor_ids": [str(uuid4())],
        },
    )
    assert missing_response.status_code == 422
    assert missing_response.json()["detail"] == (
        "One or more selected monitors are invalid or unavailable."
    )

    page = _create_page_via_api(authenticated_client, slug="valid-page")
    patch_response = authenticated_client.patch(
        f"{BASE_URL}/{page['id']}",
        json={"monitor_ids": [str(foreign_monitor.id)]},
    )
    assert patch_response.status_code == 422
    assert _selected_monitor_ids(db_session, page["id"]) == []


def test_cross_user_management_lookups_are_404(
    authenticated_client,
    db_session,
):
    user = _auth_user(db_session)
    monitor = _create_monitor(db_session, user)
    page = _create_page_via_api(
        authenticated_client,
        slug="private-page",
        monitor_ids=[monitor.id],
    )
    other_headers = _other_headers(db_session)

    requests = [
        authenticated_client.get(
            f"{BASE_URL}/{page['id']}", headers=other_headers
        ),
        authenticated_client.patch(
            f"{BASE_URL}/{page['id']}",
            json={"name": "Hijacked"},
            headers=other_headers,
        ),
        authenticated_client.delete(
            f"{BASE_URL}/{page['id']}", headers=other_headers
        ),
        authenticated_client.post(
            f"{BASE_URL}/{page['id']}/publish", headers=other_headers
        ),
        authenticated_client.post(
            f"{BASE_URL}/{page['id']}/unpublish", headers=other_headers
        ),
    ]

    for response in requests:
        assert response.status_code == 404
        assert response.json() == {"detail": "Status page not found"}

    stored = db_session.get(StatusPage, page["id"])
    assert stored is not None
    assert stored.name == "Status Page"
    assert stored.is_published is False


def test_update_publish_unpublish_and_delete_lifecycle(
    authenticated_client,
    db_session,
):
    user = _auth_user(db_session)
    first = _create_monitor(db_session, user, name="First")
    second = _create_monitor(db_session, user, name="Second")

    page = _create_page_via_api(
        authenticated_client,
        slug="lifecycle",
        description="Before",
        monitor_ids=[first.id],
    )
    before_update = page["updated_at"]

    updated_response = authenticated_client.patch(
        f"{BASE_URL}/{page['id']}",
        json={
            "name": " Updated Lifecycle ",
            "description": " After ",
            "slug": " LIFECYCLE-V2 ",
            "monitor_ids": [str(first.id), str(second.id), str(first.id)],
        },
    )
    assert updated_response.status_code == 200
    updated = updated_response.json()
    assert updated["name"] == "Updated Lifecycle"
    assert updated["description"] == "After"
    assert updated["slug"] == "lifecycle-v2"
    assert updated["public_path"] == "/status/lifecycle-v2"
    assert updated["updated_at"] >= before_update
    assert [
        item["monitor_id"] for item in updated["selected_monitors"]
    ] == [str(first.id), str(second.id)]
    assert set(_selected_monitor_ids(db_session, page["id"])) == {
        first.id,
        second.id,
    }

    published = authenticated_client.post(
        f"{BASE_URL}/{page['id']}/publish"
    )
    assert published.status_code == 200
    assert published.json()["is_published"] is True

    unpublished = authenticated_client.post(
        f"{BASE_URL}/{page['id']}/unpublish"
    )
    assert unpublished.status_code == 200
    assert unpublished.json()["is_published"] is False

    deleted = authenticated_client.delete(f"{BASE_URL}/{page['id']}")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert db_session.get(StatusPage, page["id"]) is None
    assert _selected_monitor_ids(db_session, page["id"]) == []
    assert authenticated_client.get(
        f"{BASE_URL}/{page['id']}"
    ).json() == {"detail": "Status page not found"}


def test_public_endpoint_needs_no_token_and_has_exact_private_keys(
    client,
    db_session,
):
    user = _create_user(db_session, email="public-owner@example.com")
    monitor = _create_monitor(
        db_session,
        user,
        name="Payments API",
        url="https://secret-host.example.com/health?token=secret-token",
    )
    _create_result(
        db_session,
        monitor,
        is_success=True,
        checked_at=datetime.now(timezone.utc) - timedelta(minutes=10),
    )
    _create_result(
        db_session,
        monitor,
        is_success=False,
        checked_at=datetime.now(timezone.utc) - timedelta(minutes=2),
        error_message="secret-error-message",
    )
    _create_incident(db_session, monitor)
    page = _create_page_directly(
        db_session,
        user,
        slug="public-no-auth",
        monitor_ids=[monitor.id],
    )

    response = client.get(
        f"{BASE_URL}/public/{page.slug}",
        params={"incident_limit": 10, "incident_offset": 0},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"].startswith("public, max-age=")
    data = response.json()
    assert set(data) == PUBLIC_RESPONSE_KEYS
    assert set(data["monitors"][0]) == PUBLIC_MONITOR_KEYS
    assert set(data["incidents"][0]) == PUBLIC_INCIDENT_KEYS
    assert set(data["incidents"][0]["timeline"][0]) == {
        "kind",
        "occurred_at",
        "title",
    }
    assert data["monitors"][0]["name"] == "Payments API"
    assert data["monitors"][0]["last_successful_check_at"] is not None
    assert data["incidents"][0]["monitor_name"] == "Payments API"
    assert data["incidents"][0]["status"] == "OPEN"
    assert data["incidents"][0]["resolved_at"] is None
    assert data["incidents"][0]["timeline"] == [
        {
            "kind": "opened",
            "occurred_at": data["incidents"][0]["opened_at"],
            "title": "Incident opened",
        }
    ]
    assert data["is_published"] is True
    assert _parse_datetime(data["last_updated_at"]) == page.updated_at
    generated_at = _parse_datetime(data["generated_at"])
    assert generated_at.tzinfo is not None
    assert abs((datetime.now(timezone.utc) - generated_at).total_seconds()) < 60

    secrets = (
        "secret-host.example.com",
        "secret-token",
        "secret-error-message",
        "secret-failure-reason",
        "public-owner@example.com",
        str(user.id),
        str(monitor.id),
    )
    _assert_no_private_fields(data, secrets)
    for secret in secrets:
        assert secret not in response.text


def test_public_response_separates_configuration_generation_and_check_times(
    client,
    db_session,
):
    user = _create_user(db_session)
    checked = _create_monitor(db_session, user, name="Checked")
    quiet = _create_monitor(db_session, user, name="Quiet", status="paused")
    checked_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    _create_result(db_session, checked, is_success=False, checked_at=checked_at)
    page = _create_page_directly(
        db_session,
        user,
        slug="timestamp-status",
        monitor_ids=[checked.id, quiet.id],
    )
    page.updated_at = datetime.now(timezone.utc) - timedelta(days=2)
    db_session.commit()

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    assert response.headers["cache-control"].startswith("public, max-age=")
    data = response.json()

    assert _parse_datetime(data["last_updated_at"]) == page.updated_at
    generated_at = _parse_datetime(data["generated_at"])
    assert generated_at > page.updated_at

    monitors = {item["name"]: item for item in data["monitors"]}
    assert _parse_datetime(monitors["Checked"]["last_check_at"]) == checked_at
    assert monitors["Checked"]["last_successful_check_at"] is None
    assert monitors["Quiet"]["last_check_at"] is None
    assert monitors["Quiet"]["last_successful_check_at"] is None
    _assert_no_private_fields(data, (str(user.id),))


def test_public_response_reports_latest_check_and_stale_checks(
    client, db_session, monkeypatch
):
    _freeze_public_status_now(monkeypatch)
    user = _create_user(db_session)
    fresh = _create_monitor(db_session, user, name="Fresh")
    stale = _create_monitor(db_session, user, name="Stale")
    recent = FIXED_NOW - timedelta(seconds=30)
    old = FIXED_NOW - timedelta(minutes=10)
    _create_result(db_session, fresh, checked_at=recent)
    _create_result(db_session, stale, checked_at=old)
    page = _create_page_directly(
        db_session,
        user,
        slug="freshness-status",
        monitor_ids=[fresh.id, stale.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert _parse_datetime(data["last_check_at"]) == recent
    assert data["is_stale"] is True
    monitors = {item["name"]: item for item in data["monitors"]}
    assert _parse_datetime(monitors["Fresh"]["last_check_at"]) == recent
    assert _parse_datetime(monitors["Stale"]["last_check_at"]) == old


@pytest.mark.parametrize(
    ("age", "slug"),
    [
        (timedelta(hours=25), "beyond-analytics-window"),
        (timedelta(days=3), "several-days-old"),
    ],
)
def test_public_response_uses_historical_latest_result(
    client, db_session, monkeypatch, age, slug
):
    _freeze_public_status_now(monkeypatch)
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Historical", interval=3600)
    checked_at = FIXED_NOW - age
    _create_result(db_session, monitor, checked_at=checked_at)
    page = _create_page_directly(
        db_session,
        user,
        slug=slug,
        monitor_ids=[monitor.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert _parse_datetime(data["last_check_at"]) == checked_at
    assert data["is_stale"] is True
    assert _parse_datetime(data["monitors"][0]["last_check_at"]) == checked_at


def test_public_response_latest_failed_check_updates_freshness(
    client, db_session, monkeypatch
):
    _freeze_public_status_now(monkeypatch)
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Failed")
    checked_at = FIXED_NOW - timedelta(hours=25)
    _create_result(
        db_session,
        monitor,
        is_success=False,
        checked_at=checked_at,
        error_message="secret-failure",
    )
    page = _create_page_directly(
        db_session,
        user,
        slug="failed-latest-status",
        monitor_ids=[monitor.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert _parse_datetime(data["last_check_at"]) == checked_at
    assert data["is_stale"] is True
    assert _parse_datetime(data["monitors"][0]["last_check_at"]) == checked_at
    assert data["monitors"][0]["last_successful_check_at"] is None
    assert "secret-failure" not in response.text


def test_public_response_selects_actual_latest_historical_result(
    client, db_session, monkeypatch
):
    _freeze_public_status_now(monkeypatch)
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="History", interval=3600)
    older_success = FIXED_NOW - timedelta(days=2)
    latest_failure = FIXED_NOW - timedelta(hours=26)
    _create_result(db_session, monitor, checked_at=FIXED_NOW - timedelta(days=4))
    _create_result(db_session, monitor, checked_at=older_success)
    _create_result(
        db_session, monitor, is_success=False, checked_at=latest_failure
    )
    page = _create_page_directly(
        db_session,
        user,
        slug="historical-latest-status",
        monitor_ids=[monitor.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert _parse_datetime(data["last_check_at"]) == latest_failure
    assert _parse_datetime(data["monitors"][0]["last_check_at"]) == latest_failure
    assert _parse_datetime(data["monitors"][0]["last_successful_check_at"]) == (
        older_success
    )
    assert data["is_stale"] is True


@pytest.mark.parametrize(
    ("age_seconds", "expected_stale"),
    [
        (119, False),
        (120, False),
        (121, True),
    ],
)
def test_public_freshness_two_interval_boundary(
    client, db_session, monkeypatch, age_seconds, expected_stale
):
    _freeze_public_status_now(monkeypatch)
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Boundary", interval=60)
    _create_result(
        db_session,
        monitor,
        checked_at=FIXED_NOW - timedelta(seconds=age_seconds),
    )
    page = _create_page_directly(
        db_session,
        user,
        slug=f"boundary-{age_seconds}",
        monitor_ids=[monitor.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert data["is_stale"] is expected_stale
    assert _parse_datetime(data["last_check_at"]) == (
        FIXED_NOW - timedelta(seconds=age_seconds)
    )


@pytest.mark.parametrize(
    ("interval", "age_seconds", "expected_stale"),
    [
        (60, 119, False),
        (60, 121, True),
        (3600, 7199, False),
        (3600, 7201, True),
    ],
)
def test_public_freshness_short_and_long_intervals(
    client, db_session, monkeypatch, interval, age_seconds, expected_stale
):
    _freeze_public_status_now(monkeypatch)
    user = _create_user(db_session)
    monitor = _create_monitor(
        db_session, user, name=f"Interval {interval}", interval=interval
    )
    _create_result(
        db_session,
        monitor,
        checked_at=FIXED_NOW - timedelta(seconds=age_seconds),
    )
    page = _create_page_directly(
        db_session,
        user,
        slug=f"interval-{interval}-{age_seconds}",
        monitor_ids=[monitor.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert data["is_stale"] is expected_stale


@pytest.mark.parametrize(
    ("age", "slug"),
    [
        (timedelta(seconds=30), "paused-recent"),
        (timedelta(days=3), "paused-old"),
    ],
)
def test_public_response_paused_monitor_reports_result_without_staleness(
    client, db_session, monkeypatch, age, slug
):
    _freeze_public_status_now(monkeypatch)
    user = _create_user(db_session)
    paused = _create_monitor(
        db_session, user, name="Paused", status="paused", interval=60
    )
    checked_at = FIXED_NOW - age
    _create_result(db_session, paused, checked_at=checked_at)
    page = _create_page_directly(
        db_session,
        user,
        slug=slug,
        monitor_ids=[paused.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert _parse_datetime(data["last_check_at"]) == checked_at
    assert _parse_datetime(data["monitors"][0]["last_check_at"]) == checked_at
    assert data["is_stale"] is False


def test_public_response_without_check_history_is_not_stale(client, db_session):
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Not checked")
    page = _create_page_directly(
        db_session,
        user,
        slug="no-check-status",
        monitor_ids=[monitor.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert data["last_check_at"] is None
    assert data["is_stale"] is False
    assert data["monitors"][0]["last_check_at"] is None


def test_public_freshness_ignores_other_users_latest_result(
    client, db_session, monkeypatch
):
    _freeze_public_status_now(monkeypatch)
    user = _create_user(db_session)
    other = _create_user(db_session)
    own = _create_monitor(db_session, user, name="Own")
    foreign = _create_monitor(db_session, other, name="Foreign")
    own_checked_at = FIXED_NOW - timedelta(minutes=10)
    _create_result(db_session, own, checked_at=own_checked_at)
    _create_result(db_session, foreign, checked_at=FIXED_NOW - timedelta(minutes=1))
    page = _create_page_directly(
        db_session,
        user,
        slug="freshness-ownership",
        monitor_ids=[own.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()

    assert _parse_datetime(data["last_check_at"]) == own_checked_at
    assert _parse_datetime(data["monitors"][0]["last_check_at"]) == own_checked_at
    assert [item["name"] for item in data["monitors"]] == ["Own"]
    assert str(foreign.id) not in response.text


def _create_etag_page(db_session):
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="ETag target")
    _create_result(db_session, monitor)
    return _create_page_directly(
        db_session,
        user,
        slug="etag-status",
        monitor_ids=[monitor.id],
    )


def test_public_endpoint_returns_quoted_etag_and_bounded_cache_control(
    client, db_session
):
    page = _create_etag_page(db_session)

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200

    etag = response.headers.get("etag")
    assert etag is not None
    assert etag.startswith('"') and etag.endswith('"')
    assert len(etag) == 66
    assert all(char in "0123456789abcdef" for char in etag[1:-1])
    assert response.headers["cache-control"] == (
        f"public, max-age={min(30, settings.status_page_cache_ttl_seconds)}, "
        "must-revalidate"
    )


def test_public_endpoint_matching_etag_returns_304(client, db_session):
    page = _create_etag_page(db_session)

    first = client.get(f"{BASE_URL}/public/{page.slug}")
    assert first.status_code == 200
    etag = first.headers["etag"]

    second = client.get(
        f"{BASE_URL}/public/{page.slug}",
        headers={"If-None-Match": etag},
    )
    assert second.status_code == 304
    assert second.headers["etag"] == etag
    assert second.headers["cache-control"] == first.headers["cache-control"]
    assert second.content == b""


def test_public_endpoint_cache_hit_keeps_snapshot_body_and_etag(client, db_session):
    page = _create_etag_page(db_session)

    first = client.get(f"{BASE_URL}/public/{page.slug}")
    second = client.get(f"{BASE_URL}/public/{page.slug}")
    assert first.status_code == 200
    assert second.status_code == 200
    assert second.headers["etag"] == first.headers["etag"]
    assert second.json() == first.json()


def test_public_endpoint_changed_snapshot_returns_new_etag(
    client, db_session, monkeypatch
):
    _freeze_public_status_now(monkeypatch)
    page = _create_etag_page(db_session)

    first = client.get(f"{BASE_URL}/public/{page.slug}")
    assert first.status_code == 200
    first_etag = first.headers["etag"]

    page.name = "Renamed status"
    db_session.commit()
    status_page_service.invalidate_public_status_page_cache(page.slug)

    second = client.get(f"{BASE_URL}/public/{page.slug}")
    assert second.status_code == 200
    assert second.headers["etag"] != first_etag
    assert second.json()["name"] == "Renamed status"
    assert first.json()["name"] != second.json()["name"]


def test_public_endpoint_uses_single_snapshot_for_body_and_etag(
    client, db_session, monkeypatch
):
    page = _create_etag_page(db_session)
    snapshot = status_page_service.build_public_status_page_service(
        db=db_session,
        slug=page.slug,
        incident_limit=10,
        incident_offset=0,
    )
    assert snapshot is not None

    cache_key = (status_page_service.normalize_slug(page.slug), 10, 0)
    competing = status_page_service.PublicStatusPageSnapshot(
        page=snapshot.page.model_copy(update={"name": "Competing body"}),
        etag="competing-etag",
    )
    with status_page_service._PUBLIC_PAGE_CACHE_LOCK:
        cached = status_page_service._PUBLIC_PAGE_CACHE[cache_key]
        status_page_service._PUBLIC_PAGE_CACHE[cache_key] = (cached[0], competing)

    monkeypatch.setattr(
        status_pages_api,
        "build_public_status_page_service",
        lambda **kwargs: snapshot,
    )
    expected_etag = f'"{snapshot.etag}"'

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    assert response.json()["name"] == snapshot.page.name
    assert "Competing body" not in response.text
    assert response.headers["etag"] == expected_etag
    assert response.headers["etag"] != '"competing-etag"'

    conditional = client.get(
        f"{BASE_URL}/public/{page.slug}",
        headers={"If-None-Match": expected_etag},
    )
    assert conditional.status_code == 304
    assert conditional.headers["etag"] == expected_etag
    assert conditional.headers["etag"] != '"competing-etag"'


def test_unpublished_and_unknown_slug_share_generic_404(client, db_session):
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user)
    hidden = _create_page_directly(
        db_session,
        user,
        slug="hidden-status",
        monitor_ids=[monitor.id],
        is_published=False,
    )

    hidden_response = client.get(f"{BASE_URL}/public/{hidden.slug}")
    unknown_response = client.get(f"{BASE_URL}/public/does-not-exist")

    assert hidden_response.status_code == 404
    assert unknown_response.status_code == 404
    assert hidden_response.headers["cache-control"] == "no-store"
    assert unknown_response.headers["cache-control"] == "no-store"
    assert hidden_response.json() == unknown_response.json() == {
        "detail": "Status page not found"
    }


def test_public_only_includes_selected_monitors_and_owner_incidents(
    client,
    db_session,
):
    user = _create_user(db_session)
    other = _create_user(db_session)
    selected = _create_monitor(db_session, user, name="Selected")
    unselected = _create_monitor(db_session, user, name="Unselected")
    foreign = _create_monitor(db_session, other, name="Foreign")

    selected_incident = _create_incident(
        db_session,
        selected,
        incident_status="RESOLVED",
        opened_at=datetime.now(timezone.utc) - timedelta(hours=2),
        resolved_at=datetime.now(timezone.utc) - timedelta(hours=1),
    )
    _create_incident(
        db_session,
        unselected,
        opened_at=datetime.now(timezone.utc) - timedelta(minutes=30),
    )
    _create_incident(
        db_session,
        foreign,
        opened_at=datetime.now(timezone.utc) - timedelta(minutes=20),
    )
    page = _create_page_directly(
        db_session,
        user,
        slug="selected-only",
        monitor_ids=[selected.id],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()
    assert [item["name"] for item in data["monitors"]] == ["Selected"]
    assert data["incident_total"] == 1
    assert len(data["incidents"]) == 1
    assert _parse_datetime(data["incidents"][0]["opened_at"]) == (
        selected_incident.opened_at
    )
    assert [event["kind"] for event in data["incidents"][0]["timeline"]] == [
        "opened",
        "resolved",
    ]
    assert [event["title"] for event in data["incidents"][0]["timeline"]] == [
        "Incident opened",
        "Incident resolved",
    ]
    _assert_no_private_fields(
        data, (str(user.id), str(other.id), str(unselected.id), str(foreign.id))
    )


def test_public_empty_selection_returns_no_monitors(client, db_session):
    user = _create_user(db_session)
    _create_monitor(db_session, user, name="Not selected")
    page = _create_page_directly(
        db_session,
        user,
        slug="empty-page",
        monitor_ids=[],
    )

    response = client.get(f"{BASE_URL}/public/{page.slug}")
    assert response.status_code == 200
    data = response.json()
    assert data["overall_status"] == "no_monitors"
    assert data["monitors"] == []
    assert data["incidents"] == []
    assert data["incident_total"] == 0
    _assert_no_private_fields(data)


@pytest.mark.parametrize(
    ("healths", "expected"),
    [
        (["degraded", "unhealthy"], "outage"),
        (["paused", "degraded"], "degraded"),
        (["no_data", "paused"], "paused"),
        (["healthy", "no_data"], "no_data"),
        (["healthy"], "operational"),
    ],
)
def test_public_overall_status_precedence(
    client,
    db_session,
    monkeypatch,
    healths,
    expected,
):
    user = _create_user(db_session)
    monitors = [
        _create_monitor(db_session, user, name=f"Monitor {index}")
        for index in range(len(healths))
    ]
    page = _create_page_directly(
        db_session,
        user,
        slug=f"status-{expected.replace('_', '-')}-{len(healths)}",
        monitor_ids=[monitor.id for monitor in monitors],
    )

    def fake_analytics(db, user_id, range_key):
        assert range_key == AnalyticsRange.DAY
        return SimpleNamespace(
            monitors=[
                SimpleNamespace(
                    monitor_id=monitor.id,
                    health=health,
                    last_check_at=None,
                    uptime_percentage=100.0,
                    insufficient_history=False,
                )
                for monitor, health in zip(monitors, healths)
            ]
        )

    monkeypatch.setattr(
        status_page_service,
        "get_dashboard_analytics_service",
        fake_analytics,
    )

    data = client.get(f"{BASE_URL}/public/{page.slug}").json()
    assert data["overall_status"] == expected
    assert [item["health"] for item in data["monitors"]] == healths
    _assert_no_private_fields(data, (str(user.id),))


def test_public_incident_pagination_and_empty_history(client, db_session):
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Paged")
    base = datetime.now(timezone.utc) - timedelta(hours=3)
    incidents = []
    for index in range(3):
        resolved_at = (
            None if index == 2 else base + timedelta(minutes=index, seconds=30)
        )
        incidents.append(
            _create_incident(
                db_session,
                monitor,
                incident_status="RESOLVED" if resolved_at else "OPEN",
                opened_at=base + timedelta(minutes=index),
                resolved_at=resolved_at,
                failure_reason=f"secret-reason-{index}",
            )
        )
    page = _create_page_directly(
        db_session,
        user,
        slug="paged-status",
        monitor_ids=[monitor.id],
    )

    response = client.get(
        f"{BASE_URL}/public/{page.slug}",
        params={"incident_limit": 2, "incident_offset": 1},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["incident_total"] == 3
    assert data["incident_limit"] == 2
    assert data["incident_offset"] == 1
    assert [
        _parse_datetime(item["opened_at"]) for item in data["incidents"]
    ] == [incidents[1].opened_at, incidents[0].opened_at]
    _assert_no_private_fields(data, ("secret-reason-0", "secret-reason-1"))

    quiet_monitor = _create_monitor(
        db_session, user, name="Quiet", status="paused"
    )
    no_incidents_page = _create_page_directly(
        db_session,
        user,
        slug="no-incidents",
        monitor_ids=[quiet_monitor.id],
        name="No Incidents",
    )
    empty = client.get(f"{BASE_URL}/public/{no_incidents_page.slug}")
    assert empty.status_code == 200
    assert empty.json()["incidents"] == []
    assert empty.json()["incident_total"] == 0

    invalid = client.get(
        f"{BASE_URL}/public/{page.slug}",
        params={"incident_limit": 0},
    )
    assert invalid.status_code == 422


def test_deleting_selected_monitor_cascades_association_and_public_stays_readable(
    authenticated_client,
    db_session,
):
    user = _auth_user(db_session)
    first = _create_monitor(db_session, user, name="First")
    second = _create_monitor(db_session, user, name="Second")
    page = _create_page_via_api(
        authenticated_client,
        slug="cascade-status",
        monitor_ids=[first.id, second.id],
        is_published=True,
    )

    delete_response = authenticated_client.delete(f"/api/v1/monitors/{first.id}")
    assert delete_response.status_code == 204
    assert _selected_monitor_ids(db_session, page["id"]) == [second.id]

    remaining = authenticated_client.get(f"{BASE_URL}/public/cascade-status")
    assert remaining.status_code == 200
    assert [item["name"] for item in remaining.json()["monitors"]] == ["Second"]
    _assert_no_private_fields(remaining.json(), (str(user.id), str(first.id)))

    delete_response = authenticated_client.delete(f"/api/v1/monitors/{second.id}")
    assert delete_response.status_code == 204
    assert _selected_monitor_ids(db_session, page["id"]) == []

    empty = authenticated_client.get(f"{BASE_URL}/public/cascade-status")
    assert empty.status_code == 200
    assert empty.json()["overall_status"] == "no_monitors"
    assert empty.json()["monitors"] == []


def _set_public_status_clocks(
    monkeypatch, *, utcnow=FIXED_NOW, monotonic=0.0
):
    state = {"utcnow": utcnow, "monotonic": monotonic}
    monkeypatch.setattr(status_page_service, "_utcnow", lambda: state["utcnow"])
    monkeypatch.setattr(
        status_page_service, "_monotonic", lambda: state["monotonic"]
    )
    return state


def _public_cache_keys_for(slug):
    normalized = status_page_service.normalize_slug(slug)
    with status_page_service._PUBLIC_PAGE_CACHE_LOCK:
        return [
            key
            for key in status_page_service._PUBLIC_PAGE_CACHE
            if key[0] == normalized
        ]


def _resolver_returning_public_ip():
    def resolve(hostname, port):
        return ["93.184.216.34"]

    return resolve


def _mock_transport(status_code=200):
    return httpx.MockTransport(
        lambda request: httpx.Response(
            status_code,
            stream=httpx.ByteStream(b"ok"),
        )
    )


@pytest.mark.parametrize(
    ("configured", "expected"),
    [(0, 0), (15, 15), (30, 30), (120, 30)],
)
def test_public_cache_ttl_is_bounded_by_freshness_window(
    monkeypatch, configured, expected
):
    monkeypatch.setattr(
        status_page_service,
        "settings",
        SimpleNamespace(status_page_cache_ttl_seconds=configured),
    )
    assert status_page_service.public_status_page_cache_ttl_seconds() == expected


def test_public_snapshot_cache_within_ttl_reuses_snapshot(
    client, db_session, monkeypatch
):
    state = _set_public_status_clocks(monkeypatch)
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Cached", interval=60)
    _create_result(
        db_session, monitor, checked_at=FIXED_NOW - timedelta(seconds=30)
    )
    page = _create_page_directly(
        db_session,
        user,
        slug="cache-hit-status",
        monitor_ids=[monitor.id],
    )
    url = f"{BASE_URL}/public/{page.slug}"

    first = client.get(url)
    assert first.status_code == 200
    assert first.json()["is_stale"] is False

    state["monotonic"] = 5.0
    state["utcnow"] = FIXED_NOW + timedelta(seconds=60)
    second = client.get(url)
    assert second.status_code == 200
    assert second.headers["etag"] == first.headers["etag"]
    assert second.json() == first.json()
    assert _parse_datetime(second.json()["generated_at"]) == FIXED_NOW


def test_public_snapshot_cache_expiry_recomputes_freshness(
    client, db_session, monkeypatch
):
    state = _set_public_status_clocks(monkeypatch)
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Expiring", interval=60)
    _create_result(
        db_session, monitor, checked_at=FIXED_NOW - timedelta(seconds=30)
    )
    page = _create_page_directly(
        db_session,
        user,
        slug="cache-expiry-status",
        monitor_ids=[monitor.id],
    )
    url = f"{BASE_URL}/public/{page.slug}"

    first = client.get(url)
    assert first.status_code == 200
    assert first.json()["is_stale"] is False
    first_etag = first.headers["etag"]

    state["monotonic"] = 16.0
    state["utcnow"] = FIXED_NOW + timedelta(seconds=150)
    second = client.get(url)
    assert second.status_code == 200
    assert second.json()["is_stale"] is True
    assert _parse_datetime(second.json()["generated_at"]) == (
        FIXED_NOW + timedelta(seconds=150)
    )
    assert second.headers["etag"] != first_etag


def test_public_snapshot_cache_evicts_oldest_entries(
    client, db_session, monkeypatch
):
    monkeypatch.setattr(status_page_service, "_PUBLIC_PAGE_CACHE_MAX_ENTRIES", 2)
    user = _create_user(db_session)
    for slug in ("evict-a", "evict-b", "evict-c"):
        page = _create_page_directly(db_session, user, slug=slug, monitor_ids=[])
        assert client.get(f"{BASE_URL}/public/{page.slug}").status_code == 200

    with status_page_service._PUBLIC_PAGE_CACHE_LOCK:
        cached_slugs = [key[0] for key in status_page_service._PUBLIC_PAGE_CACHE]

    assert cached_slugs == ["evict-b", "evict-c"]


def test_public_snapshot_cache_purges_expired_entries(
    client, db_session, monkeypatch
):
    state = _set_public_status_clocks(monkeypatch)
    user = _create_user(db_session)
    page_a = _create_page_directly(
        db_session, user, slug="purge-a", monitor_ids=[]
    )
    page_b = _create_page_directly(
        db_session, user, slug="purge-b", monitor_ids=[]
    )

    assert client.get(f"{BASE_URL}/public/{page_a.slug}").status_code == 200
    assert client.get(f"{BASE_URL}/public/{page_b.slug}").status_code == 200
    assert _public_cache_keys_for("purge-a")
    assert _public_cache_keys_for("purge-b")

    state["monotonic"] = 16.0
    assert client.get(f"{BASE_URL}/public/{page_a.slug}").status_code == 200
    assert _public_cache_keys_for("purge-a")
    assert _public_cache_keys_for("purge-b") == []


def test_public_incident_offset_bound_is_enforced(client, db_session):
    user = _create_user(db_session)
    page = _create_page_directly(
        db_session, user, slug="offset-bound", monitor_ids=[]
    )
    url = f"{BASE_URL}/public/{page.slug}"
    max_offset = status_pages_api.MAX_INCIDENT_OFFSET

    assert client.get(url, params={"incident_offset": max_offset}).status_code == 200
    assert (
        client.get(url, params={"incident_offset": max_offset + 1}).status_code
        == 422
    )


def test_monitor_update_invalidates_public_snapshot(client, db_session):
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Pause")
    _create_result(db_session, monitor)
    page = _create_page_directly(
        db_session,
        user,
        slug="pause-invalidate",
        monitor_ids=[monitor.id],
    )

    assert client.get(f"{BASE_URL}/public/{page.slug}").status_code == 200
    assert _public_cache_keys_for("pause-invalidate")

    monitor_service.update_monitor_service(
        db_session, monitor.id, MonitorUpdate(status="paused"), user.id
    )
    assert _public_cache_keys_for("pause-invalidate") == []


def test_status_page_edit_unpublish_delete_invalidate_public_snapshot(
    client, db_session
):
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Lifecycle")
    _create_result(db_session, monitor)
    page = _create_page_directly(
        db_session,
        user,
        slug="lifecycle-invalidate",
        monitor_ids=[monitor.id],
    )
    url = f"{BASE_URL}/public/{page.slug}"

    assert client.get(url).status_code == 200
    assert _public_cache_keys_for("lifecycle-invalidate")
    status_page_service.update_status_page_service(
        db_session, page.id, StatusPageUpdate(name="Edited"), user.id
    )
    assert _public_cache_keys_for("lifecycle-invalidate") == []

    assert client.get(url).status_code == 200
    assert _public_cache_keys_for("lifecycle-invalidate")
    status_page_service.set_status_page_published_service(
        db_session, page.id, user.id, False
    )
    assert _public_cache_keys_for("lifecycle-invalidate") == []
    assert client.get(url).status_code == 404

    status_page_service.set_status_page_published_service(
        db_session, page.id, user.id, True
    )
    assert client.get(url).status_code == 200
    assert _public_cache_keys_for("lifecycle-invalidate")
    assert (
        status_page_service.delete_status_page_service(
            db_session, page.id, user.id
        )
        is True
    )
    assert _public_cache_keys_for("lifecycle-invalidate") == []
    assert client.get(url).status_code == 404


@pytest.mark.parametrize("status_code", [200, 500])
def test_committed_monitor_result_invalidates_public_snapshot(
    client, db_session, status_code
):
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Ingest")
    _create_result(db_session, monitor)
    page = _create_page_directly(
        db_session,
        user,
        slug=f"ingest-{status_code}",
        monitor_ids=[monitor.id],
    )

    assert client.get(f"{BASE_URL}/public/{page.slug}").status_code == 200
    assert _public_cache_keys_for(page.slug)

    check_monitor(
        db_session,
        monitor,
        resolver=_resolver_returning_public_ip(),
        transport=_mock_transport(status_code),
    )
    assert _public_cache_keys_for(page.slug) == []


def test_monitor_result_invalidates_only_its_status_pages(client, db_session):
    user = _create_user(db_session)
    checked = _create_monitor(db_session, user, name="Checked")
    other = _create_monitor(db_session, user, name="Other")
    _create_result(db_session, checked)
    _create_result(db_session, other)
    checked_page = _create_page_directly(
        db_session, user, slug="checked-page", monitor_ids=[checked.id]
    )
    other_page = _create_page_directly(
        db_session, user, slug="other-page", monitor_ids=[other.id]
    )

    assert client.get(f"{BASE_URL}/public/{checked_page.slug}").status_code == 200
    assert client.get(f"{BASE_URL}/public/{other_page.slug}").status_code == 200
    assert _public_cache_keys_for("checked-page")
    assert _public_cache_keys_for("other-page")

    check_monitor(
        db_session,
        checked,
        resolver=_resolver_returning_public_ip(),
        transport=_mock_transport(200),
    )
    assert _public_cache_keys_for("checked-page") == []
    assert _public_cache_keys_for("other-page")


def test_failed_monitor_commit_does_not_invalidate_public_snapshot(
    client, db_session, monkeypatch
):
    user = _create_user(db_session)
    monitor = _create_monitor(db_session, user, name="Failing")
    _create_result(db_session, monitor)
    page = _create_page_directly(
        db_session,
        user,
        slug="failed-commit",
        monitor_ids=[monitor.id],
    )

    assert client.get(f"{BASE_URL}/public/{page.slug}").status_code == 200
    assert _public_cache_keys_for("failed-commit")

    invalidations: list[str] = []
    monkeypatch.setattr(
        monitoring,
        "invalidate_public_status_page_cache_for_monitor",
        lambda *args, **kwargs: invalidations.append("invalidate"),
    )

    class FailingCommitSession:
        def add(self, obj):
            return None

        def commit(self):
            raise SQLAlchemyError("database unavailable")

        def rollback(self):
            return None

    with pytest.raises(SQLAlchemyError):
        check_monitor(
            FailingCommitSession(),
            monitor,
            resolver=_resolver_returning_public_ip(),
            transport=_mock_transport(200),
        )

    assert invalidations == []
    assert _public_cache_keys_for("failed-commit")
