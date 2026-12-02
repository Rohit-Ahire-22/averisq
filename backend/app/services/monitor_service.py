
import json
import logging
from datetime import datetime, timedelta, timezone
from uuid import uuid4, UUID

from sqlalchemy import select,func
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from app.core.config import settings
from app.core.quotas import lock_user_quota, raise_if_over_quota
from app.models.monitor import Monitor
from app.schemas.monitor import MonitorCreate, MonitorUpdate
from app.services.analytics_service import get_monitor_health_service
from app.services.notification_websocket import (
    publish_monitor_config_event,
    publish_monitor_health_event,
)
from app.services.status_page_service import invalidate_public_status_page_cache


logger = logging.getLogger(__name__)

CLEARABLE_UPDATE_FIELDS = {
    "expected_status_code",
    "request_body",
    "request_headers",
}


def _serialize_request_headers(headers: dict[str, str]) -> str | None:
    if not headers:
        return None
    return json.dumps(headers, separators=(",", ":"), sort_keys=True)


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _rescheduled_next_check_at(
    monitor: Monitor,
    new_interval_seconds: int,
    *,
    now: datetime | None = None,
) -> datetime:
    current_time = _as_utc(now) or datetime.now(timezone.utc)
    old_interval = timedelta(seconds=monitor.interval)
    new_interval = timedelta(seconds=new_interval_seconds)
    planned = _as_utc(monitor.next_check_at)

    if planned is None:
        return current_time

    anchor = planned - old_interval
    candidate = anchor + new_interval

    if candidate <= current_time:
        return current_time

    return candidate


def _publish_config_health(
    db: Session,
    *,
    user_id: UUID,
    monitor_id: UUID,
    monitor_name: str,
    reason: str,
    health: str | None = None,
    open_incidents: int = 0,
    occurred_at=None,
) -> None:
    if health is None:
        try:
            projection = get_monitor_health_service(db, user_id, monitor_id)
        except Exception:
            logger.exception("Configuration health WebSocket projection failed")
            return
        if projection is None:
            return
        health = projection.health
        open_incidents = projection.open_incidents

    publish_monitor_health_event(
        user_id,
        monitor_id=monitor_id,
        monitor_name=monitor_name,
        health=health,
        reason=reason,
        open_incidents=open_incidents,
        occurred_at=occurred_at,
    )


def create_monitor_service(
    db: Session,
    monitor: MonitorCreate,
    user_id: UUID
):
    lock_user_quota(db, user_id, "monitors")
    used = db.scalar(
        select(func.count())
        .select_from(Monitor)
        .where(Monitor.user_id == user_id)
    ) or 0
    if used >= settings.max_monitors_per_user:
        db.rollback()
        raise_if_over_quota(
            resource="monitors",
            used=used,
            limit=settings.max_monitors_per_user,
            message=(
                f"Monitor quota reached: {used} of {settings.max_monitors_per_user} "
                "monitors are in use. Delete a monitor to create another."
            ),
        )

    active_used = db.scalar(
        select(func.count())
        .select_from(Monitor)
        .where(
            Monitor.user_id == user_id,
            Monitor.status == "active",
        )
    ) or 0
    if active_used >= settings.max_active_monitors_per_user:
        db.rollback()
        raise_if_over_quota(
            resource="active_monitors",
            used=active_used,
            limit=settings.max_active_monitors_per_user,
            message=(
                "Active monitor quota reached: "
                f"{active_used} of {settings.max_active_monitors_per_user} "
                "monitors are active. Pause or delete an active monitor first."
            ),
        )

    new_monitor = Monitor(
        id=uuid4(),
        user_id=user_id,
        name=monitor.name,
        url=str(monitor.url),
        interval=monitor.interval,
        next_check_at=datetime.now(timezone.utc),
        check_claimed_at=None,
        claim_expires_at=None,
        failure_threshold=monitor.failure_threshold,
        recovery_threshold=monitor.recovery_threshold,
        status="active",
        method=monitor.method,
        timeout_seconds=monitor.timeout_seconds,
        expected_status_code=monitor.expected_status_code,
        request_headers_json=_serialize_request_headers(monitor.request_headers),
        request_body=(
            monitor.request_body
            if monitor.method not in {"GET", "HEAD"}
            else None
        ),
    )

    try:
        db.add(new_monitor)
        db.commit()
        db.refresh(new_monitor)

    except IntegrityError:
        db.rollback()
        raise

    invalidate_public_status_page_cache()

    publish_monitor_config_event(
        user_id,
        action="created",
        monitor_id=new_monitor.id,
        monitor_name=new_monitor.name,
        status=new_monitor.status,
        interval=new_monitor.interval,
        failure_threshold=new_monitor.failure_threshold,
        recovery_threshold=new_monitor.recovery_threshold,
    )
    _publish_config_health(
        db,
        user_id=user_id,
        monitor_id=new_monitor.id,
        monitor_name=new_monitor.name,
        reason="configuration",
        health="no_data",
        occurred_at=new_monitor.created_at,
    )

    return new_monitor


def get_all_monitors_service(
    db: Session,
    user_id: UUID,
    limit: int,
    offset: int
):
    count_statement = (
        select(func.count())
        .select_from(Monitor)
        .where(Monitor.user_id == user_id)
    )

    total = db.scalar(count_statement)

    statement = (
        select(Monitor)
        .where(Monitor.user_id == user_id)
        .order_by(
            Monitor.created_at.desc(),
            Monitor.id.desc()
        )
        .limit(limit)
        .offset(offset)
    )

    monitors = db.scalars(statement).all()

    return monitors, total


def get_monitor_by_id_service(
    db: Session,
    monitor_id: UUID,
    user_id: UUID
):
    statement = select(Monitor).where(
        Monitor.id == monitor_id,
        Monitor.user_id == user_id
    )

    monitor = db.scalar(statement)
    return monitor

def update_monitor_service(
    db: Session,
    monitor_id: UUID,
    monitor_update: MonitorUpdate,
    user_id: UUID
):
    existing_monitor = get_monitor_by_id_service(
        db=db,
        monitor_id=monitor_id,
        user_id=user_id
    )

    if existing_monitor is None:
        return None

    update_data = {
        field: value
        for field, value in monitor_update.model_dump(
            exclude_unset=True
        ).items()
        if value is not None or field in CLEARABLE_UPDATE_FIELDS
    }

    if not update_data:
        return existing_monitor

    new_status = update_data.get("status")
    if new_status == "active" and existing_monitor.status != "active":
        lock_user_quota(db, user_id, "monitors")
        active_used = db.scalar(
            select(func.count())
            .select_from(Monitor)
            .where(
                Monitor.user_id == user_id,
                Monitor.status == "active",
            )
        ) or 0
        if active_used >= settings.max_active_monitors_per_user:
            db.rollback()
            raise_if_over_quota(
                resource="active_monitors",
                used=active_used,
                limit=settings.max_active_monitors_per_user,
                message=(
                    "Active monitor quota reached: "
                    f"{active_used} of {settings.max_active_monitors_per_user} "
                    "monitors are active. Pause or delete an active monitor first."
                ),
            )

    now = datetime.now(timezone.utc)

    new_interval = update_data.get("interval")
    if new_interval is not None and new_interval != existing_monitor.interval:
        update_data["next_check_at"] = _rescheduled_next_check_at(
            existing_monitor,
            new_interval,
            now=now,
        )
        update_data["check_claimed_at"] = None
        update_data["claim_expires_at"] = None

    if new_status is not None and new_status != existing_monitor.status:
        update_data["next_check_at"] = now if new_status == "active" else None
        update_data["check_claimed_at"] = None
        update_data["claim_expires_at"] = None

    for field, value in update_data.items():

        if field == "url":
            value = str(value)

        if field == "request_headers":
            existing_monitor.request_headers_json = _serialize_request_headers(value)
            continue

        setattr(existing_monitor, field, value)

    if existing_monitor.method in {"GET", "HEAD"}:
        existing_monitor.request_body = None

    try:
        db.commit()
        db.refresh(existing_monitor)
    except IntegrityError:
        db.rollback()
        raise

    invalidate_public_status_page_cache()

    publish_monitor_config_event(
        user_id,
        action="updated",
        monitor_id=existing_monitor.id,
        monitor_name=existing_monitor.name,
        status=existing_monitor.status,
        interval=existing_monitor.interval,
        failure_threshold=existing_monitor.failure_threshold,
        recovery_threshold=existing_monitor.recovery_threshold,
    )
    _publish_config_health(
        db,
        user_id=user_id,
        monitor_id=existing_monitor.id,
        monitor_name=existing_monitor.name,
        reason="configuration",
    )

    return existing_monitor


def delete_monitor_service(
    db: Session,
    monitor_id: UUID,
    user_id: UUID
):
    existing_monitor = get_monitor_by_id_service(
        db=db,
        monitor_id=monitor_id,
        user_id=user_id
    )

    if existing_monitor is None:
        return False

    snapshot = (
        existing_monitor.id,
        existing_monitor.name,
        existing_monitor.status,
        existing_monitor.interval,
        existing_monitor.failure_threshold,
        existing_monitor.recovery_threshold,
    )

    try:
        db.delete(existing_monitor)
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        raise

    invalidate_public_status_page_cache()

    (
        monitor_id,
        monitor_name,
        status,
        interval,
        failure_threshold,
        recovery_threshold,
    ) = snapshot

    publish_monitor_config_event(
        user_id,
        action="deleted",
        monitor_id=monitor_id,
        monitor_name=monitor_name,
        status=status,
        interval=interval,
        failure_threshold=failure_threshold,
        recovery_threshold=recovery_threshold,
    )
    _publish_config_health(
        db,
        user_id=user_id,
        monitor_id=monitor_id,
        monitor_name=monitor_name,
        reason="deleted",
        health="no_data",
    )

    return True
