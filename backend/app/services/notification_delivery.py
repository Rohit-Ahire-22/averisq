import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Callable, cast
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.notification import NotificationDelivery, NotificationEvent
from app.models.user import User
from app.schemas.notification import NotificationEventType
from app.services.notification_providers import (
    DeliveryResult,
    NotificationMessage,
    NotificationProvider,
)


logger = logging.getLogger(__name__)


_REDACTION_PATTERNS = (
    (re.compile(r"(?i)authorization\s*:\s*\S+"), "Authorization: [REDACTED]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-]+"), "Bearer [REDACTED]"),
    (
        re.compile(r"(?i)(password|passwd|pwd|secret|token|api[_-]?key)\s*=\s*\S+"),
        r"\1=[REDACTED]",
    ),
    (re.compile(r"https?://[^\s'\"<>]+"), "[URL_REDACTED]"),
    (
        re.compile(r"Traceback \(most recent call last\)[\s\S]*", re.IGNORECASE),
        "[TRACEBACK_REDACTED]",
    ),
)


def sanitize_error_message(value: str | None, max_length: int = 500) -> str | None:
    if not value:
        return None

    sanitized = value.strip()
    if not sanitized:
        return None

    for pattern, replacement in _REDACTION_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)

    if len(sanitized) > max_length:
        sanitized = f"{sanitized[:max_length]}...[TRUNCATED]"
    return sanitized


def compute_next_retry_at(
    attempt_count: int,
    retry_base_seconds: float,
    retry_max_seconds: float,
    now: datetime,
) -> datetime:
    exponent = max(attempt_count - 1, 0)
    delay = min(retry_base_seconds * (2**exponent), retry_max_seconds)
    return now + timedelta(seconds=delay)


def reclaim_stale_processing(
    db: Session,
    *,
    stale_timeout_seconds: float,
    now: datetime,
) -> int:
    cutoff = now - timedelta(seconds=stale_timeout_seconds)
    stale = db.scalars(
        select(NotificationDelivery)
        .where(
            NotificationDelivery.status == "PROCESSING",
            NotificationDelivery.updated_at < cutoff,
        )
        .with_for_update(skip_locked=True)
    ).all()

    reclaimed = 0
    for delivery in stale:
        delivery.updated_at = now
        if delivery.attempt_count >= delivery.max_attempts:
            # Claiming consumed the final attempt. Do not submit again; the
            # provider may already have accepted the delivery before the
            # process crashed, so an exhausted stale row is terminal.
            delivery.status = "PERMANENT_FAILED"
            delivery.delivered_at = None
            delivery.next_retry_at = None
            delivery.last_error = (
                delivery.last_error or "Notification delivery attempts exhausted"
            )
            continue

        delivery.status = "PENDING"
        delivery.next_retry_at = None
        reclaimed += 1

    if stale:
        db.commit()
    return reclaimed


def claim_due_deliveries(
    db: Session,
    *,
    batch_size: int,
    now: datetime,
) -> list[UUID]:
    statement = (
        select(NotificationDelivery)
        .where(
            or_(
                NotificationDelivery.status == "PENDING",
                and_(
                    NotificationDelivery.status == "FAILED",
                    NotificationDelivery.next_retry_at <= now,
                ),
            )
        )
        .order_by(NotificationDelivery.created_at.asc(), NotificationDelivery.id.asc())
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    claimed = db.scalars(statement).all()
    for delivery in claimed:
        delivery.status = "PROCESSING"
        delivery.attempt_count += 1
        delivery.updated_at = now

    if claimed:
        db.commit()
    return [delivery.id for delivery in claimed]


def load_notification_message(
    db: Session,
    delivery_id: UUID,
) -> NotificationMessage | None:
    row = db.execute(
        select(NotificationDelivery, NotificationEvent, User)
        .join(NotificationEvent, NotificationDelivery.event_id == NotificationEvent.id)
        .outerjoin(User, NotificationEvent.user_id == User.id)
        .where(NotificationDelivery.id == delivery_id)
    ).one_or_none()

    if row is None:
        return None

    _, event, user = row
    return NotificationMessage(
        event_id=event.id,
        event_type=cast(NotificationEventType, event.event_type),
        monitor_id=event.monitor_id,
        monitor_name=event.monitor_name,
        failure_reason=event.failure_reason,
        user_id=event.user_id,
        incident_id=event.incident_id,
        recipient_email=user.email if user is not None else None,
        created_at=event.created_at,
        failure_threshold=event.failure_threshold,
        recovery_threshold=event.recovery_threshold,
        consecutive_count=event.consecutive_count,
    )


def finalize_delivery(
    db: Session,
    *,
    delivery_id: UUID,
    result: DeliveryResult,
    retry_base_seconds: float,
    retry_max_seconds: float,
    now: datetime,
    notification_id: UUID | None = None,
    user_id: UUID | None = None,
) -> str:
    delivery = db.get(NotificationDelivery, delivery_id)
    if delivery is None:
        return "missing"
    if delivery.status != "PROCESSING":
        return "skipped"

    sanitized_error = sanitize_error_message(result.error)
    delivery.updated_at = now

    if result.success:
        delivery.status = "DELIVERED"
        delivery.delivered_at = now
        delivery.next_retry_at = None
        delivery.last_error = None
        delivery.provider_reference = result.provider_reference
        outcome = "delivered"
    elif result.skip:
        delivery.status = "SKIPPED"
        delivery.delivered_at = None
        delivery.next_retry_at = None
        delivery.last_error = sanitized_error or "Delivery skipped"
        outcome = "skipped_delivery"
    elif result.retryable and delivery.attempt_count < delivery.max_attempts:
        delivery.status = "FAILED"
        delivery.delivered_at = None
        delivery.next_retry_at = compute_next_retry_at(
            delivery.attempt_count,
            retry_base_seconds,
            retry_max_seconds,
            now,
        )
        delivery.last_error = sanitized_error or "Notification delivery failed"
        outcome = "retry_scheduled"
    else:
        delivery.status = "PERMANENT_FAILED"
        delivery.delivered_at = None
        delivery.next_retry_at = None
        delivery.last_error = sanitized_error or "Notification delivery failed"
        outcome = "permanent_failed"

    db.commit()

    if user_id is not None and notification_id is not None:
        from app.services.notification_websocket import (
            publish_notification_updated_event,
        )

        publish_notification_updated_event(
            user_id,
            notification_id=notification_id,
            delivery_id=delivery.id,
            status=delivery.status,
            attempt_count=delivery.attempt_count,
            max_attempts=delivery.max_attempts,
            delivered_at=delivery.delivered_at,
            next_retry_at=delivery.next_retry_at,
            occurred_at=now,
        )

    return outcome


def process_delivery(
    session_factory: Callable[[], Session],
    provider: NotificationProvider,
    *,
    delivery_id: UUID,
    retry_base_seconds: float,
    retry_max_seconds: float,
    now: datetime,
) -> str:
    db = session_factory()
    try:
        message = load_notification_message(db, delivery_id)
    finally:
        db.close()

    if message is None:
        return "missing"

    try:
        result = provider.deliver(message)
    except Exception as exc:
        result = DeliveryResult(
            success=False,
            retryable=True,
            error=f"{type(exc).__name__}: provider delivery raised an exception",
        )

    db = session_factory()
    try:
        return finalize_delivery(
            db,
            delivery_id=delivery_id,
            result=result,
            retry_base_seconds=retry_base_seconds,
            retry_max_seconds=retry_max_seconds,
            now=now,
            notification_id=message.event_id if message is not None else None,
            user_id=message.user_id if message is not None else None,
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def process_available_deliveries(
    session_factory: Callable[[], Session],
    provider: NotificationProvider,
    *,
    batch_size: int,
    stale_timeout_seconds: float,
    retry_base_seconds: float,
    retry_max_seconds: float,
    now: datetime | None = None,
) -> list[str]:
    current_time = now or datetime.now(timezone.utc)

    db = session_factory()
    try:
        reclaimed = reclaim_stale_processing(
            db,
            stale_timeout_seconds=stale_timeout_seconds,
            now=current_time,
        )
        if reclaimed:
            logger.warning("Reclaimed %s stale notification deliveries", reclaimed)
        delivery_ids = claim_due_deliveries(
            db,
            batch_size=batch_size,
            now=current_time,
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    outcomes: list[str] = []
    for delivery_id in delivery_ids:
        try:
            outcome = process_delivery(
                session_factory,
                provider,
                delivery_id=delivery_id,
                retry_base_seconds=retry_base_seconds,
                retry_max_seconds=retry_max_seconds,
                now=current_time,
            )
        except Exception:
            logger.exception(
                "Unexpected failure finalizing notification delivery %s",
                delivery_id,
            )
            outcome = "error"
        outcomes.append(outcome)
    return outcomes
