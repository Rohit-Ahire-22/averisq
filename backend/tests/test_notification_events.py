from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.notification import NotificationDelivery, NotificationEvent
from app.models.user import User
from app.services.incident_evaluator import evaluate_completed_check
from tests.test_database import TestSessionLocal


def _setup(*, failure_threshold=2, recovery_threshold=2):
    db = TestSessionLocal()
    user = User(id=uuid4(), email=f"notify-{uuid4()}@example.com", password_hash="test_hash")
    db.add(user)
    db.flush()
    monitor = Monitor(
        id=uuid4(), user_id=user.id, name="Notify Monitor",
        url="https://example.com/health", interval=60, status="active",
        failure_threshold=failure_threshold, recovery_threshold=recovery_threshold,
    )
    db.add(monitor)
    db.commit()
    ids = (user.id, monitor.id)
    db.close()
    return ids


def _cleanup(user_id):
    db = TestSessionLocal()
    try:
        user = db.get(User, user_id)
        if user:
            db.delete(user)
            db.commit()
    finally:
        db.close()


def _record_result(monitor_id, *, success, checked_at, error_message=None):
    db = TestSessionLocal()
    try:
        result = MonitorResult(
            id=uuid4(), monitor_id=monitor_id, checked_at=checked_at,
            is_success=success, response_time_ms=100,
            status_code=200 if success else 500, error_message=error_message,
        )
        db.add(result)
        db.commit()
        rid = result.id
        db.close()
        return rid
    except Exception:
        db.close()
        raise


def _eval(monitor_id, result_id):
    db = TestSessionLocal()
    try:
        incident = evaluate_completed_check(db, monitor_id, result_id)
        incident_id = incident.id if incident else None
        status = incident.status if incident else None
        return incident_id, status
    finally:
        db.close()


def test_open_transition_creates_notification_event_and_pending_delivery():
    user_id, monitor_id = _setup(failure_threshold=2, recovery_threshold=2)
    try:
        t1 = datetime.now(timezone.utc) - timedelta(minutes=2)
        t2 = t1 + timedelta(minutes=1)
        r1 = _record_result(monitor_id, success=False, checked_at=t1, error_message="HTTP 500")
        _eval(monitor_id, r1)
        r2 = _record_result(monitor_id, success=False, checked_at=t2, error_message="HTTP 500")
        incident_id, st = _eval(monitor_id, r2)
        assert st == "OPEN"

        db = TestSessionLocal()
        try:
            events = db.query(NotificationEvent).all()
            assert len(events) == 1
            event = events[0]
            assert event.user_id == user_id
            assert event.monitor_id == monitor_id
            assert event.incident_id == incident_id
            assert event.event_type == "INCIDENT_OPENED"
            assert event.failure_reason == "HTTP 500"
            assert event.idempotency_key == f"{incident_id}:INCIDENT_OPENED"
            deliveries = db.query(NotificationDelivery).all()
            assert len(deliveries) == 1
            d = deliveries[0]
            assert d.event_id == event.id
            assert d.provider == "dry-run"
            assert d.status == "PENDING"
            assert d.attempt_count == 0
            assert d.max_attempts == 5
        finally:
            db.close()
    finally:
        _cleanup(user_id)


def test_resolved_transition_creates_notification_event():
    user_id, monitor_id = _setup(failure_threshold=1, recovery_threshold=2)
    try:
        t1 = datetime.now(timezone.utc) - timedelta(minutes=3)
        t2 = t1 + timedelta(minutes=1)
        t3 = t2 + timedelta(minutes=1)
        r1 = _record_result(monitor_id, success=False, checked_at=t1, error_message="Timeout")
        open_id, _ = _eval(monitor_id, r1)
        r2 = _record_result(monitor_id, success=True, checked_at=t2)
        _eval(monitor_id, r2)
        r3 = _record_result(monitor_id, success=True, checked_at=t3)
        resolved_id, st = _eval(monitor_id, r3)
        assert st == "RESOLVED"

        db = TestSessionLocal()
        try:
            events = db.query(NotificationEvent).order_by(NotificationEvent.created_at.asc(), NotificationEvent.id.asc()).all()
            assert [e.event_type for e in events] == ["INCIDENT_OPENED", "INCIDENT_RESOLVED"]
            assert events[1].incident_id == open_id
        finally:
            db.close()
    finally:
        _cleanup(user_id)


def test_no_notification_on_non_transition():
    user_id, monitor_id = _setup(failure_threshold=3, recovery_threshold=2)
    try:
        t1 = datetime.now(timezone.utc)
        r1 = _record_result(monitor_id, success=False, checked_at=t1, error_message="HTTP 500")
        incident_id, st = _eval(monitor_id, r1)
        assert incident_id is None
        db = TestSessionLocal()
        try:
            assert db.query(NotificationEvent).count() == 0
            assert db.query(NotificationDelivery).count() == 0
        finally:
            db.close()
    finally:
        _cleanup(user_id)


def test_duplicate_event_generation_is_idempotent():
    user_id, monitor_id = _setup(failure_threshold=1, recovery_threshold=1)
    try:
        t1 = datetime.now(timezone.utc)
        r1 = _record_result(monitor_id, success=False, checked_at=t1, error_message="HTTP 500")
        incident_id, _ = _eval(monitor_id, r1)

        from app.services.notification_events import record_incident_notification
        db = TestSessionLocal()
        try:
            created = record_incident_notification(
                db, incident_id=incident_id, user_id=user_id, monitor_id=monitor_id,
                monitor_name="Notify Monitor", failure_reason="HTTP 500",
                event_type="INCIDENT_OPENED", provider="dry-run", max_attempts=5,
            )
            db.commit()
            assert created is None
        finally:
            db.close()

        db = TestSessionLocal()
        try:
            assert db.query(NotificationEvent).count() == 1
            assert db.query(NotificationDelivery).count() == 1
        finally:
            db.close()
    finally:
        _cleanup(user_id)
