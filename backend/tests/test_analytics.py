from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.user import User
from app.schemas.analytics import AnalyticsRange
from app.services import monitoring
from app.services.analytics_service import get_dashboard_analytics_service
from app.services.notification_websocket import (
    notification_manager,
    publish_monitor_check_event,
)


BASE_TIME = datetime(2026, 1, 2, 12, 0, tzinfo=timezone.utc)
AUTH_EMAIL = "auth_test@example.com"

KPI_FIELDS = {
    "total_monitors",
    "enabled_monitors",
    "healthy_monitors",
    "degraded_monitors",
    "unhealthy_monitors",
    "monitors_without_data",
    "total_checks",
    "successful_checks",
    "failed_checks",
    "success_rate_percentage",
    "failure_rate_percentage",
    "uptime_percentage",
    "coverage_percentage",
    "average_response_time_ms",
    "p50_response_time_ms",
    "p95_response_time_ms",
    "paused_monitors",
    "unknown_health_monitors",
    "last_check_at",
    "insufficient_history",
}

BUCKET_FIELDS = {
    "bucket_start",
    "bucket_end",
    "total_checks",
    "successful_checks",
    "failed_checks",
    "success_rate_percentage",
    "average_response_time_ms",
    "min_response_time_ms",
    "max_response_time_ms",
    "p95_response_time_ms",
    "uptime_percentage",
    "insufficient_observations",
}

MONITOR_FIELDS = {
    "monitor_id",
    "name",
    "enabled",
    "health",
    "open_incidents",
    "total_checks",
    "successful_checks",
    "failed_checks",
    "success_rate_percentage",
    "average_response_time_ms",
    "uptime_percentage",
    "p50_response_time_ms",
    "p95_response_time_ms",
    "last_check_at",
    "insufficient_history",
}


def get_authenticated_user(db_session) -> User:
    return db_session.scalar(select(User).where(User.email == AUTH_EMAIL))


def create_user(db_session, email: str) -> User:
    user = User(id=uuid4(), email=email, password_hash="test_hash")
    db_session.add(user)
    db_session.flush()
    return user


def create_monitor(
    db_session,
    user_id,
    *,
    name: str = "Analytics Monitor",
    status: str = "active",
    failure_threshold: int = 3,
    recovery_threshold: int = 2,
) -> Monitor:
    monitor = Monitor(
        id=uuid4(),
        user_id=user_id,
        name=name,
        url="https://example.com/health",
        interval=60,
        status=status,
        failure_threshold=failure_threshold,
        recovery_threshold=recovery_threshold,
    )
    db_session.add(monitor)
    db_session.flush()
    return monitor


def create_result(
    db_session,
    monitor_id,
    *,
    is_success: bool,
    response_time_ms: int,
    checked_at: datetime,
) -> MonitorResult:
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor_id,
        status_code=200 if is_success else 500,
        response_time_ms=response_time_ms,
        is_success=is_success,
        error_message=None if is_success else "Request failed",
        checked_at=checked_at,
    )
    db_session.add(result)
    db_session.flush()
    return result


def test_dashboard_analytics_requires_authentication(client):
    response = client.get("/api/v1/analytics/dashboard")

    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


@pytest.mark.parametrize("range_key", ["12h", "", "24H"])
def test_dashboard_analytics_rejects_invalid_ranges(authenticated_client, range_key):
    response = authenticated_client.get(
        "/api/v1/analytics/dashboard",
        params={"range": range_key},
    )

    assert response.status_code == 422


def test_dashboard_analytics_returns_unavailable_values_for_empty_history(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    response = authenticated_client.get(
        "/api/v1/analytics/dashboard",
        params={"range": "24h"},
    )

    assert response.status_code == 200
    data = response.json()

    assert "from" in data
    assert "to" in data
    assert data["range"] == "24h"
    assert data["bucket_minutes"] == 5
    assert 288 <= len(data["series"]) <= 289
    assert set(data["kpis"]) == KPI_FIELDS
    assert set(data["series"][0]) == BUCKET_FIELDS
    assert set(data["monitors"][0]) == MONITOR_FIELDS

    kpis = data["kpis"]
    assert kpis["total_monitors"] == 1
    assert kpis["enabled_monitors"] == 1
    assert kpis["total_checks"] == 0
    assert kpis["successful_checks"] == 0
    assert kpis["failed_checks"] == 0
    assert kpis["success_rate_percentage"] is None
    assert kpis["failure_rate_percentage"] is None
    assert kpis["uptime_percentage"] is None
    assert kpis["coverage_percentage"] == 0.0
    assert kpis["average_response_time_ms"] is None
    assert kpis["p50_response_time_ms"] is None
    assert kpis["p95_response_time_ms"] is None
    assert kpis["paused_monitors"] == 0
    assert kpis["unknown_health_monitors"] == 1
    assert kpis["last_check_at"] is None
    assert kpis["insufficient_history"] is True

    assert data["monitors"][0]["health"] == "no_data"
    assert data["monitors"][0]["success_rate_percentage"] is None
    assert all(bucket["uptime_percentage"] is None for bucket in data["series"])
    assert all(bucket["total_checks"] == 0 for bucket in data["series"])


def test_dashboard_analytics_calculates_metrics_from_persisted_checks(
    db_session,
):
    user = create_user(db_session, "analytics_metrics@example.com")
    monitor = create_monitor(db_session, user.id)

    first_bucket = BASE_TIME - timedelta(minutes=90)
    second_bucket = BASE_TIME - timedelta(minutes=30)

    create_result(db_session, monitor.id, is_success=True, response_time_ms=100, checked_at=first_bucket)
    create_result(db_session, monitor.id, is_success=True, response_time_ms=200, checked_at=first_bucket)
    create_result(db_session, monitor.id, is_success=True, response_time_ms=300, checked_at=first_bucket)
    create_result(db_session, monitor.id, is_success=False, response_time_ms=999, checked_at=first_bucket)
    create_result(db_session, monitor.id, is_success=True, response_time_ms=200, checked_at=second_bucket)
    create_result(db_session, monitor.id, is_success=True, response_time_ms=400, checked_at=second_bucket)

    response = get_dashboard_analytics_service(
        db_session,
        user.id,
        AnalyticsRange.DAY,
        now=BASE_TIME,
    )

    assert response.range == AnalyticsRange.DAY
    assert response.range_start == BASE_TIME - timedelta(hours=24)
    assert response.range_end == BASE_TIME
    assert response.bucket_minutes == 5
    assert len(response.series) == 288

    kpis = response.kpis
    assert kpis.total_checks == 6
    assert kpis.successful_checks == 5
    assert kpis.failed_checks == 1
    assert kpis.success_rate_percentage == 83.33
    assert kpis.failure_rate_percentage == 16.67
    assert kpis.uptime_percentage == 50.0
    assert kpis.coverage_percentage == 0.69
    assert kpis.average_response_time_ms == 240.0
    assert kpis.p50_response_time_ms == 200.0
    assert kpis.p95_response_time_ms == 380.0
    assert kpis.last_check_at == second_bucket
    assert kpis.insufficient_history is False

    first_index = next(
        index
        for index, bucket in enumerate(response.series)
        if bucket.bucket_start == first_bucket
    )
    second_index = next(
        index
        for index, bucket in enumerate(response.series)
        if bucket.bucket_start == second_bucket
    )

    assert response.series[0].uptime_percentage is None
    assert response.series[0].average_response_time_ms is None
    assert response.series[first_index].uptime_percentage == 0.0
    assert response.series[first_index].success_rate_percentage == 75.0
    assert response.series[first_index].min_response_time_ms == 100.0
    assert response.series[first_index].max_response_time_ms == 300.0
    assert response.series[first_index].insufficient_observations is False
    assert response.series[second_index].uptime_percentage == 100.0
    assert response.series[second_index].total_checks == 2
    assert response.series[0].insufficient_observations is True

    assert response.monitors[0].health == "healthy"
    assert response.monitors[0].success_rate_percentage == 83.33
    assert response.monitors[0].open_incidents == 0


def test_dashboard_analytics_ignores_other_users_and_inactive_monitors(
    db_session,
):
    user = create_user(db_session, "analytics_owner@example.com")
    other_user = create_user(db_session, "analytics_other@example.com")
    monitor = create_monitor(db_session, user.id)
    inactive_monitor = create_monitor(db_session, user.id, status="paused", name="Paused")
    other_monitor = create_monitor(db_session, other_user.id, name="Other user")

    create_result(db_session, monitor.id, is_success=True, response_time_ms=100, checked_at=BASE_TIME - timedelta(minutes=90))
    create_result(db_session, inactive_monitor.id, is_success=False, response_time_ms=100, checked_at=BASE_TIME - timedelta(minutes=90))
    create_result(db_session, other_monitor.id, is_success=True, response_time_ms=100, checked_at=BASE_TIME - timedelta(minutes=90))

    response = get_dashboard_analytics_service(
        db_session,
        user.id,
        AnalyticsRange.DAY,
        now=BASE_TIME,
    )

    assert response.kpis.total_monitors == 2
    assert response.kpis.enabled_monitors == 1
    assert response.kpis.total_checks == 2
    assert response.kpis.successful_checks == 1
    assert response.kpis.failed_checks == 1
    assert response.kpis.success_rate_percentage == 50.0
    assert response.kpis.uptime_percentage == 0.0
    assert response.kpis.insufficient_history is True
    assert response.kpis.paused_monitors == 1
    assert response.kpis.unknown_health_monitors == 0

    by_name = {item.name: item for item in response.monitors}
    assert by_name["Analytics Monitor"].health == "healthy"
    assert by_name["Paused"].health == "paused"
    assert by_name["Paused"].total_checks == 1
    assert by_name["Paused"].enabled is False
    assert "Other user" not in by_name


def test_dashboard_analytics_marks_no_data_monitor_with_open_incident_as_no_data(
    db_session,
):
    user = create_user(db_session, "analytics_incident@example.com")
    monitor = create_monitor(db_session, user.id)

    incident = Incident(
        id=uuid4(),
        monitor_id=monitor.id,
        status="OPEN",
        opened_at=BASE_TIME - timedelta(minutes=10),
        failure_reason="Connection failed",
    )
    db_session.add(incident)
    db_session.flush()

    response = get_dashboard_analytics_service(
        db_session,
        user.id,
        AnalyticsRange.DAY,
        now=BASE_TIME,
    )

    assert response.monitors[0].health == "no_data"
    assert response.monitors[0].open_incidents == 1
    assert response.kpis.unhealthy_monitors == 0
    assert response.kpis.monitors_without_data == 1


def test_publish_monitor_check_event_sanitizes_error_message():
    check_id = uuid4()
    monitor_id = uuid4()
    user_id = uuid4()

    publish = Mock(return_value=True)

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(notification_manager, "publish_to_user", publish)

        result = publish_monitor_check_event(
            user_id,
            result_id=check_id,
            monitor_id=monitor_id,
            monitor_name="Example",
            checked_at=BASE_TIME,
            is_success=False,
            status_code=None,
            response_time_ms=250,
            error_message="password=hunter2 at https://example.com/health",
        )

    assert result is True
    assert publish.call_args.args[0] == user_id
    message = publish.call_args.args[1]
    assert message["type"] == "monitor.check.created"
    assert message["data"]["event_id"] == str(check_id)
    assert message["data"]["monitor_id"] == str(monitor_id)
    assert message["data"]["response_time_ms"] == 250
    assert "password=[REDACTED]" in message["data"]["error_message"]
    assert "example.com" not in message["data"]["error_message"]


def test_check_monitor_publishes_event_after_commit(monkeypatch):
    calls: list[str] = []

    class OrderRecordingSession:
        def __init__(self) -> None:
            self.added: list[object] = []

        def add(self, obj: object) -> None:
            self.added.append(obj)

        def commit(self) -> None:
            calls.append("commit")

        def refresh(self, obj: object) -> None:
            calls.append("refresh")

        def rollback(self) -> None:
            calls.append("rollback")

    monitor = Monitor(
        id=uuid4(),
        user_id=uuid4(),
        name="Example",
        url="https://example.com/health",
        interval=60,
        status="active",
    )
    db = OrderRecordingSession()

    def resolver(hostname: str, port: int) -> list[str]:
        return ["93.184.216.34"]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=httpx.ByteStream(b"ok"))

    def publish(*args, **kwargs) -> bool:
        calls.append("publish")
        return True

    monkeypatch.setattr(monitoring, "publish_monitor_check_event", publish)

    result = monitoring.check_monitor(
        db,
        monitor,
        resolver=resolver,
        transport=httpx.MockTransport(handler),
    )

    assert result.is_success is True
    assert calls == ["commit", "refresh", "publish"]


@pytest.mark.parametrize(
    ("range_key", "bucket_minutes", "bucket_count", "first_start", "last_start"),
    [
        (
            "24h",
            5,
            288,
            BASE_TIME - timedelta(hours=24),
            BASE_TIME - timedelta(minutes=5),
        ),
        (
            "7d",
            60,
            168,
            BASE_TIME - timedelta(days=7),
            BASE_TIME - timedelta(minutes=60),
        ),
        (
            "30d",
            1440,
            31,
            datetime(2025, 12, 3, tzinfo=timezone.utc),
            datetime(2026, 1, 2, tzinfo=timezone.utc),
        ),
    ],
)
def test_dashboard_analytics_uses_fine_grained_utc_buckets(
    authenticated_client,
    db_session,
    range_key,
    bucket_minutes,
    bucket_count,
    first_start,
    last_start,
):
    user = get_authenticated_user(db_session)

    response = get_dashboard_analytics_service(
        db_session,
        user.id,
        AnalyticsRange(range_key),
        now=BASE_TIME,
    )

    assert response.bucket_minutes == bucket_minutes
    assert len(response.series) == bucket_count
    assert response.series[0].bucket_start == first_start
    assert response.series[-1].bucket_start == last_start


def test_dashboard_analytics_respects_exact_range_boundaries(authenticated_client, db_session):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    range_start = BASE_TIME - timedelta(hours=24)
    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=100,
        checked_at=range_start,
    )
    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=999,
        checked_at=BASE_TIME,
    )

    response = get_dashboard_analytics_service(
        db_session,
        user.id,
        AnalyticsRange.DAY,
        now=BASE_TIME,
    )

    assert response.kpis.total_checks == 1
    assert response.kpis.last_check_at == range_start


def test_dashboard_analytics_aggregates_multiple_checks_in_current_bucket(
    authenticated_client, db_session
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=100,
        checked_at=BASE_TIME - timedelta(minutes=3),
    )
    create_result(
        db_session,
        monitor.id,
        is_success=False,
        response_time_ms=900,
        checked_at=BASE_TIME - timedelta(minutes=1),
    )

    response = get_dashboard_analytics_service(
        db_session,
        user.id,
        AnalyticsRange.DAY,
        now=BASE_TIME,
    )
    current = response.series[-1]

    assert current.bucket_start == BASE_TIME - timedelta(minutes=5)
    assert current.bucket_end == BASE_TIME
    assert current.total_checks == 2
    assert current.successful_checks == 1
    assert current.failed_checks == 1
    assert current.average_response_time_ms == 100.0
    assert current.p95_response_time_ms == 100.0
    assert current.uptime_percentage == 0.0


def test_check_monitor_publishes_failed_check_event_after_commit(monkeypatch):
    calls: list[str] = []
    published: dict = {}

    class OrderRecordingSession:
        def add(self, obj: object) -> None:
            return None

        def commit(self) -> None:
            calls.append("commit")

        def refresh(self, obj: object) -> None:
            calls.append("refresh")

        def rollback(self) -> None:
            calls.append("rollback")

    monitor = Monitor(
        id=uuid4(),
        user_id=uuid4(),
        name="Failing Example",
        url="https://example.com/health",
        interval=60,
        status="active",
    )

    def resolver(hostname: str, port: int) -> list[str]:
        return ["93.184.216.34"]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, stream=httpx.ByteStream(b"unavailable"))

    def publish(*args, **kwargs) -> bool:
        calls.append("publish")
        published.update(kwargs)
        return True

    monkeypatch.setattr(monitoring, "publish_monitor_check_event", publish)

    result = monitoring.check_monitor(
        OrderRecordingSession(),
        monitor,
        resolver=resolver,
        transport=httpx.MockTransport(handler),
    )

    assert result.is_success is False
    assert calls == ["commit", "refresh", "publish"]
    assert published["is_success"] is False
    assert published["status_code"] == 503
    assert published["response_time_ms"] >= 0


def test_check_monitor_does_not_publish_when_commit_fails(monkeypatch):
    published = []

    class FailingSession:
        def add(self, obj: object) -> None:
            return None

        def commit(self) -> None:
            raise RuntimeError("database unavailable")

        def rollback(self) -> None:
            return None

    monitor = Monitor(
        id=uuid4(),
        user_id=uuid4(),
        name="Example",
        url="https://example.com/health",
        interval=60,
        status="active",
    )

    def resolver(hostname: str, port: int) -> list[str]:
        return ["93.184.216.34"]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=httpx.ByteStream(b"ok"))

    monkeypatch.setattr(
        monitoring,
        "publish_monitor_check_event",
        lambda *args, **kwargs: published.append((args, kwargs)),
    )

    with pytest.raises(RuntimeError, match="database unavailable"):
        monitoring.check_monitor(
            FailingSession(),
            monitor,
            resolver=resolver,
            transport=httpx.MockTransport(handler),
        )

    assert published == []


def test_recent_checks_endpoint_returns_owned_checks_chronologically(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    other_user = create_user(db_session, "recent_other@example.com")
    monitor = create_monitor(db_session, user.id, name="Primary")
    other_monitor = create_monitor(db_session, other_user.id, name="Other")

    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=120,
        checked_at=BASE_TIME - timedelta(minutes=5),
    )
    failure = create_result(
        db_session,
        monitor.id,
        is_success=False,
        response_time_ms=240,
        checked_at=BASE_TIME - timedelta(minutes=1),
    )
    create_result(
        db_session,
        other_monitor.id,
        is_success=True,
        response_time_ms=10,
        checked_at=BASE_TIME,
    )

    response = authenticated_client.get(
        "/api/v1/analytics/recent-checks",
        params={"limit": 10},
    )

    assert response.status_code == 200
    checks = response.json()["checks"]
    assert len(checks) == 2
    assert [item["response_time_ms"] for item in checks] == [120, 240]
    assert [item["is_success"] for item in checks] == [True, False]
    assert checks[-1]["check_id"] == str(failure.id)
    assert checks[-1]["monitor_name"] == "Primary"
    assert checks[-1]["endpoint"] == "https://example.com"
    assert checks[-1]["error_message"] == "Request failed"
    assert all(item["monitor_name"] != "Other" for item in checks)


def test_recent_checks_endpoint_limits_to_newest_checks(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=100,
        checked_at=BASE_TIME - timedelta(minutes=5),
    )
    newest = create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=200,
        checked_at=BASE_TIME - timedelta(minutes=1),
    )

    response = authenticated_client.get(
        "/api/v1/analytics/recent-checks",
        params={"limit": 1},
    )

    assert response.status_code == 200
    checks = response.json()["checks"]
    assert len(checks) == 1
    assert checks[0]["check_id"] == str(newest.id)


def test_monitor_analytics_returns_scoped_contract(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    now = datetime.now(timezone.utc)
    monitor = create_monitor(db_session, user.id, name="Scoped Monitor")
    other_monitor = create_monitor(db_session, user.id, name="Other Monitor")

    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=100,
        checked_at=now - timedelta(minutes=10),
    )
    failure = create_result(
        db_session,
        monitor.id,
        is_success=False,
        response_time_ms=500,
        checked_at=now - timedelta(minutes=5),
    )
    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=300,
        checked_at=now - timedelta(minutes=1),
    )
    create_result(
        db_session,
        other_monitor.id,
        is_success=True,
        response_time_ms=9999,
        checked_at=now - timedelta(minutes=2),
    )

    response = authenticated_client.get(
        f"/api/v1/analytics/monitors/{monitor.id}",
        params={"range": "24h"},
    )

    assert response.status_code == 200
    data = response.json()
    assert data["monitor"]["monitor_id"] == str(monitor.id)
    assert data["monitor"]["name"] == "Scoped Monitor"
    assert data["monitor"]["health"] == "degraded"
    assert data["kpis"]["failed_checks"] == 1
    assert data["kpis"]["latest_response_time_ms"] == 300.0
    assert datetime.fromisoformat(
        data["kpis"]["last_failed_check_at"]
    ) == failure.checked_at
    assert data["kpis"]["consecutive_failures"] == 0
    assert data["kpis"]["consecutive_successes"] == 1
    assert data["kpis"]["recovery_progress_percentage"] == 50.0
    assert data["kpis"]["failure_threshold"] == 3
    assert data["kpis"]["recovery_threshold"] == 2
    assert [item["response_time_ms"] for item in data["recent_checks"]] == [100, 500, 300]
    assert all(item["monitor_id"] == str(monitor.id) for item in data["recent_checks"])
    assert data["recent_checks"][1]["error_message"] == "Request failed"
    assert data["recent_checks"][0]["endpoint"] == "https://example.com"
    assert "current_health" in data["definitions"]


def test_monitor_analytics_returns_not_found_for_other_users_monitor(
    authenticated_client,
    db_session,
):
    other_user = create_user(db_session, "monitor_analytics_other@example.com")
    other_monitor = create_monitor(db_session, other_user.id, name="Foreign")

    response = authenticated_client.get(
        f"/api/v1/analytics/monitors/{other_monitor.id}",
        params={"range": "24h"},
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Monitor not found"}


def test_recent_checks_endpoint_filters_by_monitor_id(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id, name="Wanted")
    other_monitor = create_monitor(db_session, user.id, name="Unwanted")

    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=100,
        checked_at=BASE_TIME - timedelta(minutes=3),
    )
    create_result(
        db_session,
        other_monitor.id,
        is_success=True,
        response_time_ms=200,
        checked_at=BASE_TIME - timedelta(minutes=2),
    )

    response = authenticated_client.get(
        "/api/v1/analytics/recent-checks",
        params={"monitor_id": str(monitor.id), "limit": 10},
    )

    assert response.status_code == 200
    checks = response.json()["checks"]
    assert len(checks) == 1
    assert checks[0]["monitor_name"] == "Wanted"
    assert checks[0]["response_time_ms"] == 100


def test_dashboard_health_states_follow_current_streaks(authenticated_client, db_session):
    user = get_authenticated_user(db_session)
    now = datetime.now(timezone.utc)
    recovering = create_monitor(
        db_session,
        user.id,
        name="Recovering",
        recovery_threshold=3,
    )
    failing = create_monitor(db_session, user.id, name="Failing", failure_threshold=2)
    healthy = create_monitor(db_session, user.id, name="Healthy")
    paused = create_monitor(db_session, user.id, name="Paused", status="paused")

    for offset, is_success in ((10, False), (5, True), (1, True)):
        create_result(
            db_session,
            recovering.id,
            is_success=is_success,
            response_time_ms=100,
            checked_at=now - timedelta(minutes=offset),
        )
    for offset in (5, 1):
        create_result(
            db_session,
            failing.id,
            is_success=False,
            response_time_ms=100,
            checked_at=now - timedelta(minutes=offset),
        )
    create_result(
        db_session,
        healthy.id,
        is_success=True,
        response_time_ms=100,
        checked_at=now - timedelta(minutes=1),
    )

    response = authenticated_client.get(
        "/api/v1/analytics/dashboard",
        params={"range": "24h"},
    )

    assert response.status_code == 200
    data = response.json()
    by_name = {item["name"]: item for item in data["monitors"]}
    assert by_name["Recovering"]["health"] == "degraded"
    assert by_name["Failing"]["health"] == "unhealthy"
    assert by_name["Healthy"]["health"] == "healthy"
    assert by_name["Paused"]["health"] == "paused"
    assert data["kpis"]["healthy_monitors"] == 1
    assert data["kpis"]["degraded_monitors"] == 1
    assert data["kpis"]["unhealthy_monitors"] == 1
    assert data["kpis"]["paused_monitors"] == 1


def test_dashboard_publishes_metric_definitions(authenticated_client, db_session):
    response = authenticated_client.get(
        "/api/v1/analytics/dashboard",
        params={"range": "24h"},
    )

    assert response.status_code == 200
    definitions = response.json()["definitions"]
    assert set(definitions) == {
        "success_rate",
        "failure_rate",
        "uptime",
        "average_response_time_ms",
        "p50_response_time_ms",
        "p95_response_time_ms",
        "insufficient_history",
        "data_complete",
        "bucket_strategy",
        "current_health",
    }
    assert "excluded" in definitions["average_response_time_ms"]
    assert "underlying" in definitions["p95_response_time_ms"]
    assert "recovered" in definitions["current_health"]
