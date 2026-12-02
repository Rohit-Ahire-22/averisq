import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.notification import NotificationDelivery, NotificationEvent
from app.models.user import User
from app.services import notification_delivery
from app.services.notification_delivery import (
    claim_due_deliveries,
    finalize_delivery,
    process_available_deliveries,
    reclaim_stale_processing,
)
from app.services.notification_providers import DeliveryResult
from tests.test_database import TestSessionLocal


NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)


class RecordingProvider:
    identifier = "test-recording"

    def __init__(self, *, outcome=None, raises=None):
        self.calls = 0
        self.outcome = outcome or DeliveryResult(
            success=True,
            retryable=False,
            provider_reference="smtp-accepted:test",
        )
        self.raises = raises

    def deliver(self, message):
        self.calls += 1
        if self.raises is not None:
            raise self.raises
        return self.outcome


class BlockingProvider:
    identifier = "test-blocking"

    def __init__(self):
        self.calls = 0
        self.lock = threading.Lock()
        self.first_entered = threading.Event()
        self.release_first = threading.Event()

    def deliver(self, message):
        with self.lock:
            self.calls += 1
            call_number = self.calls
        if call_number == 1:
            self.first_entered.set()
            if not self.release_first.wait(5):
                raise RuntimeError("timed out waiting to release first delivery")
        return DeliveryResult(success=True, retryable=False, provider_reference="ref")


def _seed_delivery(
    max_attempts=3,
    *,
    status="PENDING",
    attempt_count=0,
    updated_at=None,
):
    db = TestSessionLocal()
    try:
        user = User(
            id=uuid4(),
            email=f"delivery-{uuid4()}@example.com",
            password_hash="test_hash",
        )
        monitor = Monitor(
            id=uuid4(),
            user_id=user.id,
            name="Delivery Monitor",
            url="https://example.com",
            interval=60,
            status="active",
        )
        incident = Incident(
            id=uuid4(),
            monitor_id=monitor.id,
            status="OPEN",
            opened_at=NOW,
            failure_reason="HTTP 500",
        )
        event = NotificationEvent(
            id=uuid4(),
            user_id=user.id,
            monitor_id=monitor.id,
            incident_id=incident.id,
            event_type="INCIDENT_OPENED",
            monitor_name=monitor.name,
            failure_reason="HTTP 500",
            idempotency_key=f"{incident.id}:INCIDENT_OPENED",
            created_at=NOW,
        )
        delivery_kwargs = {}
        if updated_at is not None:
            delivery_kwargs["updated_at"] = updated_at
        delivery = NotificationDelivery(
            id=uuid4(),
            event_id=event.id,
            provider="email",
            status=status,
            attempt_count=attempt_count,
            max_attempts=max_attempts,
            **delivery_kwargs,
        )
        db.add(user)
        db.flush()
        db.add(monitor)
        db.flush()
        db.add(incident)
        db.flush()
        db.add(event)
        db.flush()
        db.add(delivery)
        db.commit()
        return user.id, event.id, delivery.id
    finally:
        db.close()


def _cleanup(user_id):
    db = TestSessionLocal()
    try:
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
            db.commit()
    finally:
        db.close()


def _delivery(delivery_id):
    db = TestSessionLocal()
    try:
        row = db.get(NotificationDelivery, delivery_id)
        return (
            row.status,
            row.attempt_count,
            row.delivered_at,
            row.next_retry_at,
            row.last_error,
        )
    finally:
        db.close()


def _process(provider, delivery_id, *, now=NOW):
    return process_available_deliveries(
        TestSessionLocal,
        provider,
        batch_size=10,
        stale_timeout_seconds=120,
        retry_base_seconds=2,
        retry_max_seconds=60,
        now=now,
    )


def test_failure_before_provider_submission_schedules_retry_without_sending():
    user_id, _, delivery_id = _seed_delivery()
    try:
        provider = RecordingProvider(raises=RuntimeError("provider unavailable"))

        assert _process(provider, delivery_id) == ["retry_scheduled"]
        assert provider.calls == 1
        status, attempts, delivered_at, next_retry_at, error = _delivery(delivery_id)
        assert status == "FAILED"
        assert attempts == 1
        assert delivered_at is None
        assert next_retry_at > NOW
        # The provider exception is converted to a retryable, redacted status
        # before finalization.
        assert error == (
            "RuntimeError: provider delivery raised an exception"
        )
    finally:
        _cleanup(user_id)


def test_smtp_rejection_is_permanent_and_error_is_redacted():
    user_id, _, delivery_id = _seed_delivery()
    try:
        provider = RecordingProvider(
            outcome=DeliveryResult(
                success=False,
                retryable=False,
                error="SMTPRecipientsRefused password=hunter2",
            )
        )

        assert _process(provider, delivery_id) == ["permanent_failed"]
        status, attempts, delivered_at, next_retry_at, error = _delivery(delivery_id)
        assert status == "PERMANENT_FAILED"
        assert attempts == 1
        assert delivered_at is None
        assert next_retry_at is None
        assert "password=[REDACTED]" in error
        assert "hunter2" not in error
    finally:
        _cleanup(user_id)


def test_accepted_then_finalization_failure_can_repeat_delivery(monkeypatch):
    user_id, _, delivery_id = _seed_delivery()
    try:
        provider = RecordingProvider()
        original = notification_delivery.finalize_delivery
        calls = {"count": 0}

        def fail_first_finalization(*args, **kwargs):
            calls["count"] += 1
            if calls["count"] == 1:
                raise RuntimeError("database unavailable after SMTP acceptance")
            return original(*args, **kwargs)

        monkeypatch.setattr(
            notification_delivery, "finalize_delivery", fail_first_finalization
        )

        # SMTP accepted on the first attempt, then local finalization failed.
        assert _process(provider, delivery_id) == ["error"]
        assert provider.calls == 1
        assert _delivery(delivery_id)[0] == "PROCESSING"

        db = TestSessionLocal()
        try:
            reclaimed = reclaim_stale_processing(
                db,
                stale_timeout_seconds=120,
                now=NOW + timedelta(seconds=121),
            )
            assert reclaimed == 1
        finally:
            db.close()

        # Reclaimed work is retried. SMTP has no exactly-once idempotency key,
        # so the accepted email can be sent again: at-least-once delivery.
        assert _process(
            provider, delivery_id, now=NOW + timedelta(seconds=121)
        ) == ["delivered"]
        assert provider.calls == 2
        status, attempts, delivered_at, _, _ = _delivery(delivery_id)
        assert status == "DELIVERED"
        assert attempts == 2
        assert delivered_at is not None
    finally:
        _cleanup(user_id)


def test_retry_exhaustion_is_bounded():
    user_id, _, delivery_id = _seed_delivery(max_attempts=2)
    try:
        provider = RecordingProvider(
            outcome=DeliveryResult(
                success=False, retryable=True, error="temporary SMTP failure"
            )
        )

        assert _process(provider, delivery_id) == ["retry_scheduled"]
        assert _process(provider, delivery_id, now=NOW + timedelta(seconds=10)) == [
            "permanent_failed"
        ]
        assert provider.calls == 2
        status, attempts, delivered_at, next_retry_at, _ = _delivery(delivery_id)
        assert status == "PERMANENT_FAILED"
        assert attempts == 2
        assert delivered_at is None
        assert next_retry_at is None
    finally:
        _cleanup(user_id)


def test_concurrent_dispatchers_submit_the_same_delivery_once():
    user_id, _, delivery_id = _seed_delivery()
    try:
        provider = BlockingProvider()
        outcomes = {}

        def run(name, now):
            try:
                outcomes[name] = _process(provider, delivery_id, now=now)
            except Exception as exc:  # pragma: no cover - failure recorded by assert
                outcomes[name] = exc

        first = threading.Thread(target=run, args=("first", NOW))
        second = threading.Thread(target=run, args=("second", NOW))
        first.start()
        assert provider.first_entered.wait(5)
        second.start()
        second.join(timeout=10)
        provider.release_first.set()
        first.join(timeout=10)

        assert not first.is_alive() and not second.is_alive()
        assert outcomes["first"] == ["delivered"]
        assert outcomes["second"] == []
        assert provider.calls == 1
        assert _delivery(delivery_id)[0] == "DELIVERED"
    finally:
        _cleanup(user_id)


def test_database_finalization_is_idempotent():
    user_id, _, delivery_id = _seed_delivery()
    try:
        db = TestSessionLocal()
        try:
            assert claim_due_deliveries(db, batch_size=10, now=NOW) == [delivery_id]
        finally:
            db.close()

        result = DeliveryResult(success=True, retryable=False, provider_reference="r1")
        db = TestSessionLocal()
        try:
            assert finalize_delivery(
                db,
                delivery_id=delivery_id,
                result=result,
                retry_base_seconds=2,
                retry_max_seconds=60,
                now=NOW,
            ) == "delivered"
        finally:
            db.close()

        before = _delivery(delivery_id)
        db = TestSessionLocal()
        try:
            assert finalize_delivery(
                db,
                delivery_id=delivery_id,
                result=result,
                retry_base_seconds=2,
                retry_max_seconds=60,
                now=NOW + timedelta(seconds=1),
            ) == "skipped"
        finally:
            db.close()

        assert _delivery(delivery_id) == before
    finally:
        _cleanup(user_id)


@pytest.mark.parametrize(
    ("attempt_count", "expected_status", "expected_reclaimed"),
    [
        (0, "PENDING", 1),
        (1, "PENDING", 1),
        (2, "PERMANENT_FAILED", 0),
        (3, "PERMANENT_FAILED", 0),
    ],
)
def test_stale_reclaim_respects_max_attempts(
    attempt_count,
    expected_status,
    expected_reclaimed,
):
    user_id, _, delivery_id = _seed_delivery(
        max_attempts=2,
        status="PROCESSING",
        attempt_count=attempt_count,
        updated_at=NOW - timedelta(seconds=121),
    )
    try:
        db = TestSessionLocal()
        try:
            reclaimed = reclaim_stale_processing(
                db,
                stale_timeout_seconds=120,
                now=NOW,
            )
        finally:
            db.close()

        assert reclaimed == expected_reclaimed
        status, attempts, delivered_at, next_retry_at, last_error = _delivery(
            delivery_id
        )
        assert status == expected_status
        assert attempts == attempt_count
        assert delivered_at is None
        assert next_retry_at is None

        if expected_status == "PERMANENT_FAILED":
            assert last_error == "Notification delivery attempts exhausted"
        else:
            assert last_error is None
    finally:
        _cleanup(user_id)


def test_exhausted_stale_delivery_after_acceptance_is_not_resubmitted():
    user_id, _, delivery_id = _seed_delivery(
        max_attempts=2,
        status="PROCESSING",
        attempt_count=2,
        updated_at=NOW - timedelta(seconds=121),
    )
    try:
        provider = RecordingProvider()

        assert _process(provider, delivery_id) == []
        assert provider.calls == 0

        status, attempts, delivered_at, next_retry_at, last_error = _delivery(
            delivery_id
        )
        assert status == "PERMANENT_FAILED"
        assert attempts == 2
        assert delivered_at is None
        assert next_retry_at is None
        assert last_error == "Notification delivery attempts exhausted"
    finally:
        _cleanup(user_id)


def test_concurrent_dispatchers_recover_stale_delivery_once():
    user_id, _, delivery_id = _seed_delivery(
        max_attempts=3,
        status="PROCESSING",
        attempt_count=1,
        updated_at=NOW - timedelta(seconds=121),
    )
    try:
        provider = BlockingProvider()
        outcomes = {}

        def run(name, now):
            try:
                outcomes[name] = _process(provider, delivery_id, now=now)
            except Exception as exc:  # pragma: no cover - recorded by assert below
                outcomes[name] = exc

        first = threading.Thread(target=run, args=("first", NOW))
        second = threading.Thread(target=run, args=("second", NOW))
        first.start()
        assert provider.first_entered.wait(5)
        second.start()
        second.join(timeout=10)
        provider.release_first.set()
        first.join(timeout=10)

        assert not first.is_alive() and not second.is_alive()
        assert outcomes["first"] == ["delivered"]
        assert outcomes["second"] == []
        assert provider.calls == 1
        status, attempts, delivered_at, _, _ = _delivery(delivery_id)
        assert status == "DELIVERED"
        assert attempts == 2
        assert delivered_at is not None
    finally:
        provider.release_first.set()
        _cleanup(user_id)
