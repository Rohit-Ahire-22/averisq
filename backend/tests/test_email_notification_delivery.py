from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

from app.models.email import UserEmailPreference
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.notification import NotificationDelivery, NotificationEvent
from app.models.user import User
from app.services.email_notification_provider import EmailNotificationProvider
from app.services.email_providers import EmailDeliveryResult
from app.services.notification_delivery import process_available_deliveries
from app.services.notification_events import record_incident_notification
from app.services.incident_evaluator import evaluate_completed_check
from app.services.email_preferences import update_preferences
from tests.test_database import TestSessionLocal


class RecordingEmailProvider:
    identifier = "test-email"

    def __init__(self, *, accepted=True, error=None, retryable=False):
        self.messages = []
        self.accepted = accepted
        self.error = error
        self.retryable = retryable

    def send(self, message):
        self.messages.append(message)
        return EmailDeliveryResult(
            accepted=self.accepted,
            retryable=self.retryable,
            provider_reference=(
                f"test:{message.id}" if self.accepted else None
            ),
            error=self.error,
        )


def setup(verified=True, enabled=True):
    db = TestSessionLocal()
    user = User(
        id=uuid4(),
        email=f"incident-email-{uuid4()}@example.com",
        password_hash="test_hash",
        email_verified=verified,
    )
    db.add(user)
    db.flush()
    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name="Payments API",
        url="https://example.com/health",
        interval=60,
        status="active",
        failure_threshold=1,
        recovery_threshold=1,
    )
    db.add(monitor)
    db.flush()
    if enabled:
        update_preferences(
            db,
            user.id,
            master_enabled=True,
            incident_opened_enabled=True,
            incident_resolved_enabled=True,
        )
    else:
        db.add(
            UserEmailPreference(
                id=uuid4(),
                user_id=user.id,
                master_enabled=False,
                incident_opened_enabled=False,
                incident_resolved_enabled=False,
            )
        )
    db.commit()
    ids = (user.id, monitor.id)
    db.close()
    return ids


def cleanup(user_id):
    db = TestSessionLocal()
    try:
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
            db.commit()
    finally:
        db.close()


def record_result(monitor_id, *, success, checked_at, error_message=None):
    db = TestSessionLocal()
    try:
        result = MonitorResult(
            id=uuid4(),
            monitor_id=monitor_id,
            checked_at=checked_at,
            is_success=success,
            response_time_ms=100,
            status_code=200 if success else 500,
            error_message=error_message,
        )
        db.add(result)
        db.commit()
        return result.id
    finally:
        db.close()


def evaluate(monitor_id, result_id, *, provider="email"):
    db = TestSessionLocal()
    try:
        incident = evaluate_completed_check(
            db,
            monitor_id,
            result_id,
            notification_provider=provider,
            notification_max_attempts=3,
        )
        return incident.id if incident else None
    finally:
        db.close()


def deliver(email_provider):
    queue_provider = EmailNotificationProvider(
        email_provider=email_provider,
        session_factory=TestSessionLocal,
    )
    return process_available_deliveries(
        TestSessionLocal,
        queue_provider,
        batch_size=10,
        stale_timeout_seconds=120,
        retry_base_seconds=1,
        retry_max_seconds=60,
    )


def get_deliveries(event_id):
    db = TestSessionLocal()
    try:
        return [
            {
                "status": row.status,
                "attempt_count": row.attempt_count,
                "error": row.last_error,
            }
            for row in db.query(NotificationDelivery)
            .filter(NotificationDelivery.event_id == event_id)
            .all()
        ]
    finally:
        db.close()


def test_incident_opened_sends_real_email_with_templated_details():
    user_id, monitor_id = setup()
    try:
        now = datetime.now(timezone.utc)
        result_id = record_result(
            monitor_id,
            success=False,
            checked_at=now,
            error_message="HTTP 500 from upstream",
        )
        incident_id = evaluate(monitor_id, result_id)
        provider = RecordingEmailProvider()
        assert deliver(provider) == ["delivered"]

        message = provider.messages[0]
        assert message.recipient
        assert "Payments API" in message.subject
        assert "Payments API" in message.html_body
        assert str(incident_id) in message.html_body
        assert "HTTP 500 from upstream" in message.text_body
        assert "Consecutive failures: 1" in message.text_body
        assert "Failure threshold: 1" in message.text_body
        assert f"/incidents/{incident_id}" in message.html_body
        assert message.html_body.startswith("<!doctype html>")

        db = TestSessionLocal()
        try:
            event = db.query(NotificationEvent).one()
            assert event.failure_threshold == 1
            assert event.consecutive_count == 1
            delivery = db.query(NotificationDelivery).one()
            assert delivery.status == "DELIVERED"
            assert delivery.delivered_at is not None
            assert delivery.provider_reference.startswith("test:")
        finally:
            db.close()
    finally:
        cleanup(user_id)


def test_incident_resolved_sends_real_email():
    user_id, monitor_id = setup()
    try:
        t1 = datetime.now(timezone.utc) - timedelta(minutes=2)
        result_id = record_result(
            monitor_id, success=False, checked_at=t1, error_message="HTTP 500"
        )
        incident_id = evaluate(monitor_id, result_id)
        provider = RecordingEmailProvider()
        deliver(provider)

        t2 = t1 + timedelta(minutes=1)
        result_id = record_result(monitor_id, success=True, checked_at=t2)
        evaluate(monitor_id, result_id)
        assert deliver(provider) == ["delivered"]

        message = provider.messages[-1]
        assert "Incident resolved" in message.subject
        assert "Recovery threshold: 1" in message.text_body
        assert "Consecutive successful checks: 1" in message.text_body
        assert str(incident_id) in message.html_body
    finally:
        cleanup(user_id)


def test_duplicate_event_does_not_send_duplicate_email():
    user_id, monitor_id = setup()
    try:
        result_id = record_result(
            monitor_id,
            success=False,
            checked_at=datetime.now(timezone.utc),
            error_message="HTTP 500",
        )
        evaluate(monitor_id, result_id)
        evaluate(monitor_id, result_id)

        db = TestSessionLocal()
        try:
            assert db.query(NotificationEvent).count() == 1
            assert db.query(NotificationDelivery).count() == 1
        finally:
            db.close()

        provider = RecordingEmailProvider()
        assert deliver(provider) == ["delivered"]
        assert len(provider.messages) == 1
    finally:
        cleanup(user_id)


def test_provider_failure_does_not_break_incident_lifecycle_or_in_app_notifications():
    user_id, monitor_id = setup()
    try:
        result_id = record_result(
            monitor_id,
            success=False,
            checked_at=datetime.now(timezone.utc),
            error_message="HTTP 500",
        )
        with patch(
            "app.services.incident_evaluator.publish_notification_event"
        ) as publish:
            incident_id = evaluate(monitor_id, result_id)
            assert incident_id is not None
            assert publish.call_count == 1

        db = TestSessionLocal()
        try:
            event = db.query(NotificationEvent).one()
            incident = db.get(Incident, incident_id)
            assert incident.status == "OPEN"
            assert event.user_id == user_id
        finally:
            db.close()

        provider = RecordingEmailProvider(
            accepted=False,
            error="SMTP temporary failure",
            retryable=True,
        )
        result = process_available_deliveries(
            TestSessionLocal,
            EmailNotificationProvider(
                email_provider=provider,
                session_factory=TestSessionLocal,
            ),
            batch_size=10,
            stale_timeout_seconds=120,
            retry_base_seconds=1,
            retry_max_seconds=60,
        )
        assert result == ["retry_scheduled"]
        db = TestSessionLocal()
        try:
            delivery = db.query(NotificationDelivery).one()
            assert delivery.status == "FAILED"
            assert delivery.delivered_at is None
            assert delivery.next_retry_at is not None
        finally:
            db.close()
    finally:
        cleanup(user_id)


def test_unverified_or_opted_out_user_is_skipped_without_sending():
    user_id, monitor_id = setup(verified=False)
    try:
        result_id = record_result(
            monitor_id,
            success=False,
            checked_at=datetime.now(timezone.utc),
            error_message="HTTP 500",
        )
        incident_id = evaluate(monitor_id, result_id)
        provider = RecordingEmailProvider()
        assert deliver(provider) == ["skipped_delivery"]
        assert provider.messages == []

        db = TestSessionLocal()
        try:
            event = db.query(NotificationEvent).one()
            assert event.incident_id == incident_id
            assert get_deliveries(event.id)[0]["status"] == "SKIPPED"
        finally:
            db.close()
    finally:
        cleanup(user_id)


def test_missing_email_context_is_skipped():
    from app.services.notification_providers import NotificationMessage

    user_id, monitor_id = setup()
    try:
        db = TestSessionLocal()
        try:
            user = db.get(User, user_id)
            incident = Incident(
                id=uuid4(),
                monitor_id=monitor_id,
                status="OPEN",
                opened_at=datetime.now(timezone.utc),
                failure_reason="HTTP 500",
            )
            db.add(incident)
            db.flush()
            event = NotificationEvent(
                id=uuid4(),
                user_id=user_id,
                monitor_id=monitor_id,
                incident_id=incident.id,
                event_type="INCIDENT_OPENED",
                monitor_name="Context Monitor",
                failure_reason="HTTP 500",
                idempotency_key=f"missing-context-{uuid4()}",
            )
            db.add(event)
            db.flush()
            delivery = NotificationDelivery(
                id=uuid4(),
                event_id=event.id,
                provider="email",
                status="PENDING",
                attempt_count=0,
                max_attempts=3,
            )
            db.add(delivery)
            db.commit()
            event_id = event.id
        finally:
            db.close()

        incomplete = NotificationMessage(
            event_id=event_id,
            event_type="INCIDENT_OPENED",
            monitor_id=monitor_id,
            monitor_name="Context Monitor",
            failure_reason="HTTP 500",
            user_id=user_id,
            recipient_email=None,
        )
        provider = RecordingEmailProvider()
        with patch(
            "app.services.notification_delivery.load_notification_message",
            return_value=incomplete,
        ):
            outcomes = process_available_deliveries(
                TestSessionLocal,
                EmailNotificationProvider(
                    email_provider=provider,
                    session_factory=TestSessionLocal,
                ),
                batch_size=10,
                stale_timeout_seconds=120,
                retry_base_seconds=1,
                retry_max_seconds=60,
            )
        assert outcomes == ["skipped_delivery"]
        assert provider.messages == []
        assert get_deliveries(event_id)[0]["status"] == "SKIPPED"
    finally:
        cleanup(user_id)
