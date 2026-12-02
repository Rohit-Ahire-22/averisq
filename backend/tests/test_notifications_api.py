from datetime import datetime, timezone
from uuid import uuid4

from fastapi import status
from sqlalchemy import select

from app.core.security import create_access_token
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.notification import NotificationDelivery, NotificationEvent
from app.models.user import User


def _auth_user(db_session):
    return db_session.scalar(select(User).where(User.email == "auth_test@example.com"))


def _other_user(db_session):
    user = User(id=uuid4(), email=f"other-n-{uuid4()}@example.com", password_hash="x")
    db_session.add(user)
    db_session.flush()
    return user


def _monitor(db_session, user, name="N API"):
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


def _incident(db_session, monitor):
    incident = Incident(
        id=uuid4(),
        monitor_id=monitor.id,
        status="OPEN",
        opened_at=datetime.now(timezone.utc),
        failure_reason="HTTP 500",
    )
    db_session.add(incident)
    db_session.flush()
    return incident


def _event(db_session, user, monitor, incident, event_type="INCIDENT_OPENED", created_at=None):
    event = NotificationEvent(
        id=uuid4(),
        user_id=user.id,
        monitor_id=monitor.id,
        incident_id=incident.id,
        event_type=event_type,
        monitor_name=monitor.name,
        failure_reason=incident.failure_reason,
        idempotency_key=f"{incident.id}:{event_type}",
        created_at=created_at or datetime.now(timezone.utc),
    )
    db_session.add(event)
    db_session.flush()
    delivery = NotificationDelivery(
        id=uuid4(),
        event_id=event.id,
        provider="dry-run",
        status="DELIVERED",
        attempt_count=1,
        max_attempts=5,
        delivered_at=datetime.now(timezone.utc),
        provider_reference=f"dry-run:{event.id}",
    )
    db_session.add(delivery)
    db_session.flush()
    return event, delivery


def test_notification_list_contract_and_order(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)
    t1 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    t2 = datetime(2026, 1, 2, tzinfo=timezone.utc)
    e1, _ = _event(db_session, user, monitor, incident, "INCIDENT_OPENED", created_at=t1)
    e2, _ = _event(db_session, user, monitor, incident, "INCIDENT_RESOLVED", created_at=t2)

    response = authenticated_client.get("/api/v1/notifications/")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert set(data) == {"items", "total", "limit", "offset"}
    assert data["total"] == 2
    assert [item["id"] for item in data["items"]] == [str(e2.id), str(e1.id)]
    assert set(data["items"][0]) == {
        "id",
        "monitor_id",
        "incident_id",
        "event_type",
        "created_at",
        "monitor_name",
        "failure_reason",
        "read_at",
        "is_read",
    }
    assert data["items"][0]["read_at"] is None
    assert data["items"][0]["is_read"] is False


def test_notification_detail_includes_deliveries(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)
    event, delivery = _event(db_session, user, monitor, incident)

    response = authenticated_client.get(f"/api/v1/notifications/{event.id}")
    assert response.status_code == status.HTTP_200_OK
    data = response.json()
    assert data["id"] == str(event.id)
    assert data["read_at"] is None
    assert data["is_read"] is False
    assert len(data["deliveries"]) == 1
    d = data["deliveries"][0]
    assert d["id"] == str(delivery.id)
    assert d["provider"] == "dry-run"
    assert d["status"] == "DELIVERED"
    assert d["provider_reference"] == f"dry-run:{event.id}"


def test_notification_ownership_scoping(authenticated_client, db_session, client):
    user = _auth_user(db_session)
    other = _other_user(db_session)
    monitor = _monitor(db_session, other, name="Other")
    incident = _incident(db_session, monitor)
    event, _ = _event(db_session, other, monitor, incident)

    list_resp = authenticated_client.get("/api/v1/notifications/")
    assert list_resp.status_code == status.HTTP_200_OK
    assert list_resp.json()["total"] == 0

    detail_resp = authenticated_client.get(f"/api/v1/notifications/{event.id}")
    assert detail_resp.status_code == status.HTTP_404_NOT_FOUND

    # sanity: other user can see their own
    token = create_access_token(other.id)
    client.headers.update({"Authorization": f"Bearer {token}"})
    own = client.get("/api/v1/notifications/")
    assert own.status_code == status.HTTP_200_OK
    assert own.json()["total"] == 1


def test_notification_filters(authenticated_client, db_session):
    user = _auth_user(db_session)
    m1 = _monitor(db_session, user, name="M1")
    m2 = _monitor(db_session, user, name="M2")
    i1 = _incident(db_session, m1)
    i2 = _incident(db_session, m2)
    e1, _ = _event(db_session, user, m1, i1, "INCIDENT_OPENED")
    _e2, _ = _event(db_session, user, m2, i2, "INCIDENT_RESOLVED")

    by_type = authenticated_client.get("/api/v1/notifications/?event_type=INCIDENT_OPENED")
    assert by_type.status_code == status.HTTP_200_OK
    assert [i["id"] for i in by_type.json()["items"]] == [str(e1.id)]

    by_monitor = authenticated_client.get(f"/api/v1/notifications/?monitor_id={m1.id}")
    assert by_monitor.status_code == status.HTTP_200_OK
    assert by_monitor.json()["total"] == 1
    assert by_monitor.json()["items"][0]["monitor_id"] == str(m1.id)


def test_notifications_require_auth(client):
    response = client.get("/api/v1/notifications/")
    assert response.status_code == status.HTTP_401_UNAUTHORIZED
