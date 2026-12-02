from datetime import datetime, timedelta, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.monitor_result import MonitorResult
from app.schemas.incident import IncidentTimelineEvent, IncidentTimelineResponse
from app.services.incident_service import get_incident_by_id_service
from app.services.monitor_service import get_monitor_by_id_service


TIMELINE_CHECK_LIMIT = 50


def _describe_check(result: MonitorResult) -> str:
    parts = []

    if result.status_code is None:
        parts.append("No HTTP status recorded")
    else:
        parts.append(f"Status {result.status_code}")

    parts.append(f"{result.response_time_ms} ms response time")

    if result.error_message:
        parts.append(result.error_message)

    return "; ".join(parts)


def _check_event(
    result: MonitorResult,
    *,
    kind: str,
    title: str,
) -> IncidentTimelineEvent:
    return IncidentTimelineEvent(
        kind=kind,
        source="derived",
        occurred_at=result.checked_at,
        title=title,
        description=_describe_check(result),
        result_id=result.id,
        status_code=result.status_code,
        is_success=result.is_success,
    )


def get_incident_timeline_service(
    db: Session,
    incident_id: UUID,
    user_id: UUID,
) -> IncidentTimelineResponse | None:
    incident = get_incident_by_id_service(
        db=db,
        incident_id=incident_id,
        user_id=user_id,
    )

    if incident is None:
        return None

    monitor = get_monitor_by_id_service(
        db=db,
        monitor_id=incident.monitor_id,
        user_id=user_id,
    )

    if monitor is None:
        return None

    end_time = incident.resolved_at or datetime.now(timezone.utc)
    window_seconds = monitor.interval * max(
        monitor.failure_threshold,
        monitor.recovery_threshold,
    )
    window_start = incident.opened_at - timedelta(seconds=window_seconds)

    results = list(
        db.scalars(
            select(MonitorResult)
            .where(
                MonitorResult.monitor_id == monitor.id,
                MonitorResult.checked_at >= window_start,
                MonitorResult.checked_at <= end_time,
            )
            .order_by(
                MonitorResult.checked_at,
                MonitorResult.id,
            )
        ).all()
    )

    events: list[IncidentTimelineEvent] = []

    failures_before = [
        result for result in results if result.checked_at <= incident.opened_at
    ]
    leading_failures: list[MonitorResult] = []

    for result in reversed(failures_before):
        if result.is_success or len(leading_failures) >= monitor.failure_threshold:
            break
        leading_failures.append(result)

    for result in reversed(leading_failures):
        events.append(
            _check_event(
                result,
                kind="failed_check",
                title="Failed check before incident",
            )
        )

    events.append(
        IncidentTimelineEvent(
            kind="incident_opened",
            source="persisted",
            occurred_at=incident.opened_at,
            title="Incident opened",
            description=incident.failure_reason,
        )
    )

    during = [
        result for result in results if result.checked_at > incident.opened_at
    ]
    recovery_ids: set[UUID] = set()

    for result in reversed(during):
        if not result.is_success or len(recovery_ids) >= monitor.recovery_threshold:
            break
        recovery_ids.add(result.id)

    truncated = len(during) > TIMELINE_CHECK_LIMIT
    visible_during = during[-TIMELINE_CHECK_LIMIT:]

    for result in visible_during:
        if result.id in recovery_ids:
            events.append(
                _check_event(
                    result,
                    kind="recovery_check",
                    title="Successful check during recovery",
                )
            )
        else:
            events.append(
                _check_event(
                    result,
                    kind="check",
                    title=(
                        "Successful check during incident"
                        if result.is_success
                        else "Failed check during incident"
                    ),
                )
            )

    if incident.resolved_at is not None:
        events.append(
            IncidentTimelineEvent(
                kind="incident_resolved",
                source="persisted",
                occurred_at=incident.resolved_at,
                title="Incident resolved",
                description="Resolution timestamp recorded by backend.",
            )
        )

    return IncidentTimelineResponse(
        incident_id=incident.id,
        events=events,
        result_count=len(results),
        truncated=truncated,
    )
