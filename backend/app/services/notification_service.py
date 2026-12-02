import logging
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.notification import NotificationDelivery, NotificationEvent
from app.schemas.notification import NotificationEventType
from app.services.notification_websocket import (
    publish_notification_read_event,
    publish_notifications_read_all_event,
)


logger = logging.getLogger(__name__)


def _safe_publish(publish, *args) -> None:
    try:
        publish(*args)
    except Exception:
        logger.exception("Notification read-state broadcast failed")


def list_notifications_service(
    db: Session,
    user_id: UUID,
    limit: int,
    offset: int,
    event_type: NotificationEventType | None = None,
    monitor_id: UUID | None = None,
    incident_id: UUID | None = None,
):
    conditions = [NotificationEvent.user_id == user_id]

    if event_type is not None:
        conditions.append(NotificationEvent.event_type == event_type)
    if monitor_id is not None:
        conditions.append(NotificationEvent.monitor_id == monitor_id)
    if incident_id is not None:
        conditions.append(NotificationEvent.incident_id == incident_id)

    count_statement = (
        select(func.count())
        .select_from(NotificationEvent)
        .where(*conditions)
    )
    total = db.scalar(count_statement) or 0

    statement = (
        select(NotificationEvent)
        .where(*conditions)
        .order_by(NotificationEvent.created_at.desc(), NotificationEvent.id.desc())
        .limit(limit)
        .offset(offset)
    )
    events = db.scalars(statement).all()
    return events, total


def get_notification_by_id_service(
    db: Session,
    notification_id: UUID,
    user_id: UUID,
) -> NotificationEvent | None:
    return db.scalar(
        select(NotificationEvent).where(
            NotificationEvent.id == notification_id,
            NotificationEvent.user_id == user_id,
        )
    )


def list_deliveries_for_event_service(
    db: Session,
    event_id: UUID,
    user_id: UUID,
) -> list[NotificationDelivery]:
    statement = (
        select(NotificationDelivery)
        .join(NotificationEvent, NotificationDelivery.event_id == NotificationEvent.id)
        .where(
            NotificationDelivery.event_id == event_id,
            NotificationEvent.user_id == user_id,
        )
        .order_by(NotificationDelivery.created_at.asc(), NotificationDelivery.id.asc())
    )
    return list(db.scalars(statement).all())


def get_unread_notifications_count_service(db: Session, user_id: UUID) -> int:
    return db.scalar(
        select(func.count())
        .select_from(NotificationEvent)
        .where(
            NotificationEvent.user_id == user_id,
            NotificationEvent.read_at.is_(None),
        )
    ) or 0


def mark_notification_as_read_service(
    db: Session,
    notification_id: UUID,
    user_id: UUID,
) -> NotificationEvent | None:
    now = datetime.now(timezone.utc)
    result = db.execute(
        update(NotificationEvent)
        .where(
            NotificationEvent.id == notification_id,
            NotificationEvent.user_id == user_id,
            NotificationEvent.read_at.is_(None),
        )
        .values(read_at=now)
        .returning(NotificationEvent.id)
    )
    updated_id = result.scalar_one_or_none()

    if updated_id is None:
        event = get_notification_by_id_service(db, notification_id, user_id)
        if event is None:
            return None
        unread_count = get_unread_notifications_count_service(db, user_id)
        if event.read_at is not None:
            _safe_publish(
                publish_notification_read_event,
                user_id,
                event.id,
                event.read_at,
                unread_count,
            )
        return event

    unread_count = get_unread_notifications_count_service(db, user_id)
    db.commit()
    event = db.get(NotificationEvent, updated_id)
    _safe_publish(
        publish_notification_read_event,
        user_id,
        updated_id,
        now,
        unread_count,
    )
    return event


def mark_all_notifications_as_read_service(db: Session, user_id: UUID) -> int:
    now = datetime.now(timezone.utc)
    result = db.execute(
        update(NotificationEvent)
        .where(
            NotificationEvent.user_id == user_id,
            NotificationEvent.read_at.is_(None),
        )
        .values(read_at=now)
        .returning(NotificationEvent.id)
    )
    notification_ids = [row[0] for row in result.all()]
    unread_count = get_unread_notifications_count_service(db, user_id)
    db.commit()
    _safe_publish(
        publish_notifications_read_all_event,
        user_id,
        notification_ids,
        now,
        unread_count,
    )
    return len(notification_ids)
