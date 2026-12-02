from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from app.core.config import settings
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.phase4 import DailyMonitorStat, RetentionState
from app.models.user import User
from app.schemas.analytics import AnalyticsRange
from app.services.analytics_service import (
    get_dashboard_analytics_service,
    get_monitor_analytics_service,
)


NOW = datetime(2026, 1, 20, 12, 0, tzinfo=timezone.utc)
STATS_END = NOW.replace(hour=0, minute=0, second=0, microsecond=0)
RAW_CUTOFF = STATS_END - timedelta(days=settings.retention_raw_results_days)
RANGE_START = STATS_END - timedelta(days=30)
ROLLUP_END_DAY = RAW_CUTOFF.date()

SAMPLES = [100, 105, 110, 115, 120, 125, 130, 135, 140]
_UNSET = object()


def _create_user(db_session, email: str) -> User:
    user = User(id=uuid4(), email=email, password_hash="test_hash")
    db_session.add(user)
    db_session.flush()
    return user


def _create_monitor(db_session, user: User, *, name: str = "Rollup Monitor") -> Monitor:
    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name=name,
        url="https://example.com/health",
        interval=60,
        status="active",
        failure_threshold=3,
        recovery_threshold=2,
    )
    db_session.add(monitor)
    db_session.flush()
    return monitor


def _create_rollup(
    db_session,
    monitor: Monitor,
    day,
    *,
    total_checks: int = 10,
    successful_checks: int = 9,
    failed_checks: int = 1,
    avg_response_time_ms: int = 120,
    samples: list[int] | None | object = _UNSET,
    last_checked_at: datetime | None | object = _UNSET,
) -> DailyMonitorStat:
    effective_samples = list(SAMPLES) if samples is _UNSET else (
        list(samples) if isinstance(samples, list) else None
    )
    effective_last_checked_at = (
        datetime(day.year, day.month, day.day, 23, 0, tzinfo=timezone.utc)
        if last_checked_at is _UNSET
        else last_checked_at
    )
    row = DailyMonitorStat(
        id=uuid4(),
        monitor_id=monitor.id,
        day=day,
        total_checks=total_checks,
        successful_checks=successful_checks,
        failed_checks=failed_checks,
        avg_response_time_ms=avg_response_time_ms,
        min_response_time_ms=min(effective_samples) if effective_samples else 0,
        max_response_time_ms=max(effective_samples) if effective_samples else 0,
        p95_response_time_ms=max(effective_samples) if effective_samples else 0,
        last_checked_at=effective_last_checked_at,
        response_time_samples=effective_samples,
    )
    db_session.add(row)
    db_session.flush()
    return row


def _create_result(
    db_session,
    monitor: Monitor,
    *,
    checked_at: datetime,
    is_success: bool,
    response_time_ms: int,
) -> MonitorResult:
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor.id,
        status_code=200 if is_success else 500,
        response_time_ms=response_time_ms,
        is_success=is_success,
        error_message=None if is_success else "Request failed",
        checked_at=checked_at,
    )
    db_session.add(result)
    db_session.flush()
    return result


def _set_cursor(db_session, value: datetime, *, established: bool = True) -> None:
    state = db_session.scalar(
        select(RetentionState).where(RetentionState.name == "raw_results_rollup")
    )
    if state is None:
        state = RetentionState(name="raw_results_rollup")
        db_session.add(state)
    state.last_cursor_value = value.isoformat()
    state.cursor_provenance = "established" if established else "safe_epoch_baseline"
    state.updated_at = NOW
    db_session.flush()


def _seed_history(db_session):
    user = _create_user(db_session, "rollup-owner@example.com")
    other_user = _create_user(db_session, "rollup-other@example.com")
    monitor = _create_monitor(db_session, user)
    other_monitor = _create_monitor(db_session, other_user, name="Other Monitor")

    day = RANGE_START.date()
    while day < ROLLUP_END_DAY:
        _create_rollup(db_session, monitor, day)
        day += timedelta(days=1)

    # This raw row is later removed by retention; its contribution remains in
    # the rollup for that day.
    stale_raw = _create_result(
        db_session,
        monitor,
        checked_at=RAW_CUTOFF - timedelta(hours=12),
        is_success=True,
        response_time_ms=999,
    )
    db_session.execute(delete(MonitorResult).where(MonitorResult.id == stale_raw.id))

    # Exact boundary: midnight belongs to the raw portion, not the rollups.
    _create_result(
        db_session,
        monitor,
        checked_at=RAW_CUTOFF,
        is_success=True,
        response_time_ms=200,
    )
    _create_result(
        db_session,
        monitor,
        checked_at=NOW - timedelta(hours=13),
        is_success=False,
        response_time_ms=500,
    )
    _create_result(
        db_session,
        monitor,
        checked_at=NOW - timedelta(hours=1),
        is_success=True,
        response_time_ms=300,
    )

    _create_rollup(
        db_session,
        other_monitor,
        RAW_CUTOFF.date() - timedelta(days=1),
        total_checks=5,
        successful_checks=5,
        failed_checks=0,
    )
    _create_result(
        db_session,
        other_monitor,
        checked_at=NOW - timedelta(minutes=30),
        is_success=True,
        response_time_ms=50,
    )
    _set_cursor(db_session, RAW_CUTOFF)
    db_session.flush()
    return user, other_user, monitor, other_monitor


def test_30d_analytics_uses_rollups_after_raw_retention(db_session):
    user, _, monitor, _ = _seed_history(db_session)

    dashboard = get_dashboard_analytics_service(
        db_session, user.id, AnalyticsRange.MONTH, now=NOW
    )
    monitor_analytics = get_monitor_analytics_service(
        db_session, user.id, monitor.id, AnalyticsRange.MONTH, now=NOW
    )

    assert monitor_analytics is not None
    assert dashboard.data_complete is True
    assert monitor_analytics.data_complete is True

    expected_total = 23 * 10 + 3
    expected_success = 23 * 9 + 2
    expected_failed = 23 * 1 + 1

    assert dashboard.kpis.total_checks == expected_total
    assert dashboard.kpis.successful_checks == expected_success
    assert dashboard.kpis.failed_checks == expected_failed
    assert monitor_analytics.kpis.total_checks == expected_total
    assert monitor_analytics.kpis.successful_checks == expected_success
    assert monitor_analytics.kpis.failed_checks == expected_failed

    # Weighted from every daily rollup plus recent raw samples; a dropped
    # rollup average would instead report (200 + 300) / 2.
    expected_average = (23 * 9 * 120 + 200 + 300) / expected_success
    assert dashboard.kpis.average_response_time_ms == pytest.approx(expected_average)
    assert monitor_analytics.kpis.average_response_time_ms == pytest.approx(
        expected_average
    )
    # With 209 successful samples, the 95th percentile still falls inside the
    # retained daily-rollup population.
    assert dashboard.kpis.p95_response_time_ms == pytest.approx(140.0)
    assert monitor_analytics.kpis.p95_response_time_ms == pytest.approx(140.0)

    by_day = {
        bucket.bucket_start.date(): bucket
        for bucket in monitor_analytics.series
    }
    assert by_day[RAW_CUTOFF.date() - timedelta(days=1)].total_checks == 10
    assert by_day[RAW_CUTOFF.date()].total_checks == 1
    assert by_day[RAW_CUTOFF.date()].failed_checks == 0
    assert by_day[(NOW - timedelta(hours=13)).date()].failed_checks == 1

    dashboard_monitor = next(
        item for item in dashboard.monitors if item.monitor_id == monitor.id
    )
    assert dashboard_monitor.total_checks == monitor_analytics.kpis.total_checks
    assert (
        dashboard_monitor.uptime_percentage
        == monitor_analytics.kpis.uptime_percentage
    )


def test_30d_analytics_rollups_are_owner_isolated(db_session):
    user, other_user, monitor, other_monitor = _seed_history(db_session)

    dashboard = get_dashboard_analytics_service(
        db_session, user.id, AnalyticsRange.MONTH, now=NOW
    )
    other = get_monitor_analytics_service(
        db_session, other_user.id, other_monitor.id, AnalyticsRange.MONTH, now=NOW
    )
    foreign = get_monitor_analytics_service(
        db_session, other_user.id, monitor.id, AnalyticsRange.MONTH, now=NOW
    )

    assert dashboard.kpis.total_checks == 23 * 10 + 3
    assert other is not None
    assert other.kpis.total_checks == 6
    assert foreign is None


def test_30d_analytics_reports_incomplete_rollups_explicitly(db_session):
    user = _create_user(db_session, "incomplete-rollup@example.com")
    monitor = _create_monitor(db_session, user)
    _create_rollup(
        db_session,
        monitor,
        RAW_CUTOFF.date() - timedelta(days=1),
        samples=None,
        last_checked_at=None,
    )
    _set_cursor(db_session, RAW_CUTOFF)

    dashboard = get_dashboard_analytics_service(
        db_session, user.id, AnalyticsRange.MONTH, now=NOW
    )

    assert dashboard.data_complete is False
    # Stored aggregates remain available, but sample-derived percentiles are
    # withheld rather than estimated from missing data.
    assert dashboard.kpis.total_checks == 10
    assert dashboard.kpis.average_response_time_ms == 120.0
    assert dashboard.kpis.p50_response_time_ms is None
    assert dashboard.kpis.p95_response_time_ms is None


def test_30d_average_uses_exact_fractional_rollup_samples(db_session):
    user = _create_user(db_session, "fractional-rollup@example.com")
    monitor = _create_monitor(db_session, user)
    _create_rollup(
        db_session,
        monitor,
        RAW_CUTOFF.date() - timedelta(days=1),
        total_checks=2,
        successful_checks=2,
        failed_checks=0,
        avg_response_time_ms=101,
        samples=[100, 101],
    )
    _set_cursor(db_session, RAW_CUTOFF)

    dashboard = get_dashboard_analytics_service(
        db_session, user.id, AnalyticsRange.MONTH, now=NOW
    )
    monitor_analytics = get_monitor_analytics_service(
        db_session, user.id, monitor.id, AnalyticsRange.MONTH, now=NOW
    )

    assert monitor_analytics is not None
    assert dashboard.data_complete is True
    assert monitor_analytics.data_complete is True
    assert dashboard.kpis.average_response_time_ms == 100.5
    assert monitor_analytics.kpis.average_response_time_ms == 100.5

    dashboard_monitor = next(
        item for item in dashboard.monitors if item.monitor_id == monitor.id
    )
    assert dashboard_monitor.average_response_time_ms == 100.5


def test_30d_average_falls_back_to_rollup_average_and_reports_incomplete(
    db_session,
):
    user = _create_user(db_session, "mixed-samples@example.com")
    monitor = _create_monitor(db_session, user)
    _create_rollup(
        db_session,
        monitor,
        RAW_CUTOFF.date() - timedelta(days=2),
        total_checks=2,
        successful_checks=2,
        failed_checks=0,
        avg_response_time_ms=150,
        samples=[100, 200],
    )
    _create_rollup(
        db_session,
        monitor,
        RAW_CUTOFF.date() - timedelta(days=1),
        total_checks=1,
        successful_checks=1,
        failed_checks=0,
        avg_response_time_ms=300,
        samples=None,
    )
    _set_cursor(db_session, RAW_CUTOFF)

    dashboard = get_dashboard_analytics_service(
        db_session, user.id, AnalyticsRange.MONTH, now=NOW
    )
    monitor_analytics = get_monitor_analytics_service(
        db_session, user.id, monitor.id, AnalyticsRange.MONTH, now=NOW
    )

    assert monitor_analytics is not None
    assert dashboard.data_complete is False
    assert monitor_analytics.data_complete is False
    assert dashboard.kpis.average_response_time_ms == 200.0
    assert monitor_analytics.kpis.average_response_time_ms == 200.0


@pytest.mark.parametrize("range_key", [AnalyticsRange.DAY, AnalyticsRange.WEEK])
def test_raw_ranges_keep_fractional_average_precision(db_session, range_key):
    user = _create_user(db_session, f"raw-fractional-{range_key.value}@example.com")
    monitor = _create_monitor(db_session, user)
    _create_result(
        db_session,
        monitor,
        checked_at=NOW - timedelta(hours=2),
        is_success=True,
        response_time_ms=100,
    )
    _create_result(
        db_session,
        monitor,
        checked_at=NOW - timedelta(hours=1),
        is_success=True,
        response_time_ms=101,
    )

    dashboard = get_dashboard_analytics_service(
        db_session, user.id, range_key, now=NOW
    )
    monitor_analytics = get_monitor_analytics_service(
        db_session, user.id, monitor.id, range_key, now=NOW
    )

    assert monitor_analytics is not None
    assert dashboard.kpis.average_response_time_ms == 100.5
    assert monitor_analytics.kpis.average_response_time_ms == 100.5


def test_30d_analytics_stays_raw_only_until_rollup_cursor_reaches_cutoff(db_session):
    user = _create_user(db_session, "raw-only@example.com")
    monitor = _create_monitor(db_session, user)
    _create_rollup(db_session, monitor, RANGE_START.date())
    _create_result(
        db_session,
        monitor,
        checked_at=RAW_CUTOFF - timedelta(days=3),
        is_success=True,
        response_time_ms=75,
    )
    _create_result(
        db_session,
        monitor,
        checked_at=NOW - timedelta(minutes=5),
        is_success=True,
        response_time_ms=125,
    )
    _set_cursor(db_session, RAW_CUTOFF - timedelta(days=1))

    dashboard = get_dashboard_analytics_service(
        db_session, user.id, AnalyticsRange.MONTH, now=NOW
    )

    assert dashboard.data_complete is False
    assert dashboard.kpis.total_checks == 2
    assert dashboard.kpis.average_response_time_ms == 100.0
