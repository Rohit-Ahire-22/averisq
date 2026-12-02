from datetime import datetime, timezone

import app.services.notification_service as notification_service


def test_notification_new_event_defaults_unread(db_session):

    from uuid import uuid4
    from app.models.user import User
    from tests.test_notifications_api import _event, _incident, _monitor

    user = User(id=uuid4(), email=f"unread-{uuid4()}@example.com", password_hash="x")
    db_session.add(user)
    db_session.flush()
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)
    event, _ = _event(db_session, user, monitor, incident)

    db_session.refresh(event)
    assert event.read_at is None


def test_notification_unread_count_endpoint(authenticated_client, db_session):
    from tests.test_notifications_api import _auth_user, _event, _incident, _monitor, _other_user

    user = _auth_user(db_session)
    other = _other_user(db_session)
    m1 = _monitor(db_session, user, name="U1")
    m1b = _monitor(db_session, user, name="U1B")
    m2 = _monitor(db_session, other, name="U2")
    i1 = _incident(db_session, m1)
    i2 = _incident(db_session, m1b)
    i3 = _incident(db_session, m2)
    e1, _ = _event(db_session, user, m1, i1, "INCIDENT_OPENED")
    _e2, _ = _event(db_session, user, m1b, i2, "INCIDENT_RESOLVED")
    _e3, _ = _event(db_session, other, m2, i3, "INCIDENT_OPENED")
    e1.read_at = datetime.now(timezone.utc)
    db_session.flush()

    response = authenticated_client.get("/api/v1/notifications/unread-count")
    assert response.status_code == 200
    assert response.json() == {"unread_count": 1}


def test_mark_notification_as_read_and_idempotent(authenticated_client, db_session):
    from tests.test_notifications_api import _auth_user, _event, _incident, _monitor

    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)
    event, _ = _event(db_session, user, monitor, incident)

    first = authenticated_client.post(f"/api/v1/notifications/{event.id}/read")
    assert first.status_code == 200
    data1 = first.json()
    assert data1["id"] == str(event.id)
    assert data1["is_read"] is True
    assert data1["read_at"] is not None

    second = authenticated_client.post(f"/api/v1/notifications/{event.id}/read")
    assert second.status_code == 200
    data2 = second.json()
    assert data2["read_at"] == data1["read_at"]
    assert data2["is_read"] is True


def test_mark_notification_read_ownership_and_missing(authenticated_client, db_session, client):
    from app.core.security import create_access_token
    from tests.test_notifications_api import _auth_user, _event, _incident, _monitor, _other_user
    from uuid import uuid4

    user = _auth_user(db_session)
    other = _other_user(db_session)
    monitor = _monitor(db_session, other, name="Other")
    incident = _incident(db_session, monitor)
    event, _ = _event(db_session, other, monitor, incident)

    missing = authenticated_client.post(f"/api/v1/notifications/{uuid4()}/read")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Notification not found"

    other_users = authenticated_client.post(f"/api/v1/notifications/{event.id}/read")
    assert other_users.status_code == 404
    assert other_users.json()["detail"] == "Notification not found"

    token = create_access_token(other.id)
    client.headers.update({"Authorization": f"Bearer {token}"})
    own = client.post(f"/api/v1/notifications/{event.id}/read")
    assert own.status_code == 200
    assert own.json()["is_read"] is True


def test_mark_all_notifications_read_scoped_and_idempotent(authenticated_client, db_session):
    from tests.test_notifications_api import _auth_user, _event, _incident, _monitor, _other_user

    user = _auth_user(db_session)
    other = _other_user(db_session)
    m1 = _monitor(db_session, user, name="Mine")
    m1b = _monitor(db_session, user, name="MineB")
    m2 = _monitor(db_session, other, name="Theirs")
    i1, i2, i3 = _incident(db_session, m1), _incident(db_session, m1b), _incident(db_session, m2)
    e1, _ = _event(db_session, user, m1, i1, "INCIDENT_OPENED")
    e2, _ = _event(db_session, user, m1b, i2, "INCIDENT_RESOLVED")
    e3, _ = _event(db_session, other, m2, i3, "INCIDENT_OPENED")
    first_read_at = datetime.now(timezone.utc)
    e1.read_at = first_read_at
    db_session.flush()

    response = authenticated_client.post("/api/v1/notifications/read-all")
    assert response.status_code == 200
    assert response.json() == {"updated_count": 1}

    db_session.refresh(e1)
    db_session.refresh(e2)
    db_session.refresh(e3)
    assert e1.read_at == first_read_at
    assert e2.read_at is not None
    assert e3.read_at is None

    second = authenticated_client.post("/api/v1/notifications/read-all")
    assert second.status_code == 200
    assert second.json() == {"updated_count": 0}


def test_mark_read_broadcasts_read_state_after_commit(authenticated_client, db_session, monkeypatch):
    from tests.test_notifications_api import _auth_user, _event, _incident, _monitor

    calls = []
    monkeypatch.setattr(
        notification_service,
        "publish_notification_read_event",
        lambda *args: calls.append(args) or True,
    )

    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)
    event, _ = _event(db_session, user, monitor, incident)

    response = authenticated_client.post(f"/api/v1/notifications/{event.id}/read")
    assert response.status_code == 200
    assert len(calls) == 1
    assert calls[0][0] == user.id
    assert calls[0][1] == event.id
    assert calls[0][2] is not None
    assert calls[0][3] == 0

    first_read_at = calls[0][2]
    second = authenticated_client.post(f"/api/v1/notifications/{event.id}/read")
    assert second.status_code == 200
    assert len(calls) == 2
    assert calls[1][2] == first_read_at
    assert calls[1][3] == 0


def test_mark_all_broadcasts_read_state_after_commit(authenticated_client, db_session, monkeypatch):
    from tests.test_notifications_api import (
        _auth_user,
        _event,
        _incident,
        _monitor,
        _other_user,
    )

    calls = []
    monkeypatch.setattr(
        notification_service,
        "publish_notifications_read_all_event",
        lambda *args: calls.append(args) or True,
    )

    user = _auth_user(db_session)
    other = _other_user(db_session)
    mine1 = _monitor(db_session, user, name="Mine")
    mine2 = _monitor(db_session, user, name="MineB")
    theirs = _monitor(db_session, other, name="Theirs")
    e1, _ = _event(db_session, user, mine1, _incident(db_session, mine1))
    e2, _ = _event(db_session, user, mine2, _incident(db_session, mine2))
    _foreign, _ = _event(db_session, other, theirs, _incident(db_session, theirs))

    response = authenticated_client.post("/api/v1/notifications/read-all")
    assert response.status_code == 200
    assert response.json() == {"updated_count": 2}
    assert len(calls) == 1
    assert calls[0][0] == user.id
    assert set(calls[0][1]) == {e1.id, e2.id}
    assert calls[0][2] is not None
    assert calls[0][3] == 0

    second = authenticated_client.post("/api/v1/notifications/read-all")
    assert second.status_code == 200
    assert len(calls) == 2
    assert calls[1][1] == []
    assert calls[1][3] == 0


def test_read_broadcast_failure_does_not_break_read_action(
    authenticated_client,
    db_session,
    monkeypatch,
):
    from tests.test_notifications_api import _auth_user, _event, _incident, _monitor

    def fail(*_args, **_kwargs):
        raise RuntimeError("broadcast unavailable")

    monkeypatch.setattr(notification_service, "publish_notification_read_event", fail)
    monkeypatch.setattr(notification_service, "publish_notifications_read_all_event", fail)

    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)
    event, _ = _event(db_session, user, monitor, incident)

    single = authenticated_client.post(f"/api/v1/notifications/{event.id}/read")
    assert single.status_code == 200
    assert single.json()["is_read"] is True

    all_response = authenticated_client.post("/api/v1/notifications/read-all")
    assert all_response.status_code == 200
    assert all_response.json() == {"updated_count": 0}

