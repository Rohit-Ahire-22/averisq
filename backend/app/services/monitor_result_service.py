from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.monitor_result import MonitorResult
from app.schemas.monitor_result import (
    MonitorResultDetailResponse,
    MonitorStatisticsResponse,
    ResultStatusClass,
)
from app.services.monitor_service import get_monitor_by_id_service


STATUS_CLASS_RANGES = {
    "2xx": (200, 300),
    "3xx": (300, 400),
    "4xx": (400, 500),
    "5xx": (500, 600),
}


def _result_conditions(
    *,
    is_success: bool | None,
    status_class: ResultStatusClass | None,
    checked_after: datetime | None,
    checked_before: datetime | None,
):
    conditions = []

    if is_success is not None:
        conditions.append(MonitorResult.is_success.is_(is_success))

    if status_class == "network":
        conditions.append(MonitorResult.status_code.is_(None))
    elif status_class in STATUS_CLASS_RANGES:
        lower, upper = STATUS_CLASS_RANGES[status_class]
        conditions.append(MonitorResult.status_code >= lower)
        conditions.append(MonitorResult.status_code < upper)

    if checked_after is not None:
        conditions.append(MonitorResult.checked_at >= checked_after)

    if checked_before is not None:
        conditions.append(MonitorResult.checked_at <= checked_before)

    return conditions


def _error_category(result: MonitorResult) -> str | None:
    if result.is_success:
        return None

    message = (result.error_message or "").lower()

    if "timed out" in message:
        return "timeout"
    if "connection" in message or "dns" in message or "hostname" in message:
        return "network"
    if result.status_code is not None and 500 <= result.status_code < 600:
        return "server_error"
    if result.status_code is not None and 400 <= result.status_code < 500:
        return "client_error"
    if result.status_code is not None:
        return "unexpected_status"
    return "unknown"


def get_monitor_results_service(
    db: Session,
    monitor_id: UUID,
    user_id: UUID,
    limit: int,
    offset: int,
    *,
    is_success: bool | None = None,
    status_class: ResultStatusClass | None = None,
    checked_after: datetime | None = None,
    checked_before: datetime | None = None,
) -> tuple[list[MonitorResult], int] | None:
    monitor = get_monitor_by_id_service(
        db=db,
        monitor_id=monitor_id,
        user_id=user_id,
    )

    if monitor is None:
        return None

    conditions = _result_conditions(
        is_success=is_success,
        status_class=status_class,
        checked_after=checked_after,
        checked_before=checked_before,
    )

    total = db.scalar(
        select(func.count())
        .select_from(MonitorResult)
        .where(MonitorResult.monitor_id == monitor_id, *conditions)
    ) or 0

    statement = (
        select(MonitorResult)
        .where(MonitorResult.monitor_id == monitor_id, *conditions)
        .order_by(
            MonitorResult.checked_at.desc(),
            MonitorResult.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )

    results = list(db.scalars(statement).all())

    return results, total


def get_monitor_result_detail_service(
    db: Session,
    monitor_id: UUID,
    result_id: UUID,
    user_id: UUID,
) -> MonitorResultDetailResponse | None:
    monitor = get_monitor_by_id_service(
        db=db,
        monitor_id=monitor_id,
        user_id=user_id,
    )

    if monitor is None:
        return None

    result = db.scalar(
        select(MonitorResult).where(
            MonitorResult.id == result_id,
            MonitorResult.monitor_id == monitor_id,
        )
    )

    if result is None:
        return None

    return MonitorResultDetailResponse(
        id=result.id,
        monitor_id=result.monitor_id,
        status_code=result.status_code,
        response_time_ms=result.response_time_ms,
        is_success=result.is_success,
        error_message=result.error_message,
        checked_at=result.checked_at,
        monitor_name=monitor.name,
        monitor_url=monitor.url,
        error_category=_error_category(result),
    )


def _calculate_success_rate(
    successful_checks: int,
    total_checks: int,
) -> float:
    if total_checks == 0:
        return 0.0

    rate = (
        Decimal(successful_checks)
        / Decimal(total_checks)
        * Decimal(100)
    )

    return float(
        rate.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )
    )


def get_monitor_statistics_service(
    db: Session,
    monitor_id: UUID,
    user_id: UUID,
) -> MonitorStatisticsResponse | None:
    monitor = get_monitor_by_id_service(
        db=db,
        monitor_id=monitor_id,
        user_id=user_id,
    )

    if monitor is None:
        return None

    statement = (
        select(
            func.count().label("total_checks"),
            func.coalesce(
                func.sum(
                    case(
                        (MonitorResult.is_success.is_(True), 1),
                        else_=0,
                    )
                ),
                0,
            ).label("successful_checks"),
            func.coalesce(
                func.sum(
                    case(
                        (MonitorResult.is_success.is_(False), 1),
                        else_=0,
                    )
                ),
                0,
            ).label("failed_checks"),
            func.avg(
                MonitorResult.response_time_ms
            ).label("average_response_time_ms"),
        )
        .select_from(MonitorResult)
        .where(MonitorResult.monitor_id == monitor_id)
    )

    row = db.execute(statement).one()

    total_checks = int(row.total_checks or 0)
    successful_checks = int(row.successful_checks or 0)
    failed_checks = int(row.failed_checks or 0)
    average_response_time_ms = (
        float(row.average_response_time_ms)
        if row.average_response_time_ms is not None
        else None
    )

    return MonitorStatisticsResponse(
        total_checks=total_checks,
        successful_checks=successful_checks,
        failed_checks=failed_checks,
        success_rate_percentage=_calculate_success_rate(
            successful_checks,
            total_checks,
        ),
        average_response_time_ms=average_response_time_ms,
    )
