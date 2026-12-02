from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.user import User


BASE_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
AUTH_EMAIL = "auth_test@example.com"
STATISTICS_FIELDS = {
    "total_checks",
    "successful_checks",
    "failed_checks",
    "success_rate_percentage",
    "average_response_time_ms",
}


def get_authenticated_user(db_session) -> User:
    return db_session.scalar(
        select(User).where(User.email == AUTH_EMAIL)
    )


def create_user(db_session, email: str) -> User:
    user = User(
        id=uuid4(),
        email=email,
        password_hash="test_hash",
    )

    db_session.add(user)
    db_session.flush()

    return user


def create_monitor(
    db_session,
    user_id: UUID,
    name: str = "Statistics Monitor",
) -> Monitor:
    monitor = Monitor(
        id=uuid4(),
        user_id=user_id,
        name=name,
        url="https://example.com",
        interval=60,
        status="active",
    )

    db_session.add(monitor)
    db_session.flush()

    return monitor


def create_result(
    db_session,
    monitor_id: UUID,
    *,
    is_success: bool = True,
    response_time_ms: int = 100,
) -> MonitorResult:
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor_id,
        status_code=200 if is_success else None,
        response_time_ms=response_time_ms,
        is_success=is_success,
        error_message=None if is_success else "Connection failed",
        checked_at=BASE_TIME,
    )

    db_session.add(result)
    db_session.flush()

    return result


def count_results(db_session) -> int:
    return db_session.scalar(
        select(func.count())
        .select_from(MonitorResult)
    )


def test_get_monitor_statistics_requires_authentication(client):
    response = client.get(
        f"/api/v1/monitors/{uuid4()}/statistics"
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


def test_get_monitor_statistics_returns_zeroes_for_empty_history(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/statistics"
    )

    assert response.status_code == 200

    data = response.json()

    assert set(data) == STATISTICS_FIELDS
    assert data == {
        "total_checks": 0,
        "successful_checks": 0,
        "failed_checks": 0,
        "success_rate_percentage": 0.0,
        "average_response_time_ms": None,
    }


def test_get_monitor_statistics_returns_mixed_result_metrics(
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
    )
    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=200,
    )
    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=300,
    )
    create_result(
        db_session,
        monitor.id,
        is_success=False,
        response_time_ms=400,
    )
    create_result(
        db_session,
        monitor.id,
        is_success=False,
        response_time_ms=500,
    )

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/statistics"
    )

    assert response.status_code == 200

    data = response.json()

    assert set(data) == STATISTICS_FIELDS
    assert data["total_checks"] == 5
    assert data["successful_checks"] == 3
    assert data["failed_checks"] == 2
    assert data["success_rate_percentage"] == 60.0
    assert data["average_response_time_ms"] == 300.0
    assert isinstance(data["success_rate_percentage"], float)
    assert isinstance(data["average_response_time_ms"], float)


@pytest.mark.parametrize(
    ("successful_checks", "failed_checks", "expected_rate"),
    [
        (2, 1, 66.67),
        (1, 31, 3.13),
    ],
)
def test_get_monitor_statistics_rounds_success_rate(
    authenticated_client,
    db_session,
    successful_checks,
    failed_checks,
    expected_rate,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    for _ in range(successful_checks):
        create_result(db_session, monitor.id, is_success=True)

    for _ in range(failed_checks):
        create_result(db_session, monitor.id, is_success=False)

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/statistics"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total_checks"] == successful_checks + failed_checks
    assert data["successful_checks"] == successful_checks
    assert data["failed_checks"] == failed_checks
    assert data["success_rate_percentage"] == expected_rate


def test_get_monitor_statistics_averages_persisted_response_times(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=10,
    )
    create_result(
        db_session,
        monitor.id,
        is_success=False,
        response_time_ms=20,
    )
    create_result(
        db_session,
        monitor.id,
        is_success=True,
        response_time_ms=30,
    )
    create_result(
        db_session,
        monitor.id,
        is_success=False,
        response_time_ms=40,
    )

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/statistics"
    )

    assert response.status_code == 200
    assert response.json()["average_response_time_ms"] == 25.0


def test_monitor_result_response_time_is_non_nullable():
    assert MonitorResult.__table__.c.response_time_ms.nullable is False


def test_get_monitor_statistics_is_scoped_to_requested_monitor(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    first_monitor = create_monitor(db_session, user.id, "First Monitor")
    second_monitor = create_monitor(db_session, user.id, "Second Monitor")

    create_result(
        db_session,
        first_monitor.id,
        is_success=True,
        response_time_ms=10,
    )

    for _ in range(10):
        create_result(
            db_session,
            second_monitor.id,
            is_success=False,
            response_time_ms=999,
        )

    first_response = authenticated_client.get(
        f"/api/v1/monitors/{first_monitor.id}/statistics"
    )
    second_response = authenticated_client.get(
        f"/api/v1/monitors/{second_monitor.id}/statistics"
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first_data = first_response.json()
    second_data = second_response.json()

    assert first_data["total_checks"] == 1
    assert first_data["successful_checks"] == 1
    assert first_data["failed_checks"] == 0
    assert first_data["success_rate_percentage"] == 100.0
    assert first_data["average_response_time_ms"] == 10.0

    assert second_data["total_checks"] == 10
    assert second_data["successful_checks"] == 0
    assert second_data["failed_checks"] == 10
    assert second_data["success_rate_percentage"] == 0.0
    assert second_data["average_response_time_ms"] == 999.0


def test_get_monitor_statistics_returns_404_for_non_owner(
    client,
    db_session,
):
    user_a = create_user(db_session, "statistics_owner_a@example.com")
    user_b = create_user(db_session, "statistics_owner_b@example.com")
    monitor = create_monitor(db_session, user_a.id)
    create_result(db_session, monitor.id, is_success=True)
    token_b = create_access_token(user_b.id)

    client.headers.update({
        "Authorization": f"Bearer {token_b}"
    })

    response = client.get(
        f"/api/v1/monitors/{monitor.id}/statistics"
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Monitor not found"}


def test_get_monitor_statistics_returns_404_for_missing_monitor(
    authenticated_client,
):
    response = authenticated_client.get(
        f"/api/v1/monitors/{uuid4()}/statistics"
    )

    assert response.status_code == 404
    assert response.json() == {"detail": "Monitor not found"}


def test_get_monitor_statistics_rejects_invalid_monitor_id(
    authenticated_client,
):
    response = authenticated_client.get(
        "/api/v1/monitors/not-a-uuid/statistics"
    )

    assert response.status_code == 422


def test_get_monitor_statistics_does_not_create_results(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    create_result(db_session, monitor.id, is_success=True)
    count_before = count_results(db_session)

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/statistics"
    )

    assert response.status_code == 200
    assert count_results(db_session) == count_before


def test_get_monitor_statistics_does_not_modify_results(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    result = create_result(
        db_session,
        monitor.id,
        is_success=False,
        response_time_ms=321,
    )
    result_id = result.id
    count_before = count_results(db_session)
    snapshot_before = (
        result.monitor_id,
        result.status_code,
        result.response_time_ms,
        result.is_success,
        result.error_message,
        result.checked_at,
    )

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/statistics"
    )

    assert response.status_code == 200

    db_session.expire_all()
    persisted = db_session.get(MonitorResult, result_id)

    assert persisted is not None
    assert count_results(db_session) == count_before
    assert (
        persisted.monitor_id,
        persisted.status_code,
        persisted.response_time_ms,
        persisted.is_success,
        persisted.error_message,
        persisted.checked_at,
    ) == snapshot_before
