import math
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.monitor import Monitor
from app.models.phase4 import RetentionState
from app.schemas.analytics import (
    ActivityEvent,
    AnalyticsBucket,
    AnalyticsRange,
    DashboardAnalyticsResponse,
    DashboardKpis,
    MonitorAnalyticsKpis,
    MonitorAnalyticsResponse,
    MonitorHealth,
    RecentActivity,
    RecentCheck,
    RecentChecksResponse,
)


RANGE_CONFIG: dict[AnalyticsRange, tuple[timedelta, int]] = {
    AnalyticsRange.DAY: (timedelta(hours=24), 5),
    AnalyticsRange.WEEK: (timedelta(days=7), 60),
    AnalyticsRange.MONTH: (timedelta(days=30), 1440),
}

BUCKET_ORIGIN = datetime(1970, 1, 1, tzinfo=timezone.utc)

DEFINITIONS = {
    "success_rate": (
        "successful_checks / total_checks * 100 for checks with checked_at in the "
        "selected range. It is null when no checks exist."
    ),
    "failure_rate": (
        "failed_checks / total_checks * 100. It is the exact complement of the "
        "success rate and is null when no checks exist."
    ),
    "uptime": (
        "available_buckets / observed_buckets * 100. A bucket is observed when it "
        "contains at least one check and available when it contains no failed "
        "checks. Buckets without checks are excluded, never counted as up or down."
    ),
    "average_response_time_ms": (
        "Arithmetic mean of response_time_ms for successful checks only; failed "
        "checks are excluded from the average. Global and per-monitor values are "
        "computed from the underlying measurements, never from monitor-level averages."
    ),
    "p50_response_time_ms": (
        "50th percentile of response_time_ms for successful checks only."
    ),
    "p95_response_time_ms": (
        "95th percentile of response_time_ms for successful checks only, computed "
        "from the underlying successful-check population."
    ),
    "insufficient_history": (
        "True when the range has no checks or fewer than two buckets contain "
        "checks. coverage_percentage reports observed buckets out of all buckets."
    ),
    "bucket_strategy": (
        "Buckets are aligned to UTC 5-minute, 1-hour, or 1-day boundaries for "
        "24h, 7d, and 30d ranges. Edge buckets may be partial and include only "
        "checks inside the exact selected range."
    ),
    "current_health": (
        "Current health is derived from monitor status, open incidents, and the "
        "latest consecutive success/failure streak. Historical failures inside "
        "the selected range do not keep a recovered monitor degraded."
    ),
    "data_complete": (
        "False when the selected range extends beyond the retention horizon, a "
        "daily rollup used for the 30d range predates the retained rollup window, "
        "or a historical daily rollup lacks response-time samples needed for exact "
        "percentiles. Counts remain the counts that are available, not estimates."
    ),
}


def _calculate_percentage(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None

    value = Decimal(numerator) / Decimal(denominator) * Decimal(100)
    return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _to_float(value: object) -> float | None:
    if value is None:
        return None
    return float(value)


def _align_down(value: datetime, bucket: timedelta) -> datetime:
    bucket_seconds = int(bucket.total_seconds())
    epoch_seconds = int((value - BUCKET_ORIGIN).total_seconds())
    aligned_seconds = (epoch_seconds // bucket_seconds) * bucket_seconds
    return BUCKET_ORIGIN + timedelta(seconds=aligned_seconds)


def _current_health(
    *,
    status: str,
    total_checks: int,
    open_incidents: int,
    consecutive_failures: int,
    consecutive_successes: int,
    last_failed_check_at: datetime | None,
    failure_threshold: int,
    recovery_threshold: int,
) -> str:
    if status != "active":
        return "paused"
    if total_checks == 0:
        return "no_data"
    if open_incidents > 0:
        return "unhealthy"
    if consecutive_failures >= failure_threshold and failure_threshold > 0:
        return "unhealthy"
    if consecutive_failures > 0:
        return "degraded"
    if (
        last_failed_check_at is not None
        and recovery_threshold > 1
        and 0 < consecutive_successes < recovery_threshold
    ):
        return "degraded"
    return "healthy"


def _safe_endpoint(url: str | None) -> str | None:
    if not url:
        return None

    try:
        parsed = httpx.URL(url)
        host = parsed.raw_host.decode("ascii") if parsed.raw_host else None
    except Exception:
        return None

    if not host:
        return None

    scheme = parsed.scheme.lower()
    port = f":{parsed.port}" if parsed.port else ""
    return f"{scheme}://{host}{port}"


def _monitor_filter() -> str:
    return "AND (CAST(:monitor_id AS uuid) IS NULL OR m.id = CAST(:monitor_id AS uuid))"


SUMMARY_SQL = text(
    f"""
    SELECT
        count(DISTINCT m.id) AS total_monitors,
        count(DISTINCT m.id) FILTER (WHERE m.status = 'active') AS enabled_monitors,
        count(mr.id) AS total_checks,
        count(mr.id) FILTER (WHERE mr.is_success) AS successful_checks,
        count(mr.id) FILTER (WHERE NOT mr.is_success) AS failed_checks,
        avg(mr.response_time_ms) FILTER (WHERE mr.is_success)
            AS average_response_time_ms,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY mr.response_time_ms)
            FILTER (WHERE mr.is_success) AS p50_response_time_ms,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY mr.response_time_ms)
            FILTER (WHERE mr.is_success) AS p95_response_time_ms,
        max(mr.checked_at) AS last_check_at
    FROM monitors AS m
    LEFT JOIN monitor_results AS mr
        ON mr.monitor_id = m.id
        AND mr.checked_at >= :range_start
        AND mr.checked_at < :range_end
    WHERE m.user_id = :user_id
      {_monitor_filter()}
    """
)


MONITOR_HEALTH_SQL = text(
    f"""
    SELECT
        m.id AS monitor_id,
        m.name,
        m.status = 'active' AS enabled,
        m.status,
        m.failure_threshold,
        m.recovery_threshold,
        count(mr.id) AS total_checks,
        count(mr.id) FILTER (WHERE mr.is_success) AS successful_checks,
        count(mr.id) FILTER (WHERE NOT mr.is_success) AS failed_checks,
        avg(mr.response_time_ms) FILTER (WHERE mr.is_success)
            AS average_response_time_ms,
        percentile_cont(0.5) WITHIN GROUP (ORDER BY mr.response_time_ms)
            FILTER (WHERE mr.is_success) AS p50_response_time_ms,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY mr.response_time_ms)
            FILTER (WHERE mr.is_success) AS p95_response_time_ms,
        max(mr.checked_at) AS last_check_at,
        (
            SELECT count(*)
            FROM incidents AS i
            WHERE i.monitor_id = m.id AND i.status = 'OPEN'
        ) AS open_incidents
    FROM monitors AS m
    LEFT JOIN monitor_results AS mr
        ON mr.monitor_id = m.id
        AND mr.checked_at >= :range_start
        AND mr.checked_at < :range_end
    WHERE m.user_id = :user_id
      {_monitor_filter()}
    GROUP BY m.id, m.name, m.status, m.failure_threshold, m.recovery_threshold
    ORDER BY m.created_at, m.id
    """
)


SERIES_SQL = text(
    f"""
    WITH bounds AS (
        SELECT
            CAST(:range_start AS timestamptz) AS range_start,
            CAST(:range_end AS timestamptz) AS range_end,
            CAST(:aligned_start AS timestamptz) AS aligned_start,
            CAST(:aligned_end AS timestamptz) AS aligned_end,
            CAST(:bucket AS interval) AS bucket,
            CAST(:origin AS timestamptz) AS origin
    ),
    buckets AS (
        SELECT generate_series(
            b.aligned_start,
            b.aligned_end,
            b.bucket
        ) AS bucket_start
        FROM bounds AS b
    ),
    aggregated AS (
        SELECT
            date_bin(b.bucket, mr.checked_at, b.origin) AS bucket_start,
            count(mr.id) AS total_checks,
            count(mr.id) FILTER (WHERE mr.is_success) AS successful_checks,
            count(mr.id) FILTER (WHERE NOT mr.is_success) AS failed_checks,
            avg(mr.response_time_ms) FILTER (WHERE mr.is_success)
                AS average_response_time_ms,
            min(mr.response_time_ms) FILTER (WHERE mr.is_success)
                AS min_response_time_ms,
            max(mr.response_time_ms) FILTER (WHERE mr.is_success)
                AS max_response_time_ms,
            percentile_cont(0.95) WITHIN GROUP (ORDER BY mr.response_time_ms)
                FILTER (WHERE mr.is_success) AS p95_response_time_ms
        FROM monitor_results AS mr
        JOIN monitors AS m ON m.id = mr.monitor_id
        CROSS JOIN bounds AS b
        WHERE m.user_id = :user_id
          {_monitor_filter()}
          AND mr.checked_at >= b.range_start
          AND mr.checked_at < b.range_end
        GROUP BY 1
    )
    SELECT
        buckets.bucket_start,
        least(buckets.bucket_start + bounds.bucket, bounds.range_end) AS bucket_end,
        coalesce(aggregated.total_checks, 0) AS total_checks,
        coalesce(aggregated.successful_checks, 0) AS successful_checks,
        coalesce(aggregated.failed_checks, 0) AS failed_checks,
        aggregated.average_response_time_ms,
        aggregated.min_response_time_ms,
        aggregated.max_response_time_ms,
        aggregated.p95_response_time_ms
    FROM buckets
    CROSS JOIN bounds
    LEFT JOIN aggregated ON aggregated.bucket_start = buckets.bucket_start
    ORDER BY buckets.bucket_start
    """
)


MONITOR_UPTIME_SQL = text(
    f"""
    WITH bounds AS (
        SELECT
            CAST(:range_start AS timestamptz) AS range_start,
            CAST(:range_end AS timestamptz) AS range_end,
            CAST(:bucket AS interval) AS bucket,
            CAST(:origin AS timestamptz) AS origin
    )
    SELECT
        m.id AS monitor_id,
        date_bin(b.bucket, mr.checked_at, b.origin) AS bucket_start,
        count(mr.id) AS total_checks,
        count(mr.id) FILTER (WHERE NOT mr.is_success) AS failed_checks
    FROM monitor_results AS mr
    JOIN monitors AS m ON m.id = mr.monitor_id
    CROSS JOIN bounds AS b
    WHERE m.user_id = :user_id
      {_monitor_filter()}
      AND mr.checked_at >= b.range_start
      AND mr.checked_at < b.range_end
    GROUP BY m.id, 2
    """
)


MONTH_MONITORS_SQL = text(
    f"""
    SELECT
        m.id AS monitor_id,
        m.name,
        m.status = 'active' AS enabled,
        m.status,
        m.failure_threshold,
        m.recovery_threshold,
        (
            SELECT count(*)
            FROM incidents AS i
            WHERE i.monitor_id = m.id AND i.status = 'OPEN'
        ) AS open_incidents
    FROM monitors AS m
    WHERE m.user_id = :user_id
      {_monitor_filter()}
    ORDER BY m.created_at, m.id
    """
)


MONTH_DAILY_ROWS_SQL = text(
    f"""
    SELECT
        ds.monitor_id,
        ds.day,
        ds.total_checks,
        ds.successful_checks,
        ds.failed_checks,
        ds.avg_response_time_ms AS average_response_time_ms,
        ds.min_response_time_ms,
        ds.max_response_time_ms,
        ds.p95_response_time_ms,
        ds.last_checked_at,
        ds.response_time_samples
    FROM daily_monitor_stats AS ds
    JOIN monitors AS m ON m.id = ds.monitor_id
    WHERE m.user_id = :user_id
      {_monitor_filter()}
      AND ds.day >= :daily_start_day
      AND ds.day < :daily_end_day
    ORDER BY ds.monitor_id, ds.day
    """
)


MONTH_RAW_ROWS_SQL = text(
    f"""
    SELECT
        mr.monitor_id,
        (mr.checked_at AT TIME ZONE 'UTC')::date AS day,
        count(*) AS total_checks,
        count(*) FILTER (WHERE mr.is_success) AS successful_checks,
        count(*) FILTER (WHERE NOT mr.is_success) AS failed_checks,
        avg(mr.response_time_ms) FILTER (WHERE mr.is_success)
            AS average_response_time_ms,
        min(mr.response_time_ms) FILTER (WHERE mr.is_success)
            AS min_response_time_ms,
        max(mr.response_time_ms) FILTER (WHERE mr.is_success)
            AS max_response_time_ms,
        percentile_cont(0.95) WITHIN GROUP (ORDER BY mr.response_time_ms)
            FILTER (WHERE mr.is_success) AS p95_response_time_ms,
        max(mr.checked_at) AS last_checked_at,
        jsonb_agg(mr.response_time_ms ORDER BY mr.response_time_ms)
            FILTER (WHERE mr.is_success) AS response_time_samples
    FROM monitor_results AS mr
    JOIN monitors AS m ON m.id = mr.monitor_id
    WHERE m.user_id = :user_id
      {_monitor_filter()}
      AND mr.checked_at >= :raw_start
      AND mr.checked_at < :range_end
    GROUP BY mr.monitor_id, 2
    ORDER BY mr.monitor_id, 2
    """
)


RECENT_CHECKS_SQL = text(
    f"""
    SELECT
        mr.id AS check_id,
        mr.monitor_id,
        m.name AS monitor_name,
        m.url,
        mr.checked_at,
        mr.response_time_ms,
        mr.is_success,
        mr.status_code,
        mr.error_message
    FROM monitor_results AS mr
    JOIN monitors AS m ON m.id = mr.monitor_id
    WHERE m.user_id = :user_id
      {_monitor_filter()}
    ORDER BY mr.checked_at DESC, mr.id DESC
    LIMIT :limit
    """
)


STREAK_LIMIT_SQL = text(
    """
    SELECT COALESCE(MAX(GREATEST(failure_threshold, recovery_threshold)), 1) AS streak_limit
    FROM monitors
    WHERE user_id = :user_id
      AND (CAST(:monitor_id AS uuid) IS NULL OR id = CAST(:monitor_id AS uuid))
    """
)


RECENT_RESULTS_SQL = text(
    f"""
    SELECT
        monitor_id,
        checked_at,
        id,
        is_success,
        response_time_ms,
        error_message
    FROM (
        SELECT
            mr.monitor_id,
            mr.checked_at,
            mr.id,
            mr.is_success,
            mr.response_time_ms,
            mr.error_message,
            row_number() OVER (
                PARTITION BY mr.monitor_id
                ORDER BY mr.checked_at DESC, mr.id DESC
            ) AS rn
        FROM monitor_results AS mr
        JOIN monitors AS m ON m.id = mr.monitor_id
        WHERE m.user_id = :user_id
          {_monitor_filter()}
    ) AS ranked
    WHERE rn <= :streak_limit
    ORDER BY monitor_id, checked_at DESC, id DESC
    """
)


INCIDENT_ACTIVITY_SQL = text(
    f"""
    SELECT
        i.id,
        i.monitor_id,
        m.name AS monitor_name,
        i.status,
        i.opened_at,
        i.resolved_at,
        i.failure_reason
    FROM incidents AS i
    JOIN monitors AS m ON m.id = i.monitor_id
    WHERE m.user_id = :user_id
      {_monitor_filter()}
    ORDER BY i.opened_at DESC, i.id DESC
    LIMIT 10
    """
)


def _base_params(
    *,
    user_id: UUID,
    monitor_id: UUID | None,
    duration: timedelta,
    bucket: timedelta,
    current_time: datetime,
) -> dict:
    range_start = current_time - duration
    return {
        "user_id": user_id,
        "monitor_id": monitor_id,
        "range_start": range_start,
        "range_end": current_time,
        "aligned_start": _align_down(range_start, bucket),
        "aligned_end": _align_down(current_time - timedelta(microseconds=1), bucket),
        "bucket": bucket,
        "origin": BUCKET_ORIGIN,
    }


def _streak_context(db: Session, user_id: UUID, monitor_id: UUID | None) -> dict:
    limit_row = db.execute(
        STREAK_LIMIT_SQL, {"user_id": user_id, "monitor_id": monitor_id}
    ).mappings().one()
    streak_limit = max(1, int(limit_row["streak_limit"] or 1))

    rows = db.execute(
        RECENT_RESULTS_SQL,
        {
            "user_id": user_id,
            "monitor_id": monitor_id,
            "streak_limit": streak_limit,
        },
    ).mappings().all()

    grouped: dict[UUID, list] = {}
    for row in rows:
        grouped.setdefault(row["monitor_id"], []).append(row)

    contexts: dict[UUID, dict] = {}
    for monitor_key, results in grouped.items():
        consecutive_failures = 0
        consecutive_successes = 0
        last_successful = None
        last_failed = None
        latest_response = None

        for result in results:
            if result["is_success"]:
                consecutive_successes += 1
                if last_successful is None:
                    last_successful = result["checked_at"]
                    latest_response = _to_float(result["response_time_ms"])
                if consecutive_failures:
                    break
            else:
                consecutive_failures += 1
                if last_failed is None:
                    last_failed = result["checked_at"]
                if consecutive_successes:
                    break

        if not results[0]["is_success"]:
            consecutive_successes = 0
        else:
            consecutive_failures = 0

        contexts[monitor_key] = {
            "consecutive_failures": consecutive_failures,
            "consecutive_successes": consecutive_successes,
            "last_successful_check_at": last_successful,
            "last_failed_check_at": last_failed,
            "latest_response_time_ms": latest_response,
        }

    return contexts


def _uptime_by_monitor(db: Session, params: dict) -> dict[UUID, tuple[int, int]]:
    result: dict[UUID, tuple[int, int]] = {}
    rows = db.execute(MONITOR_UPTIME_SQL, params).mappings().all()

    grouped: dict[UUID, list[int]] = {}
    for row in rows:
        grouped.setdefault(row["monitor_id"], []).append(int(row["failed_checks"] or 0))

    for monitor_key, failed_counts in grouped.items():
        observed = len(failed_counts)
        available = sum(1 for failed in failed_counts if failed == 0)
        result[monitor_key] = (available, observed)

    return result


def _make_monitor_health(
    row,
    *,
    uptime_map: dict[UUID, tuple[int, int]],
    streak_map: dict,
) -> MonitorHealth:
    monitor_id = row["monitor_id"]
    total_checks = int(row["total_checks"] or 0)
    successful_checks = int(row["successful_checks"] or 0)
    failed_checks = int(row["failed_checks"] or 0)
    open_incidents = int(row["open_incidents"] or 0)
    context = streak_map.get(monitor_id, {})
    available, observed = uptime_map.get(monitor_id, (0, 0))

    health = _current_health(
        status=row["status"],
        total_checks=total_checks,
        open_incidents=open_incidents,
        consecutive_failures=int(context.get("consecutive_failures", 0)),
        consecutive_successes=int(context.get("consecutive_successes", 0)),
        last_failed_check_at=context.get("last_failed_check_at"),
        failure_threshold=int(row["failure_threshold"] or 1),
        recovery_threshold=int(row["recovery_threshold"] or 1),
    )

    return MonitorHealth(
        monitor_id=monitor_id,
        name=row["name"],
        enabled=bool(row["enabled"]),
        health=health,
        open_incidents=open_incidents,
        total_checks=total_checks,
        successful_checks=successful_checks,
        failed_checks=failed_checks,
        success_rate_percentage=_calculate_percentage(successful_checks, total_checks),
        uptime_percentage=_calculate_percentage(available, observed),
        average_response_time_ms=_to_float(row["average_response_time_ms"]),
        p50_response_time_ms=_to_float(row["p50_response_time_ms"]),
        p95_response_time_ms=_to_float(row["p95_response_time_ms"]),
        last_check_at=row["last_check_at"],
        insufficient_history=total_checks == 0 or observed < 2,
    )


def _make_activity(recent_rows, incident_rows) -> RecentActivity:
    events: list[ActivityEvent] = []

    for row in recent_rows:
        if row["is_success"]:
            kind = "check"
            title = f"{row['monitor_name']} responded successfully"
            detail = (
                f"{row['response_time_ms']} ms · HTTP {row['status_code']}"
                if row["status_code"] is not None
                else f"{row['response_time_ms']} ms"
            )
            status = "success"
        else:
            kind = "failure"
            title = f"{row['monitor_name']} check failed"
            detail = row["error_message"] or (
                f"HTTP {row['status_code']}" if row["status_code"] is not None else None
            )
            status = "failed"
        events.append(
            ActivityEvent(
                event_id=f"check:{row['check_id']}",
                occurred_at=row["checked_at"],
                kind=kind,
                title=title,
                detail=detail,
                status=status,
            )
        )

    for row in incident_rows:
        if row["status"] == "RESOLVED" and row["resolved_at"] is not None:
            events.append(
                ActivityEvent(
                    event_id=f"incident-resolved:{row['id']}",
                    occurred_at=row["resolved_at"],
                    kind="recovery",
                    title=f"{row['monitor_name']} recovered",
                    detail=None,
                    status="resolved",
                )
            )
        else:
            events.append(
                ActivityEvent(
                    event_id=f"incident-opened:{row['id']}",
                    occurred_at=row["opened_at"],
                    kind="incident",
                    title=f"Incident opened for {row['monitor_name']}",
                    detail=row["failure_reason"],
                    status="open",
                )
            )

    events.sort(key=lambda event: (event.occurred_at, event.event_id), reverse=True)
    check_events = [event for event in events if event.kind in {"check", "failure"}]
    failures = [event for event in events if event.kind in {"failure", "incident"}]
    recoveries = [event for event in events if event.kind == "recovery"]

    return RecentActivity(
        latest_check=check_events[0] if check_events else None,
        latest_failure=failures[0] if failures else None,
        latest_recovery=recoveries[0] if recoveries else None,
        events=events[:10],
    )


def _percentile(values: list[int], quantile: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])

    position = (len(ordered) - 1) * quantile
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(ordered[lower])
    fraction = position - lower
    return float(
        ordered[lower] + (ordered[upper] - ordered[lower]) * fraction
    )


def _read_rollup_cursor(db: Session) -> datetime | None:
    try:
        raw = db.scalar(
            select(RetentionState.last_cursor_value).where(
                RetentionState.name == "raw_results_rollup"
            )
        )
    except Exception:
        db.rollback()
        return None
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _combined_row_stats(rows: list) -> dict:
    total_checks = 0
    successful_checks = 0
    failed_checks = 0
    exact_response_total = 0.0
    exact_response_count = 0
    weighted_response_total = 0.0
    weighted_response_count = 0
    average_complete = True
    min_response_time_ms = None
    max_response_time_ms = None
    last_checked_at = None
    samples: list[int] = []
    samples_complete = True

    for row in rows:
        row_total = int(row["total_checks"] or 0)
        row_success = int(row["successful_checks"] or 0)
        total_checks += row_total
        successful_checks += row_success
        failed_checks += int(row["failed_checks"] or 0)

        row_samples = row["response_time_samples"]
        samples_usable = False

        if row_success > 0:
            row_min = row["min_response_time_ms"]
            row_max = row["max_response_time_ms"]
            if row_min is not None:
                min_response_time_ms = (
                    int(row_min)
                    if min_response_time_ms is None
                    else min(min_response_time_ms, int(row_min))
                )
            if row_max is not None:
                max_response_time_ms = (
                    int(row_max)
                    if max_response_time_ms is None
                    else max(max_response_time_ms, int(row_max))
                )

            if row_samples is not None:
                try:
                    row_sample_values = [int(value) for value in row_samples]
                except (TypeError, ValueError):
                    samples_complete = False
                else:
                    if len(row_sample_values) == row_success:
                        samples.extend(row_sample_values)
                        exact_response_total += sum(row_sample_values)
                        exact_response_count += row_success
                        samples_usable = True
                    else:
                        samples_complete = False
            else:
                samples_complete = False

            if not samples_usable:
                row_average = row["average_response_time_ms"]
                if row_average is None:
                    average_complete = False
                else:
                    weighted_response_total += float(row_average) * row_success
                    weighted_response_count += row_success

        row_checked_at = row["last_checked_at"]
        if row_checked_at is not None and (
            last_checked_at is None or row_checked_at > last_checked_at
        ):
            last_checked_at = row_checked_at

    response_count = exact_response_count + weighted_response_count
    if response_count == 0 or not average_complete:
        average_response_time_ms = None
    else:
        average_response_time_ms = (
            exact_response_total + weighted_response_total
        ) / response_count

    return {
        "total_checks": total_checks,
        "successful_checks": successful_checks,
        "failed_checks": failed_checks,
        "average_response_time_ms": average_response_time_ms,
        "min_response_time_ms": min_response_time_ms,
        "max_response_time_ms": max_response_time_ms,
        "p50_response_time_ms": _percentile(samples, 0.5),
        "p95_response_time_ms": _percentile(samples, 0.95),
        "last_check_at": last_checked_at,
        "samples_complete": samples_complete,
    }


def _monthly_context(
    db: Session,
    params: dict,
    *,
    range_start: datetime,
    current_time: datetime,
) -> tuple[dict, list[dict], dict[UUID, tuple[int, int]], list[dict], bool]:
    day = timedelta(days=1)
    stats_end = _align_down(current_time, day)
    raw_cutoff = stats_end - timedelta(days=settings.retention_raw_results_days)
    cursor = _read_rollup_cursor(db)

    if cursor is None or cursor < raw_cutoff:
        raw_start = range_start
        daily_end_day = range_start.date()
        data_complete = False
    else:
        raw_start = max(range_start, raw_cutoff)
        daily_end_day = raw_start.date()
        data_complete = range_start.date() >= (
            stats_end.date() - timedelta(days=settings.retention_daily_stats_days)
        )

    daily_rows = []
    if daily_end_day > range_start.date():
        daily_rows = db.execute(
            MONTH_DAILY_ROWS_SQL,
            {
                **params,
                "daily_start_day": range_start.date(),
                "daily_end_day": daily_end_day,
            },
        ).mappings().all()

    for row in daily_rows:
        if int(row["successful_checks"] or 0) > 0 and (
            row["response_time_samples"] is None
        ):
            data_complete = False
        if int(row["total_checks"] or 0) > 0 and row["last_checked_at"] is None:
            data_complete = False

    raw_rows = db.execute(
        MONTH_RAW_ROWS_SQL,
        {**params, "raw_start": raw_start},
    ).mappings().all()

    all_rows = list(daily_rows) + list(raw_rows)
    rows_by_monitor: dict[UUID, list] = {}
    rows_by_day: dict = {}
    for row in all_rows:
        rows_by_monitor.setdefault(row["monitor_id"], []).append(row)
        rows_by_day.setdefault(row["day"], []).append(row)

    monitor_meta_rows = db.execute(MONTH_MONITORS_SQL, params).mappings().all()
    uptime_map: dict[UUID, tuple[int, int]] = {}
    series_rows: list[dict] = []
    series_days: list = []

    day_start = range_start
    while day_start < current_time:
        day_key = day_start.date()
        series_days.append(day_key)
        day_rows = rows_by_day.get(day_key, [])
        stats = _combined_row_stats(day_rows)
        bucket_end = min(day_start + day, current_time)
        series_rows.append(
            {
                "bucket_start": day_start,
                "bucket_end": bucket_end,
                **stats,
            }
        )
        day_start += day

    monitor_rows: list[dict] = []
    for meta in monitor_meta_rows:
        monitor_key = meta["monitor_id"]
        stats = _combined_row_stats(rows_by_monitor.get(monitor_key, []))
        available = 0
        observed = 0
        for day_key in series_days:
            day_rows = [
                row
                for row in rows_by_day.get(day_key, [])
                if row["monitor_id"] == monitor_key
            ]
            day_stats = _combined_row_stats(day_rows)
            if day_stats["total_checks"] > 0:
                observed += 1
                if day_stats["failed_checks"] == 0:
                    available += 1
        uptime_map[monitor_key] = (available, observed)
        monitor_rows.append(
            {
                **dict(meta),
                **stats,
            }
        )

    summary_stats = _combined_row_stats(all_rows)
    summary_row = {
        "total_monitors": len(monitor_meta_rows),
        "enabled_monitors": sum(
            1 for row in monitor_meta_rows if bool(row["enabled"])
        ),
        **summary_stats,
    }

    if not summary_stats["samples_complete"]:
        data_complete = False

    return summary_row, monitor_rows, uptime_map, series_rows, data_complete


def _raw_range_is_complete(range_start: datetime, current_time: datetime) -> bool:
    return (current_time - range_start) <= timedelta(
        days=settings.retention_raw_results_days
    )


def _build_analytics(
    db: Session,
    user_id: UUID,
    range_key: AnalyticsRange,
    *,
    monitor_id: UUID | None = None,
    now: datetime | None = None,
    recent_limit: int = 50,
) -> DashboardAnalyticsResponse | MonitorAnalyticsResponse:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    current_time = current_time.astimezone(timezone.utc)

    duration, bucket_minutes = RANGE_CONFIG[range_key]
    bucket = timedelta(minutes=bucket_minutes)
    if range_key == AnalyticsRange.MONTH:
        range_start = _align_down(current_time - duration, bucket)
    else:
        range_start = current_time - duration
    params = _base_params(
        user_id=user_id,
        monitor_id=monitor_id,
        duration=duration,
        bucket=bucket,
        current_time=current_time,
    )
    params["range_start"] = range_start

    if range_key == AnalyticsRange.MONTH:
        (
            summary_row,
            monitor_rows,
            uptime_map,
            series_rows,
            data_complete,
        ) = _monthly_context(
            db,
            params,
            range_start=range_start,
            current_time=current_time,
        )
    else:
        summary_row = db.execute(SUMMARY_SQL, params).mappings().one()
        monitor_rows = db.execute(MONITOR_HEALTH_SQL, params).mappings().all()
        uptime_map = _uptime_by_monitor(db, params)
        series_rows = db.execute(SERIES_SQL, params).mappings().all()
        data_complete = _raw_range_is_complete(range_start, current_time)
    streak_map = _streak_context(db, user_id, monitor_id)

    monitors = [
        _make_monitor_health(row, uptime_map=uptime_map, streak_map=streak_map)
        for row in monitor_rows
    ]

    series: list[AnalyticsBucket] = []
    observed_buckets = 0
    available_buckets = 0

    for row in series_rows:
        bucket_total = int(row["total_checks"] or 0)
        bucket_success = int(row["successful_checks"] or 0)
        bucket_failed = int(row["failed_checks"] or 0)
        if bucket_total > 0:
            observed_buckets += 1
            if bucket_failed == 0:
                available_buckets += 1

        if bucket_total == 0:
            bucket_uptime = None
        elif bucket_failed == 0:
            bucket_uptime = 100.0
        else:
            bucket_uptime = 0.0

        series.append(
            AnalyticsBucket(
                bucket_start=row["bucket_start"],
                bucket_end=row["bucket_end"],
                total_checks=bucket_total,
                successful_checks=bucket_success,
                failed_checks=bucket_failed,
                success_rate_percentage=_calculate_percentage(
                    bucket_success, bucket_total
                ),
                average_response_time_ms=_to_float(row["average_response_time_ms"]),
                min_response_time_ms=_to_float(row["min_response_time_ms"]),
                max_response_time_ms=_to_float(row["max_response_time_ms"]),
                p95_response_time_ms=_to_float(row["p95_response_time_ms"]),
                uptime_percentage=bucket_uptime,
                insufficient_observations=bucket_total < 2,
            )
        )

    total_checks = int(summary_row["total_checks"] or 0)
    successful_checks = int(summary_row["successful_checks"] or 0)
    failed_checks = int(summary_row["failed_checks"] or 0)
    success_rate = _calculate_percentage(successful_checks, total_checks)
    failure_rate = (
        None if success_rate is None else round(100.0 - success_rate, 2)
    )

    total_buckets = len(series)
    uptime_percentage = _calculate_percentage(available_buckets, observed_buckets)
    coverage_percentage = _calculate_percentage(observed_buckets, total_buckets) or 0.0
    insufficient_history = total_checks == 0 or observed_buckets < 2

    kpis = DashboardKpis(
        total_monitors=int(summary_row["total_monitors"] or 0),
        enabled_monitors=int(summary_row["enabled_monitors"] or 0),
        healthy_monitors=sum(1 for item in monitors if item.health == "healthy"),
        degraded_monitors=sum(1 for item in monitors if item.health == "degraded"),
        unhealthy_monitors=sum(1 for item in monitors if item.health == "unhealthy"),
        monitors_without_data=sum(1 for item in monitors if item.health == "no_data"),
        paused_monitors=sum(1 for item in monitors if item.health == "paused"),
        unknown_health_monitors=sum(1 for item in monitors if item.health == "no_data"),
        total_checks=total_checks,
        successful_checks=successful_checks,
        failed_checks=failed_checks,
        success_rate_percentage=success_rate,
        failure_rate_percentage=failure_rate,
        uptime_percentage=uptime_percentage,
        coverage_percentage=coverage_percentage,
        average_response_time_ms=_to_float(summary_row["average_response_time_ms"]),
        p50_response_time_ms=_to_float(summary_row["p50_response_time_ms"]),
        p95_response_time_ms=_to_float(summary_row["p95_response_time_ms"]),
        last_check_at=summary_row["last_check_at"],
        insufficient_history=insufficient_history,
    )

    recent_rows = db.execute(
        RECENT_CHECKS_SQL, {**params, "limit": recent_limit}
    ).mappings().all()
    recent_checks = [
        RecentCheck(
            check_id=row["check_id"],
            monitor_id=row["monitor_id"],
            monitor_name=row["monitor_name"],
            endpoint=_safe_endpoint(row["url"]),
            checked_at=row["checked_at"],
            response_time_ms=row["response_time_ms"],
            is_success=row["is_success"],
            status_code=row["status_code"],
            error_message=row["error_message"],
        )
        for row in reversed(recent_rows)
    ]
    incident_rows = db.execute(INCIDENT_ACTIVITY_SQL, params).mappings().all()
    activity = _make_activity(recent_rows, incident_rows)

    common = {
        "range": range_key,
        "range_start": range_start,
        "range_end": current_time,
        "bucket_minutes": bucket_minutes,
        "generated_at": current_time,
        "definitions": DEFINITIONS,
        "data_complete": data_complete,
        "series": series,
        "recent_activity": activity,
    }

    if monitor_id is not None:
        context = streak_map.get(monitor_id, {})
        monitor = monitors[0]
        monitor_kpis = MonitorAnalyticsKpis(
            **kpis.model_dump(),
            latest_response_time_ms=context.get("latest_response_time_ms"),
            last_successful_check_at=context.get("last_successful_check_at"),
            last_failed_check_at=context.get("last_failed_check_at"),
            consecutive_failures=int(context.get("consecutive_failures", 0)),
            consecutive_successes=int(context.get("consecutive_successes", 0)),
            recovery_progress_percentage=(
                _calculate_percentage(
                    int(context.get("consecutive_successes", 0)),
                    max(1, int(monitor_rows[0]["recovery_threshold"] or 1)),
                )
            ),
            failure_threshold=int(monitor_rows[0]["failure_threshold"] or 1),
            recovery_threshold=int(monitor_rows[0]["recovery_threshold"] or 1),
            open_incidents=monitor.open_incidents,
        )
        return MonitorAnalyticsResponse(
            **common,
            monitor=monitor,
            kpis=monitor_kpis,
            recent_checks=recent_checks,
        )

    return DashboardAnalyticsResponse(
        **common,
        kpis=kpis,
        monitors=monitors,
    )


def get_dashboard_analytics_service(
    db: Session,
    user_id: UUID,
    range_key: AnalyticsRange,
    *,
    now: datetime | None = None,
) -> DashboardAnalyticsResponse:
    return _build_analytics(db, user_id, range_key, now=now)


def get_monitor_analytics_service(
    db: Session,
    user_id: UUID,
    monitor_id: UUID,
    range_key: AnalyticsRange,
    *,
    now: datetime | None = None,
) -> MonitorAnalyticsResponse | None:
    owned = db.scalar(
        select(Monitor.id).where(Monitor.id == monitor_id, Monitor.user_id == user_id)
    )
    if owned is None:
        return None

    return _build_analytics(
        db,
        user_id,
        range_key,
        monitor_id=monitor_id,
        now=now,
        recent_limit=20,
    )


def get_monitor_health_service(
    db: Session,
    user_id: UUID,
    monitor_id: UUID,
    *,
    now: datetime | None = None,
) -> MonitorHealth | None:
    analytics = _build_analytics(
        db,
        user_id,
        AnalyticsRange.DAY,
        monitor_id=monitor_id,
        now=now,
        recent_limit=1,
    )
    return analytics.monitor


def get_recent_checks_service(
    db: Session,
    user_id: UUID,
    *,
    limit: int = 50,
    monitor_id: UUID | None = None,
) -> RecentChecksResponse:
    rows = db.execute(
        RECENT_CHECKS_SQL,
        {"user_id": user_id, "monitor_id": monitor_id, "limit": limit},
    ).mappings().all()

    current_time = datetime.now(timezone.utc)
    return RecentChecksResponse(
        generated_at=current_time,
        checks=[
            RecentCheck(
                check_id=row["check_id"],
                monitor_id=row["monitor_id"],
                monitor_name=row["monitor_name"],
                endpoint=_safe_endpoint(row["url"]),
                checked_at=row["checked_at"],
                response_time_ms=row["response_time_ms"],
                is_success=row["is_success"],
                status_code=row["status_code"],
                error_message=row["error_message"],
            )
            for row in reversed(rows)
        ],
    )
