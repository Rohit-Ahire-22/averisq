from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.notification import NotificationDelivery, NotificationEvent
from app.schemas.notification import NotificationEventType


def build_idempotency_key(
    incident_id: UUID,
    event_type: NotificationEventType,
) -> str:
    return f"{incident_id}:{event_type}"


def record_incident_notification(
    db: Session,
    *,
    incident_id: UUID,
    user_id: UUID,
    monitor_id: UUID,
    monitor_name: str,
    failure_reason: str | None,
    event_type: NotificationEventType,
    provider: str,
    max_attempts: int,
    failure_threshold: int | None = None,
    recovery_threshold: int | None = None,
    consecutive_count: int | None = None,
) -> NotificationEvent | None:
    idempotency_key = build_idempotency_key(incident_id, event_type)

    existing = db.scalar(
        select(NotificationEvent).where(
            NotificationEvent.idempotency_key == idempotency_key
        )
    )
    if existing is not None:
        return None

    event = NotificationEvent(
        id=uuid4(),
        user_id=user_id,
        monitor_id=monitor_id,
        incident_id=incident_id,
        event_type=event_type,
        monitor_name=monitor_name,
        failure_reason=failure_reason,
        idempotency_key=idempotency_key,
        failure_threshold=failure_threshold,
        recovery_threshold=recovery_threshold,
        consecutive_count=consecutive_count,
    )
    db.add(event)
    db.flush()

    db.add(
        NotificationDelivery(
            id=uuid4(),
            event_id=event.id,
            provider=provider,
            status="PENDING",
            attempt_count=0,
            max_attempts=max_attempts,
        )
    )
    return event
