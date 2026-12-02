from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import status
from sqlalchemy import select

from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.user import User


def _auth_user(db_session):
    return db_session.scalar(
        select(User).where(User.email == "auth_test@example.com")
    )


def _other_user(db_session):
    user = User(
        id=uuid4(),
        email=f"other-{uuid4()}@example.com",
        password_hash="test_hash",
    )
    db_session.add(user)
    db_session.flush()
    return user


def _monitor(db_session, user, *, name="API Monitor"):
    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name=name,
        url="https://example.com/health",
        interval=60,
        status="active",
    )
    db_session.add(monitor)
    db_session.flush()
    return monitor


def _incident(
    db_session,
    monitor,
    *,
    incident_status="OPEN",
    opened_at=None,
    resolved_at=None,
    failure_reason="HTTP status 500",
):
    now = datetime.now(timezone.utc)
    incident = Incident(
        id=uuid4(),
        monitor_id=monitor.id,
        status=incident_status,
        opened_at=opened_at or now,
        resolved_at=resolved_at,
        failure_reason=failure_reason,
    )
    db_session.add(incident)
    db_session.flush()
    return incident


def test_incident_list_contract_and_stable_order(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    first = _incident(
        db_session,
        monitor,
        incident_status="RESOLVED",
        opened_at=datetime.now(timezone.utc) - timedelta(minutes=5),
        resolved_at=datetime.now(timezone.utc) - timedelta(minutes=4),
    )
    second = _incident(db_session, monitor)

    response = authenticated_client.get("/api/v1/incidents/")

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert set(data) == {"items", "total", "limit", "offset"}
    assert data["total"] == 2
    assert data["limit"] == 10
    assert data["offset"] == 0
    assert [item["id"] for item in data["items"]] == [
        str(second.id),
        str(first.id),
    ]
    assert set(data["items"][0]) == {
        "id",
        "monitor_id",
        "status",
        "opened_at",
        "resolved_at",
        "failure_reason",
    }


def test_monitor_incident_list(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)

    response = authenticated_client.get(
        f"/api/v1/monitors/{monitor.id}/incidents"
    )

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["total"] == 1
    assert data["items"][0]["id"] == str(incident.id)
    assert data["items"][0]["monitor_id"] == str(monitor.id)


def test_incident_detail(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(
        db_session,
        monitor,
        incident_status="RESOLVED",
        resolved_at=datetime.now(timezone.utc),
    )

    response = authenticated_client.get(f"/api/v1/incidents/{incident.id}")

    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["id"] == str(incident.id)
    assert data["status"] == "RESOLVED"
    assert data["resolved_at"] is not None


def test_user_cannot_access_another_users_incidents(authenticated_client, db_session):
    other_user = _other_user(db_session)
    other_monitor = _monitor(db_session, other_user, name="Other Monitor")
    other_incident = _incident(db_session, other_monitor)

    list_response = authenticated_client.get("/api/v1/incidents/")
    detail_response = authenticated_client.get(
        f"/api/v1/incidents/{other_incident.id}"
    )
    monitor_response = authenticated_client.get(
        f"/api/v1/monitors/{other_monitor.id}/incidents"
    )

    assert list_response.status_code == status.HTTP_200_OK
    assert list_response.json()["total"] == 0
    assert detail_response.status_code == status.HTTP_404_NOT_FOUND
    assert detail_response.json() == {"detail": "Incident not found"}
    assert monitor_response.status_code == status.HTTP_404_NOT_FOUND
    assert monitor_response.json() == {"detail": "Monitor not found"}


def test_incident_pagination(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    now = datetime.now(timezone.utc)

    for index in range(3):
        is_open = index == 2
        _incident(
            db_session,
            monitor,
            incident_status="OPEN" if is_open else "RESOLVED",
            opened_at=now + timedelta(minutes=index),
            resolved_at=None if is_open else now + timedelta(minutes=index + 1),
        )

    first_page = authenticated_client.get(
        "/api/v1/incidents/?limit=2&offset=0"
    )
    second_page = authenticated_client.get(
        "/api/v1/incidents/?limit=2&offset=2"
    )

    assert first_page.status_code == status.HTTP_200_OK
    assert second_page.status_code == status.HTTP_200_OK
    assert first_page.json()["total"] == 3
    assert len(first_page.json()["items"]) == 2
    assert second_page.json()["offset"] == 2
    assert len(second_page.json()["items"]) == 1


def test_incident_status_filter(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    _incident(db_session, monitor, incident_status="OPEN")
    _incident(
        db_session,
        monitor,
        incident_status="RESOLVED",
        resolved_at=datetime.now(timezone.utc),
    )

    open_response = authenticated_client.get(
        "/api/v1/incidents/?status=OPEN"
    )
    resolved_response = authenticated_client.get(
        "/api/v1/incidents/?status=RESOLVED"
    )

    assert open_response.status_code == status.HTTP_200_OK
    assert resolved_response.status_code == status.HTTP_200_OK
    assert open_response.json()["total"] == 1
    assert open_response.json()["items"][0]["status"] == "OPEN"
    assert resolved_response.json()["total"] == 1
    assert resolved_response.json()["items"][0]["status"] == "RESOLVED"


def test_incident_filter_and_pagination_validation(authenticated_client):
    invalid_status = authenticated_client.get(
        "/api/v1/incidents/?status=UNKNOWN"
    )
    invalid_limit = authenticated_client.get(
        "/api/v1/incidents/?limit=0"
    )
    invalid_offset = authenticated_client.get(
        "/api/v1/incidents/?offset=-1"
    )

    assert invalid_status.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert invalid_limit.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert invalid_offset.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_missing_and_invalid_incident_ids(authenticated_client):
    missing = authenticated_client.get(f"/api/v1/incidents/{uuid4()}")
    invalid = authenticated_client.get("/api/v1/incidents/not-a-uuid")

    assert missing.status_code == status.HTTP_404_NOT_FOUND
    assert missing.json() == {"detail": "Incident not found"}
    assert invalid.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_unauthenticated_incident_access_rejected(client, db_session):
    response = client.get("/api/v1/incidents/")
    detail_response = client.get(f"/api/v1/incidents/{uuid4()}")

    assert response.status_code == status.HTTP_401_UNAUTHORIZED
    assert detail_response.status_code == status.HTTP_401_UNAUTHORIZED


def test_incident_status_cannot_be_mutated_directly(
    authenticated_client,
    db_session,
):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)

    create_response = authenticated_client.post(
        "/api/v1/incidents/",
        json={"monitor_id": str(monitor.id), "status": "RESOLVED"},
    )
    patch_response = authenticated_client.patch(
        f"/api/v1/incidents/{incident.id}",
        json={"status": "RESOLVED"},
    )
    delete_response = authenticated_client.delete(
        f"/api/v1/incidents/{incident.id}"
    )

    assert create_response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    assert patch_response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    assert delete_response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED
    assert incident.status == "OPEN"


def test_monitor_policy_defaults_and_validation(authenticated_client):
    defaults = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Default Policy Monitor",
            "url": "https://example.com",
            "interval": 60,
        },
    )

    assert defaults.status_code == status.HTTP_201_CREATED
    assert defaults.json()["failure_threshold"] == 3
    assert defaults.json()["recovery_threshold"] == 2

    custom = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Custom Policy Monitor",
            "url": "https://example.com",
            "interval": 60,
            "failure_threshold": 4,
            "recovery_threshold": 3,
        },
    )

    assert custom.status_code == status.HTTP_201_CREATED
    assert custom.json()["failure_threshold"] == 4
    assert custom.json()["recovery_threshold"] == 3

    invalid_low = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Invalid Low",
            "url": "https://example.com",
            "interval": 60,
            "failure_threshold": 0,
        },
    )
    invalid_high = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Invalid High",
            "url": "https://example.com",
            "interval": 60,
            "recovery_threshold": 101,
        },
    )

    assert invalid_low.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
    assert invalid_high.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT

    monitor_id = custom.json()["id"]
    patch = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"failure_threshold": 5},
    )
    invalid_patch = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"recovery_threshold": 0},
    )

    assert patch.status_code == status.HTTP_200_OK
    assert patch.json()["failure_threshold"] == 5
    assert invalid_patch.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT


def test_deleting_monitor_cascades_incidents(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)
    incident_id = str(incident.id)

    delete_response = authenticated_client.delete(
        f"/api/v1/monitors/{monitor.id}"
    )
    detail_response = authenticated_client.get(
        f"/api/v1/incidents/{incident_id}"
    )

    assert delete_response.status_code == status.HTTP_204_NO_CONTENT
    assert detail_response.status_code == status.HTTP_404_NOT_FOUND


def test_incident_timeline_combines_persisted_and_derived_events(
    authenticated_client,
    db_session,
):
    from app.models.monitor_result import MonitorResult

    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)

    opened_at = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    resolved_at = opened_at + timedelta(minutes=5)

    incident = _incident(
        db_session,
        monitor,
        incident_status="RESOLVED",
        opened_at=opened_at,
        resolved_at=resolved_at,
        failure_reason="HTTP status 503",
    )

    def add_result(minutes, status_code, is_success, error=None):
        result = MonitorResult(
            id=uuid4(),
            monitor_id=monitor.id,
            status_code=status_code,
            response_time_ms=120,
            is_success=is_success,
            error_message=error,
            checked_at=opened_at + timedelta(minutes=minutes),
        )
        db_session.add(result)
        return result

    first_failure = add_result(-3, 503, False, "HTTP status 503")
    second_failure = add_result(-2, 503, False, "HTTP status 503")
    third_failure = add_result(-1, 503, False, "HTTP status 503")
    add_result(1, 503, False, "HTTP status 503")
    recovery_one = add_result(2, 200, True, None)
    recovery_two = add_result(3, 200, True, None)
    db_session.flush()

    response = authenticated_client.get(
        f"/api/v1/incidents/{incident.id}/timeline"
    )

    assert response.status_code == status.HTTP_200_OK

    data = response.json()

    assert data["incident_id"] == str(incident.id)
    assert data["result_count"] == 6
    assert data["truncated"] is False
    assert [event["kind"] for event in data["events"]] == [
        "failed_check",
        "failed_check",
        "failed_check",
        "incident_opened",
        "check",
        "recovery_check",
        "recovery_check",
        "incident_resolved",
    ]
    assert data["events"][0]["source"] == "derived"
    assert data["events"][0]["result_id"] == str(first_failure.id)
    assert data["events"][2]["result_id"] == str(third_failure.id)
    assert data["events"][3]["source"] == "persisted"
    assert data["events"][3]["description"] == "HTTP status 503"
    assert data["events"][5]["result_id"] == str(recovery_one.id)
    assert data["events"][6]["result_id"] == str(recovery_two.id)
    assert data["events"][7]["source"] == "persisted"
    assert second_failure.id is not None


def test_incident_timeline_is_owner_scoped(authenticated_client, db_session):
    other_user = _other_user(db_session)
    other_monitor = _monitor(db_session, other_user, name="Other Timeline Monitor")
    incident = _incident(db_session, other_monitor)

    response = authenticated_client.get(
        f"/api/v1/incidents/{incident.id}/timeline"
    )

    assert response.status_code == status.HTTP_404_NOT_FOUND
    assert response.json() == {"detail": "Incident not found"}
