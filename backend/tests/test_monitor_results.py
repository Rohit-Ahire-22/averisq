from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.core.security import create_access_token
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.user import User


BASE_TIME = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
AUTH_EMAIL = "auth_test@example.com"
RESULT_FIELDS = {
    "id",
    "monitor_id",
    "status_code",
    "response_time_ms",
    "is_success",
    "error_message",
    "checked_at",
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
    name: str = "Results Monitor",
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
    checked_at: datetime,
    status_code: int | None = 200,
    response_time_ms: int = 100,
    is_success: bool = True,
    error_message: str | None = None,
) -> MonitorResult:
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor_id,
        status_code=status_code,
        response_time_ms=response_time_ms,
        is_success=is_success,
        error_message=error_message,
        checked_at=checked_at,
    )

    db_session.add(result)
    db_session.flush()

    return result


def count_results(db_session) -> int:
    return db_session.scalar(
        select(func.count())
        .select_from(MonitorResult)
    )


def result_ids(response) -> list[str]:
    return [item["id"] for item in response.json()["items"]]


def parse_datetime(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def test_get_monitor_results_returns_newest_first(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    oldest = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME - timedelta(minutes=2),
        status_code=204,
    )
    failed = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME - timedelta(minutes=1),
        status_code=None,
        is_success=False,
        error_message="Connection failed",
    )
    newest = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME,
        status_code=200,
        response_time_ms=321,
    )

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results"
    )

    assert response.status_code == 200

    data = response.json()

    assert set(data) == {"items", "total", "limit", "offset"}
    assert data["total"] == 3
    assert data["limit"] == 20
    assert data["offset"] == 0
    assert [item["id"] for item in data["items"]] == [
        str(newest.id),
        str(failed.id),
        str(oldest.id),
    ]

    newest_item = data["items"][0]

    assert set(newest_item) == RESULT_FIELDS
    assert UUID(newest_item["id"]) == newest.id
    assert UUID(newest_item["monitor_id"]) == monitor.id
    assert newest_item["status_code"] == 200
    assert newest_item["response_time_ms"] == 321
    assert newest_item["is_success"] is True
    assert newest_item["error_message"] is None
    assert parse_datetime(newest_item["checked_at"]) == BASE_TIME

    failed_item = data["items"][1]

    assert failed_item["status_code"] is None
    assert failed_item["is_success"] is False
    assert failed_item["error_message"] == "Connection failed"


def test_get_monitor_results_returns_empty_history(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results"
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 0,
        "limit": 20,
        "offset": 0,
    }


def test_get_monitor_results_uses_default_pagination(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    results = [
        create_result(
            db_session,
            monitor.id,
            checked_at=BASE_TIME + timedelta(seconds=index),
        )
        for index in range(12)
    ]

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 12
    assert data["limit"] == 20
    assert data["offset"] == 0
    assert len(data["items"]) == 12
    assert result_ids(response) == [
        str(results[index].id)
            for index in range(11, -1, -1)

    ]


def test_get_monitor_results_supports_limit_and_offset(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    results = [
        create_result(
            db_session,
            monitor.id,
            checked_at=BASE_TIME + timedelta(minutes=index),
        )
        for index in range(5)
    ]

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={"limit": 2, "offset": 1},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 5
    assert data["limit"] == 2
    assert data["offset"] == 1
    assert result_ids(response) == [
        str(results[3].id),
        str(results[2].id),
    ]


def test_get_monitor_results_accepts_maximum_limit(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    for index in range(3):
        create_result(
            db_session,
            monitor.id,
            checked_at=BASE_TIME + timedelta(seconds=index),
        )

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={"limit": 50},
    )

    assert response.status_code == 200

    data = response.json()

    assert data["total"] == 3
    assert data["limit"] == 50
    assert len(data["items"]) == 3


@pytest.mark.parametrize(
    "params",
    [
        {"limit": -1},
        {"limit": 0},
        {"limit": 51},
        {"offset": -1},
    ],
)
def test_get_monitor_results_rejects_invalid_pagination(
    authenticated_client,
    db_session,
    params,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params=params,
    )

    assert response.status_code == 422


def test_get_monitor_results_offset_beyond_history(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    for index in range(3):
        create_result(
            db_session,
            monitor.id,
            checked_at=BASE_TIME + timedelta(seconds=index),
        )

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={"offset": 10},
    )

    assert response.status_code == 200
    assert response.json() == {
        "items": [],
        "total": 3,
        "limit": 20,
        "offset": 10,
    }


def test_get_monitor_results_uses_stable_pagination_for_equal_timestamps(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    results = [
        create_result(
            db_session,
            monitor.id,
            checked_at=BASE_TIME,
        )
        for _ in range(3)
    ]
    expected_ids = [
        str(result.id)
        for result in sorted(
            results,
            key=lambda result: result.id,
            reverse=True,
        )
    ]

    first_response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={"limit": 2, "offset": 0},
    )
    second_response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={"limit": 2, "offset": 2},
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200

    first_ids = result_ids(first_response)
    second_ids = result_ids(second_response)

    assert first_ids == expected_ids[:2]
    assert second_ids == expected_ids[2:]
    assert set(first_ids).isdisjoint(second_ids)


def test_get_monitor_results_is_scoped_to_owner(client, db_session):
    user_a = create_user(db_session, "results_owner_a@example.com")
    user_b = create_user(db_session, "results_owner_b@example.com")
    monitor_a = create_monitor(db_session, user_a.id, "Owner A Monitor")
    monitor_b = create_monitor(db_session, user_b.id, "Owner B Monitor")
    result_a = create_result(
        db_session,
        monitor_a.id,
        checked_at=BASE_TIME,
    )
    result_b = create_result(
        db_session,
        monitor_b.id,
        checked_at=BASE_TIME,
    )
    token_a = create_access_token(user_a.id)
    token_b = create_access_token(user_b.id)

    client.headers.update({
        "Authorization": f"Bearer {token_a}"
    })

    owner_response = client.get(
        f"/api/v1/monitors/{monitor_a.id}/results"
    )
    cross_user_response = client.get(
        f"/api/v1/monitors/{monitor_b.id}/results"
    )

    assert owner_response.status_code == 200
    assert result_ids(owner_response) == [str(result_a.id)]
    assert owner_response.json()["total"] == 1
    assert cross_user_response.status_code == 404
    assert cross_user_response.json()["detail"] == "Monitor not found"

    client.headers.update({
        "Authorization": f"Bearer {token_b}"
    })

    other_owner_response = client.get(
        f"/api/v1/monitors/{monitor_b.id}/results"
    )
    reverse_cross_response = client.get(
        f"/api/v1/monitors/{monitor_a.id}/results"
    )

    assert other_owner_response.status_code == 200
    assert result_ids(other_owner_response) == [str(result_b.id)]
    assert reverse_cross_response.status_code == 404
    assert reverse_cross_response.json() == cross_user_response.json()


def test_get_monitor_results_is_scoped_to_requested_monitor(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    first_monitor = create_monitor(db_session, user.id, "First Monitor")
    second_monitor = create_monitor(db_session, user.id, "Second Monitor")

    first_result = create_result(
        db_session,
        first_monitor.id,
        checked_at=BASE_TIME,
        status_code=201,
        response_time_ms=111,
    )

    for index in range(3):
        create_result(
            db_session,
            second_monitor.id,
            checked_at=BASE_TIME + timedelta(minutes=index + 1),
        )

    response = authenticated_client.get(
        f"/api/v1/monitors/{first_monitor.id}/results"
    )

    assert response.status_code == 200

    data = response.json()

    assert set(data) == {"items", "total", "limit", "offset"}
    assert data["total"] == 1
    assert result_ids(response) == [str(first_result.id)]
    assert all(
        item["monitor_id"] == str(first_monitor.id)
        for item in data["items"]
    )


def test_get_monitor_results_returns_404_for_missing_monitor(
    authenticated_client,
):
    response = authenticated_client.get(
        f"/api/v1/monitors/{uuid4()}/results"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Monitor not found"


def test_get_monitor_results_rejects_invalid_monitor_id(
    authenticated_client,
):
    response = authenticated_client.get(
        "/api/v1/monitors/not-a-uuid/results"
    )

    assert response.status_code == 422


def test_get_monitor_results_requires_authentication(client):
    response = client.get(
        f"/api/v1/monitors/{uuid4()}/results"
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Not authenticated"


def test_get_monitor_results_does_not_create_results(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME,
    )
    count_before = count_results(db_session)

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results"
    )

    assert response.status_code == 200
    assert count_results(db_session) == count_before


def test_get_monitor_results_does_not_modify_results(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    result = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME,
        status_code=201,
        response_time_ms=123,
        is_success=False,
        error_message="Persisted failure",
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
        f"/api/v1/monitors/{monitor.id}/results"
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


def test_get_monitor_results_supports_filters(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)

    success = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME - timedelta(minutes=3),
        status_code=200,
    )
    server_error = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME - timedelta(minutes=2),
        status_code=503,
        is_success=False,
        error_message="HTTP status 503",
    )
    network_error = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME - timedelta(minutes=1),
        status_code=None,
        is_success=False,
        error_message="Request timed out",
    )
    create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME,
        status_code=302,
    )

    failed = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={"is_success": "false"},
    )
    server_errors = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={"status_class": "5xx"},
    )
    network_errors = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={"status_class": "network"},
    )
    dated = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results",
        params={
            "checked_after": (BASE_TIME - timedelta(minutes=3)).isoformat(),
            "checked_before": (BASE_TIME - timedelta(minutes=2)).isoformat(),
        },
    )

    assert failed.status_code == 200
    assert set(result_ids(failed)) == {str(server_error.id), str(network_error.id)}
    assert result_ids(server_errors) == [str(server_error.id)]
    assert result_ids(network_errors) == [str(network_error.id)]
    assert set(result_ids(dated)) == {str(success.id), str(server_error.id)}


def test_get_monitor_result_detail_returns_available_metadata(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    monitor = create_monitor(db_session, user.id)
    result = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME,
        status_code=None,
        response_time_ms=999,
        is_success=False,
        error_message="Request timed out",
    )

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results/{result.id}"
    )

    assert response.status_code == 200

    data = response.json()

    assert data["id"] == str(result.id)
    assert data["monitor_id"] == str(monitor.id)
    assert data["monitor_name"] == monitor.name
    assert data["monitor_url"] == monitor.url
    assert data["error_category"] == "timeout"
    assert data["response_time_ms"] == 999
    assert data["error_message"] == "Request timed out"


def test_get_monitor_result_detail_is_owner_scoped(
    authenticated_client,
    db_session,
):
    user = get_authenticated_user(db_session)
    other_user = create_user(db_session, "detail_owner@example.com")
    monitor = create_monitor(db_session, user.id)
    result = create_result(
        db_session,
        monitor.id,
        checked_at=BASE_TIME,
    )

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results/{result.id}"
    )
    missing = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/results/{uuid4()}"
    )
    other_monitor = create_monitor(db_session, other_user.id, "Other Monitor")

    cross_user = authenticated_client.get(
        f"/api/v1/monitors/{other_monitor.id}/results/{result.id}"
    )

    assert response.status_code == 200
    assert missing.status_code == 404
    assert cross_user.status_code == 404
