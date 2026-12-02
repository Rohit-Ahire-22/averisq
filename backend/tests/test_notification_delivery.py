from datetime import datetime, timedelta, timezone
from uuid import uuid4

from app.models.notification import NotificationDelivery, NotificationEvent
from app.models.user import User
from app.models.monitor import Monitor
from app.models.incident import Incident
from app.services.notification_delivery import (
    claim_due_deliveries,
    process_available_deliveries,
    sanitize_error_message,
)
from app.services.notification_providers import DeliveryResult, DryRunNotificationProvider
from tests.test_database import TestSessionLocal


class FlakyProvider:
    identifier = "dry-run"

    def __init__(self, fail_times: int):
        self.fail_times = fail_times
        self.calls = 0

    def deliver(self, message):
        self.calls += 1
        if self.calls <= self.fail_times:
            return DeliveryResult(
                success=False,
                retryable=True,
                error="https://secret.example/hook Authorization: Bearer secret-token",
            )
        return DeliveryResult(
            success=True,
            retryable=False,
            provider_reference=f"dry-run:{message.event_id}",
        )


class PermanentFailProvider:
    identifier = "dry-run"

    def deliver(self, message):
        return DeliveryResult(
            success=False,
            retryable=False,
            error="password=hunter2 https://example.com",
        )


def _seed_event(max_attempts=3):
    db = TestSessionLocal()
    try:
        user = User(id=uuid4(), email=f"n-{uuid4()}@example.com", password_hash="x")
        db.add(user)
        db.flush()
        monitor = Monitor(
            id=uuid4(), user_id=user.id, name="N Monitor",
            url="https://example.com", interval=60, status="active",
        )
        db.add(monitor)
        db.flush()
        incident = Incident(
            id=uuid4(), monitor_id=monitor.id, status="OPEN",
            opened_at=datetime.now(timezone.utc), failure_reason="HTTP 500",
        )
        db.add(incident)
        db.flush()
        event = NotificationEvent(
            id=uuid4(), user_id=user.id, monitor_id=monitor.id,
            incident_id=incident.id, event_type="INCIDENT_OPENED",
            monitor_name=monitor.name, failure_reason="HTTP 500",
            idempotency_key=f"{incident.id}:INCIDENT_OPENED",
        )
        db.add(event)
        db.flush()
        delivery = NotificationDelivery(
            id=uuid4(), event_id=event.id, provider="dry-run",
            status="PENDING", attempt_count=0, max_attempts=max_attempts,
        )
        db.add(delivery)
        db.commit()
        return event.id, delivery.id, user.id
    finally:
        db.close()


def _cleanup(user_id):
    db = TestSessionLocal()
    try:
        # cascades handle children
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
            db.commit()
    finally:
        db.close()


def _get_delivery(delivery_id):
    db = TestSessionLocal()
    try:
        return db.get(NotificationDelivery, delivery_id)
    finally:
        db.close()


def test_dry_run_provider_delivers_without_network():
    event_id, delivery_id, user_id = _seed_event()
    try:
        outcomes = process_available_deliveries(
            TestSessionLocal, DryRunNotificationProvider(),
            batch_size=10, stale_timeout_seconds=120,
            retry_base_seconds=1, retry_max_seconds=60,
            now=datetime.now(timezone.utc),
        )
        assert outcomes == ["delivered"]
        d = _get_delivery(delivery_id)
        assert d.status == "DELIVERED"
        assert d.attempt_count == 1
        assert d.delivered_at is not None
        assert d.provider_reference == f"dry-run:{event_id}"
    finally:
        _cleanup(user_id)


def test_delivery_finalization_publishes_notification_updated(monkeypatch):
    from app.services import notification_websocket

    published = []

    def record_publish(user_id, **kwargs):
        published.append((user_id, kwargs))
        return True

    monkeypatch.setattr(
        notification_websocket,
        "publish_notification_updated_event",
        record_publish,
    )

    event_id, delivery_id, user_id = _seed_event()
    try:
        process_available_deliveries(
            TestSessionLocal, DryRunNotificationProvider(),
            batch_size=10, stale_timeout_seconds=120,
            retry_base_seconds=1, retry_max_seconds=60,
            now=datetime.now(timezone.utc),
        )

        assert len(published) == 1
        assert published[0][0] == user_id
        assert published[0][1]["notification_id"] == event_id
        assert published[0][1]["delivery_id"] == delivery_id
        assert published[0][1]["status"] == "DELIVERED"
        assert published[0][1]["attempt_count"] == 1
    finally:
        _cleanup(user_id)


def test_retry_then_success():
    _, delivery_id, user_id = _seed_event(max_attempts=3)
    try:
        provider = FlakyProvider(fail_times=1)
        now = datetime.now(timezone.utc)
        outcomes1 = process_available_deliveries(
            TestSessionLocal, provider, batch_size=10, stale_timeout_seconds=120,
            retry_base_seconds=1, retry_max_seconds=60, now=now,
        )
        assert outcomes1 == ["retry_scheduled"]
        d = _get_delivery(delivery_id)
        assert d.status == "FAILED"
        assert d.attempt_count == 1
        assert "[URL_REDACTED]" in (d.last_error or "")
        assert "Authorization: [REDACTED]" in (d.last_error or "")

        outcomes2 = process_available_deliveries(
            TestSessionLocal, provider, batch_size=10, stale_timeout_seconds=120,
            retry_base_seconds=1, retry_max_seconds=60, now=now + timedelta(seconds=2),
        )
        assert outcomes2 == ["delivered"]
        d = _get_delivery(delivery_id)
        assert d.status == "DELIVERED"
        assert d.attempt_count == 2
    finally:
        _cleanup(user_id)


def test_permanent_failure_after_max_attempts():
    _, delivery_id, user_id = _seed_event(max_attempts=2)
    try:
        provider = FlakyProvider(fail_times=10)
        now = datetime.now(timezone.utc)
        process_available_deliveries(
            TestSessionLocal, provider, batch_size=10, stale_timeout_seconds=120,
            retry_base_seconds=1, retry_max_seconds=60, now=now,
        )
        process_available_deliveries(
            TestSessionLocal, provider, batch_size=10, stale_timeout_seconds=120,
            retry_base_seconds=1, retry_max_seconds=60, now=now + timedelta(seconds=5),
        )
        d = _get_delivery(delivery_id)
        assert d.status == "PERMANENT_FAILED"
        assert d.attempt_count == 2
        assert d.next_retry_at is None
    finally:
        _cleanup(user_id)


def test_non_retryable_failure_marks_permanent():
    _, delivery_id, user_id = _seed_event(max_attempts=5)
    try:
        outcomes = process_available_deliveries(
            TestSessionLocal, PermanentFailProvider(),
            batch_size=10, stale_timeout_seconds=120,
            retry_base_seconds=1, retry_max_seconds=60,
            now=datetime.now(timezone.utc),
        )
        assert outcomes == ["permanent_failed"]
        d = _get_delivery(delivery_id)
        assert d.status == "PERMANENT_FAILED"
        assert "password=[REDACTED]" in (d.last_error or "")
        assert "[URL_REDACTED]" in (d.last_error or "")
    finally:
        _cleanup(user_id)


def test_claim_is_atomic():
    _, delivery_id, user_id = _seed_event(max_attempts=3)
    db1 = TestSessionLocal()
    db2 = TestSessionLocal()
    try:
        now = datetime.now(timezone.utc)
        claimed1 = claim_due_deliveries(db1, batch_size=10, now=now)
        claimed2 = claim_due_deliveries(db2, batch_size=10, now=now)
        assert claimed1 == [delivery_id]
        assert claimed2 == []
    finally:
        db1.rollback(); db1.close()
        db2.rollback(); db2.close()
        _cleanup(user_id)


def test_sanitize_error_message_redacts_and_truncates():
    raw = (
        "Traceback (most recent call last)\n"
        "Authorization: Bearer abc.def\n"
        "password=secret https://example.com/private\n"
    )
    sanitized = sanitize_error_message(raw, max_length=60)
    assert sanitized is not None
    assert "Traceback" not in sanitized
    assert "secret" not in sanitized.lower() or "REDACTED" in sanitized
    assert len(sanitized) <= 75
