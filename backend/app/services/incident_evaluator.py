import hashlib
import logging
import struct
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import and_, desc, or_, select, text
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.schemas.notification import NotificationEventType
from app.services.analytics_service import get_monitor_health_service
from app.services.notification_events import record_incident_notification
from app.services.notification_websocket import (
    publish_incident_event,
    publish_monitor_health_event,
    publish_notification_event,
)


logger = logging.getLogger(__name__)


def _advisory_lock_key(monitor_id: UUID) -> tuple[int, int]:
    digest = hashlib.sha256(
        f"averisq.incident.evaluation:{monitor_id}".encode("utf-8")
    ).digest()
    return struct.unpack(">ii", digest[:8])


def _result_is_older_or_equal(
    checked_at,
    result_id: UUID,
    watermark_checked_at,
    watermark_result_id: UUID | None,
) -> bool:
    if checked_at < watermark_checked_at:
        return True

    if checked_at > watermark_checked_at:
        return False

    if watermark_result_id is None:
        return True

    return result_id <= watermark_result_id


def _mark_processing_completed(db: Session, result_id: UUID) -> None:
    from app.models.result_processing import MonitorResultProcessing

    now = datetime.now(timezone.utc)
    row = db.get(MonitorResultProcessing, result_id)
    if row is None or row.status == "COMPLETED":
        return
    row.status = "COMPLETED"
    row.completed_at = now
    row.updated_at = now
    # next_attempt_at is intentionally retained: it is non-null in the durable
    # queue schema and is ignored once status is COMPLETED.
    row.claim_expires_at = None


def _consecutive_count(results: list[MonitorResult], *, success: bool) -> int:
    count = 0

    for result in results:
        if result.is_success is not success:
            break
        count += 1

    return count


def _publish_incident_lifecycle(
    db: Session,
    *,
    monitor: Monitor,
    incident: Incident,
    result: MonitorResult,
) -> None:
    action = "opened" if incident.status == "OPEN" else "resolved"
    occurred_at = incident.resolved_at or incident.opened_at

    publish_incident_event(
        monitor.user_id,
        action=action,
        incident_id=incident.id,
        monitor_id=monitor.id,
        monitor_name=monitor.name,
        status=incident.status,
        opened_at=incident.opened_at,
        resolved_at=incident.resolved_at,
        failure_reason=incident.failure_reason,
        check_id=result.id,
    )

    try:
        health = get_monitor_health_service(
            db,
            monitor.user_id,
            monitor.id,
            now=occurred_at + timedelta(microseconds=1),
        )
    except Exception:
        logger.exception("Incident health WebSocket projection failed")
        return

    if health is None:
        return

    publish_monitor_health_event(
        monitor.user_id,
        monitor_id=monitor.id,
        monitor_name=monitor.name,
        health=health.health,
        reason="incident",
        incident_id=incident.id,
        check_id=result.id,
        open_incidents=health.open_incidents,
        occurred_at=occurred_at,
    )


def _publish_check_health(
    db: Session,
    *,
    monitor: Monitor,
    result: MonitorResult,
) -> None:
    try:
        health = get_monitor_health_service(
            db,
            monitor.user_id,
            monitor.id,
            now=result.checked_at + timedelta(microseconds=1),
        )
    except Exception:
        logger.exception("Check health WebSocket projection failed")
        return

    if health is None:
        return

    publish_monitor_health_event(
        monitor.user_id,
        monitor_id=monitor.id,
        monitor_name=monitor.name,
        health=health.health,
        reason="check",
        check_id=result.id,
        open_incidents=health.open_incidents,
        occurred_at=result.checked_at,
    )


def evaluate_completed_check(
    db: Session,
    monitor_id: UUID,
    result_id: UUID,
    *,
    notification_provider: str = "dry-run",
    notification_max_attempts: int = 5,
) -> Incident | None:
    lock_key = _advisory_lock_key(monitor_id)

    try:
        db.execute(
            text("SELECT pg_advisory_xact_lock(:key_one, :key_two)"),
            {"key_one": lock_key[0], "key_two": lock_key[1]},
        )

        monitor = db.scalar(
            select(Monitor)
            .where(Monitor.id == monitor_id)
            .with_for_update()
        )

        if monitor is None:
            _mark_processing_completed(db, result_id)
            db.commit()
            return None

        result = db.scalar(
            select(MonitorResult)
            .where(
                MonitorResult.id == result_id,
                MonitorResult.monitor_id == monitor_id,
            )
            .with_for_update()
        )

        if result is None:
            _mark_processing_completed(db, result_id)
            db.commit()
            return None

        if monitor.last_evaluated_checked_at is not None and (
            _result_is_older_or_equal(
                result.checked_at,
                result.id,
                monitor.last_evaluated_checked_at,
                monitor.last_evaluated_result_id,
            )
        ):
            _mark_processing_completed(db, result_id)
            db.commit()
            return None

        limit = max(monitor.failure_threshold, monitor.recovery_threshold)

        results = db.scalars(
            select(MonitorResult)
            .where(
                MonitorResult.monitor_id == monitor_id,
                or_(
                    MonitorResult.checked_at < result.checked_at,
                    and_(
                        MonitorResult.checked_at == result.checked_at,
                        MonitorResult.id <= result.id,
                    ),
                ),
            )
            .order_by(
                desc(MonitorResult.checked_at),
                desc(MonitorResult.id),
            )
            .limit(limit)
        ).all()

        consecutive_failures = _consecutive_count(results, success=False)
        consecutive_successes = _consecutive_count(results, success=True)

        open_incident = db.scalar(
            select(Incident)
            .where(
                Incident.monitor_id == monitor_id,
                Incident.status == "OPEN",
            )
            .order_by(
                desc(Incident.opened_at),
                desc(Incident.id),
            )
            .with_for_update()
            .limit(1)
        )

        changed_incident: Incident | None = None
        notification_event = None

        if (
            open_incident is None
            and consecutive_failures >= monitor.failure_threshold
        ):
            changed_incident = Incident(
                id=uuid4(),
                monitor_id=monitor_id,
                status="OPEN",
                opened_at=result.checked_at,
                resolved_at=None,
                failure_reason=result.error_message,
            )
            db.add(changed_incident)

        elif (
            open_incident is not None
            and consecutive_successes >= monitor.recovery_threshold
        ):
            open_incident.status = "RESOLVED"
            open_incident.resolved_at = result.checked_at
            changed_incident = open_incident

        if changed_incident is not None:
            event_type: NotificationEventType = (
                "INCIDENT_OPENED"
                if changed_incident.status == "OPEN"
                else "INCIDENT_RESOLVED"
            )
            notification_event = record_incident_notification(
                db,
                incident_id=changed_incident.id,
                user_id=monitor.user_id,
                monitor_id=monitor.id,
                monitor_name=monitor.name,
                failure_reason=changed_incident.failure_reason,
                event_type=event_type,
                provider=notification_provider,
                max_attempts=notification_max_attempts,
                failure_threshold=monitor.failure_threshold,
                recovery_threshold=monitor.recovery_threshold,
                consecutive_count=(
                    consecutive_failures
                    if event_type == "INCIDENT_OPENED"
                    else consecutive_successes
                ),
            )

        monitor.last_evaluated_checked_at = result.checked_at
        monitor.last_evaluated_result_id = result.id
        _mark_processing_completed(db, result_id)

        db.commit()

        if changed_incident is not None:
            db.refresh(changed_incident)
            _publish_incident_lifecycle(
                db,
                monitor=monitor,
                incident=changed_incident,
                result=result,
            )
        else:
            _publish_check_health(db, monitor=monitor, result=result)

        if notification_event is not None:
            db.refresh(notification_event)
            publish_notification_event(
                notification_event,
                failure_threshold=monitor.failure_threshold,
                consecutive_failures=(
                    consecutive_failures
                    if notification_event.event_type == "INCIDENT_OPENED"
                    else None
                ),
                recovery_threshold=monitor.recovery_threshold,
                consecutive_successes=(
                    consecutive_successes
                    if notification_event.event_type == "INCIDENT_RESOLVED"
                    else None
                ),
            )

        return changed_incident

    except Exception:
        db.rollback()
        raise


def evaluate_scheduler_check(
    db: Session,
    monitor: Monitor,
    result: object,
) -> Incident | None:
    if not isinstance(result, MonitorResult):
        return None

    from app.core.config import settings

    return evaluate_completed_check(
        db,
        monitor.id,
        result.id,
        notification_provider=settings.notification_provider,
        notification_max_attempts=settings.notification_max_attempts,
    )
