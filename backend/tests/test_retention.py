from datetime import date, datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.core.config import settings
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.phase4 import DailyMonitorStat, RetentionState
from app.models.user import User
from app.services import retention


NOW = datetime(2026, 2, 10, 12, 0, tzinfo=timezone.utc)
STATS_END = datetime(2026, 2, 10, tzinfo=timezone.utc)
RAW_CUTOFF = STATS_END - timedelta(days=7)

MIGRATION_PATH = (
    Path(__file__).resolve().parents[1]
    / "migrations"
    / "versions"
    / "9c4e7a1b2d60_harden_retention_cursor_bootstrap_and_insert_guard.py"
)
MIGRATION_SPEC = spec_from_file_location(
    "retention_hardening_migration", MIGRATION_PATH
)
MIGRATION = module_from_spec(MIGRATION_SPEC)
MIGRATION_SPEC.loader.exec_module(MIGRATION)


@pytest.fixture
def retention_enabled(monkeypatch, db_session):
    monkeypatch.setattr(settings, "retention_enabled", True)
    monkeypatch.setattr(settings, "retention_raw_results_days", 7)
    monkeypatch.setattr(settings, "retention_daily_stats_days", 30)
    monkeypatch.setattr(settings, "retention_resolved_incidents_days", 30)
    monkeypatch.setattr(settings, "retention_notifications_days", 14)
    monkeypatch.setattr(settings, "retention_batch_size", 1000)

    db_session.execute(
        text(
            """
            INSERT INTO retention_state (
                name, last_cursor_value, cursor_provenance
            )
            VALUES (
                :name, :cursor, :provenance
            )
            ON CONFLICT (name) DO NOTHING
            """
        ),
        {
            "name": retention.ROLLUP_STATE_NAME,
            "cursor": retention.SAFE_EPOCH_CURSOR,
            "provenance": retention.SAFE_BASELINE_PROVENANCE,
        },
    )
    db_session.execute(text(MIGRATION.CREATE_GUARD_FUNCTION))
    db_session.execute(text(MIGRATION.CREATE_GUARD_TRIGGER))
    db_session.commit()

    yield

    db_session.execute(
        text(
            f"DROP TRIGGER IF EXISTS {MIGRATION.TRIGGER_NAME} "
            "ON public.monitor_results"
        )
    )
    db_session.execute(
        text(f"DROP FUNCTION IF EXISTS public.{MIGRATION.FUNCTION_NAME}()")
    )
    db_session.commit()


def create_monitor(db_session):
    user = User(
        id=uuid4(),
        email=f"retention-{uuid4()}@example.com",
        password_hash="test_hash",
    )
    db_session.add(user)
    db_session.flush()

    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name="Retention Monitor",
        url="https://example.com",
        interval=60,
        status="active",
    )
    db_session.add(monitor)
    db_session.flush()
    return monitor


def create_result(db_session, monitor_id, checked_at, *, response_time_ms=100):
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor_id,
        status_code=200,
        response_time_ms=response_time_ms,
        is_success=True,
        error_message=None,
        checked_at=checked_at,
    )
    db_session.add(result)
    db_session.flush()
    return result


def set_cursor(db_session, value):
    state = db_session.get(RetentionState, retention.ROLLUP_STATE_NAME)
    if state is None:
        state = RetentionState(name=retention.ROLLUP_STATE_NAME)
        db_session.add(state)
    state.last_cursor_value = retention._format_cursor(value)
    state.cursor_provenance = retention.ESTABLISHED_PROVENANCE
    state.updated_at = NOW
    db_session.commit()


def get_cursor(db_session):
    state = db_session.get(RetentionState, retention.ROLLUP_STATE_NAME)
    if state is None:
        return None
    return retention._parse_cursor(state.last_cursor_value)


def daily_stats(db_session):
    return {
        stat.day: stat
        for stat in db_session.scalars(select(DailyMonitorStat)).all()
    }


def result_ids(db_session):
    return set(db_session.scalars(select(MonitorResult.id)).all())


def test_rollup_and_cursor_advancement_commit_together(retention_enabled, db_session):
    monitor = create_monitor(db_session)
    create_result(db_session, monitor.id, datetime(2026, 2, 9, 1, tzinfo=timezone.utc))
    create_result(db_session, monitor.id, datetime(2026, 2, 9, 23, tzinfo=timezone.utc))
    set_cursor(db_session, datetime(2026, 2, 9, tzinfo=timezone.utc))

    rolled_up = retention.rollup_daily_stats(db_session, now=NOW)

    assert rolled_up == 1
    assert get_cursor(db_session) == STATS_END
    stats = daily_stats(db_session)
    assert set(stats) == {date(2026, 2, 9)}
    assert stats[date(2026, 2, 9)].total_checks == 2


def test_rollup_failure_leaves_cursor_unchanged(
    retention_enabled, db_session, monkeypatch
):
    monitor = create_monitor(db_session)
    create_result(db_session, monitor.id, datetime(2026, 2, 9, 1, tzinfo=timezone.utc))
    set_cursor(db_session, datetime(2026, 2, 9, tzinfo=timezone.utc))

    def fail_rollup(db, range_start, range_end):
        raise RuntimeError("aggregation failed")

    monkeypatch.setattr(retention, "_rollup_batch", fail_rollup)

    with pytest.raises(RuntimeError, match="aggregation failed"):
        retention.rollup_daily_stats(db_session, now=NOW)

    assert get_cursor(db_session) == datetime(2026, 2, 9, tzinfo=timezone.utc)
    assert daily_stats(db_session) == {}


def test_crash_retry_after_rollup_commit_does_not_double_count(
    retention_enabled, db_session, monkeypatch
):
    monitor = create_monitor(db_session)
    create_result(db_session, monitor.id, datetime(2026, 2, 9, 1, tzinfo=timezone.utc))
    set_cursor(db_session, datetime(2026, 2, 9, tzinfo=timezone.utc))

    calls = []
    original = retention._rollup_batch

    def tracked_rollup(db, range_start, range_end):
        calls.append((range_start, range_end))
        return original(db, range_start, range_end)

    monkeypatch.setattr(retention, "_rollup_batch", tracked_rollup)

    retention.rollup_daily_stats(db_session, now=NOW)
    retention.rollup_daily_stats(db_session, now=NOW)

    assert len(calls) == 1
    stats = daily_stats(db_session)
    assert stats[date(2026, 2, 9)].total_checks == 1


def test_raw_deletion_only_removes_data_covered_by_committed_cursor(
    retention_enabled, db_session, monkeypatch
):
    monitor = create_monitor(db_session)
    before_cutoff = create_result(
        db_session, monitor.id, RAW_CUTOFF - timedelta(microseconds=1)
    )
    after_cutoff = create_result(db_session, monitor.id, RAW_CUTOFF)
    set_cursor(db_session, RAW_CUTOFF - timedelta(days=1))

    monkeypatch.setattr(
        retention,
        "rollup_daily_stats",
        lambda db, *, now=None: 0,
    )

    retention.run_retention(db_session, now=NOW)
    assert result_ids(db_session) == {before_cutoff.id, after_cutoff.id}

    set_cursor(db_session, RAW_CUTOFF)
    retention.run_retention(db_session, now=NOW)

    assert result_ids(db_session) == {after_cutoff.id}


def test_deletion_failure_does_not_invalidate_rollup_progress(
    retention_enabled, db_session, monkeypatch
):
    monitor = create_monitor(db_session)
    result_id = create_result(
        db_session, monitor.id, RAW_CUTOFF - timedelta(days=1)
    ).id
    set_cursor(db_session, RAW_CUTOFF - timedelta(days=2))

    original_delete = retention._delete_in_batches

    def fail_raw_delete(db, model, cutoff, column_name, *, extra_condition=None):
        if model is MonitorResult:
            raise RuntimeError("delete failed")
        return original_delete(
            db,
            model,
            cutoff,
            column_name,
            extra_condition=extra_condition,
        )

    monkeypatch.setattr(retention, "_delete_in_batches", fail_raw_delete)

    with pytest.raises(RuntimeError, match="delete failed"):
        retention.run_retention(db_session, now=NOW)

    assert get_cursor(db_session) == STATS_END
    assert daily_stats(db_session)

    monkeypatch.setattr(retention, "_delete_in_batches", original_delete)
    retention.run_retention(db_session, now=NOW)

    assert result_ids(db_session) == set()
    assert result_id not in result_ids(db_session)


def test_partial_batch_processing_does_not_skip_remaining_records(
    retention_enabled, db_session, monkeypatch
):
    monitor = create_monitor(db_session)
    create_result(db_session, monitor.id, datetime(2026, 2, 8, 12, tzinfo=timezone.utc))
    create_result(db_session, monitor.id, datetime(2026, 2, 9, 12, tzinfo=timezone.utc))
    set_cursor(db_session, datetime(2026, 2, 8, tzinfo=timezone.utc))

    original = retention._rollup_batch

    def fail_second_batch(db, range_start, range_end):
        if range_start == datetime(2026, 2, 9, tzinfo=timezone.utc):
            raise RuntimeError("second batch failed")
        return original(db, range_start, range_end)

    monkeypatch.setattr(retention, "_rollup_batch", fail_second_batch)

    with pytest.raises(RuntimeError, match="second batch failed"):
        retention.rollup_daily_stats(db_session, now=NOW)

    assert get_cursor(db_session) == datetime(2026, 2, 9, tzinfo=timezone.utc)
    stats = daily_stats(db_session)
    assert set(stats) == {date(2026, 2, 8)}
    assert stats[date(2026, 2, 8)].total_checks == 1

    monkeypatch.setattr(retention, "_rollup_batch", original)
    retention.rollup_daily_stats(db_session, now=NOW)

    stats = daily_stats(db_session)
    assert set(stats) == {date(2026, 2, 8), date(2026, 2, 9)}
    assert stats[date(2026, 2, 9)].total_checks == 1


def test_concurrent_retention_workers_cannot_corrupt_progress(
    retention_enabled, db_session, monkeypatch
):
    monitor = create_monitor(db_session)
    result = create_result(
        db_session, monitor.id, RAW_CUTOFF - timedelta(days=1)
    )
    set_cursor(db_session, datetime(2026, 2, 9, tzinfo=timezone.utc))
    monkeypatch.setattr(retention, "_acquire_retention_lock", lambda db: False)

    assert retention.run_retention(db_session, now=NOW) == {}

    assert get_cursor(db_session) == datetime(2026, 2, 9, tzinfo=timezone.utc)
    assert result_ids(db_session) == {result.id}
    assert daily_stats(db_session) == {}


def test_utc_normalization(retention_enabled, db_session):
    monitor = create_monitor(db_session)
    create_result(
        db_session, monitor.id, datetime(2026, 2, 9, 23, 30, tzinfo=timezone.utc)
    )
    set_cursor(db_session, datetime(2026, 2, 9, tzinfo=timezone.utc))

    non_utc_now = datetime(2026, 2, 10, 2, 0, tzinfo=timezone(timedelta(hours=2)))
    retention.rollup_daily_stats(db_session, now=non_utc_now)

    assert get_cursor(db_session) == STATS_END
    assert set(daily_stats(db_session)) == {date(2026, 2, 9)}
    assert retention._as_utc(datetime(2026, 2, 10, 12)) == NOW


def test_utc_midnight_boundaries_ignore_session_timezone(retention_enabled, db_session):
    db_session.execute(text("SET TIME ZONE 'America/New_York'"))
    monitor = create_monitor(db_session)
    before_midnight_id = create_result(
        db_session, monitor.id, RAW_CUTOFF - timedelta(microseconds=1)
    ).id
    at_midnight_id = create_result(db_session, monitor.id, RAW_CUTOFF).id
    after_midnight_id = create_result(
        db_session, monitor.id, RAW_CUTOFF + timedelta(microseconds=1)
    ).id
    set_cursor(db_session, RAW_CUTOFF - timedelta(days=1))

    retention.run_retention(db_session, now=NOW)

    remaining = result_ids(db_session)
    assert before_midnight_id not in remaining
    assert at_midnight_id in remaining
    assert after_midnight_id in remaining

    stats = daily_stats(db_session)
    assert stats[date(2026, 2, 2)].total_checks == 1
    assert stats[date(2026, 2, 3)].total_checks == 2


def test_records_exactly_at_cutoff_are_retained(retention_enabled, db_session):
    monitor = create_monitor(db_session)
    at_cutoff = create_result(db_session, monitor.id, RAW_CUTOFF)
    set_cursor(db_session, RAW_CUTOFF - timedelta(days=1))

    retention.run_retention(db_session, now=NOW)

    assert result_ids(db_session) == {at_cutoff.id}


def test_records_immediately_before_and_after_cutoff_are_handled(
    retention_enabled, db_session
):
    monitor = create_monitor(db_session)
    just_before_id = create_result(
        db_session, monitor.id, RAW_CUTOFF - timedelta(microseconds=1)
    ).id
    just_after_id = create_result(
        db_session, monitor.id, RAW_CUTOFF + timedelta(microseconds=1)
    ).id
    set_cursor(db_session, RAW_CUTOFF - timedelta(days=1))

    retention.run_retention(db_session, now=NOW)

    assert result_ids(db_session) == {just_after_id}
    assert just_before_id not in result_ids(db_session)


def test_database_failure_and_recovery(retention_enabled, db_session, monkeypatch):
    monitor = create_monitor(db_session)
    result_id = create_result(
        db_session, monitor.id, RAW_CUTOFF - timedelta(days=1)
    ).id
    set_cursor(db_session, RAW_CUTOFF - timedelta(days=2))

    original = retention._ensure_state

    def fail_once(db, name):
        raise RuntimeError("database unavailable")

    monkeypatch.setattr(retention, "_ensure_state", fail_once)

    with pytest.raises(RuntimeError, match="database unavailable"):
        retention.run_retention(db_session, now=NOW)

    assert get_cursor(db_session) == STATS_END
    assert daily_stats(db_session)

    monkeypatch.setattr(retention, "_ensure_state", original)
    retention.run_retention(db_session, now=NOW)

    assert get_cursor(db_session) == STATS_END
    assert daily_stats(db_session)
    assert result_id not in result_ids(db_session)


def test_empty_time_windows(retention_enabled, db_session):
    removed = retention.run_retention(db_session, now=NOW)

    assert removed == {
        "daily_stats_rolled_up": 0,
        "monitor_results": 0,
        "daily_monitor_stats": 0,
        "resolved_incidents": 0,
        "notification_events": 0,
    }
    assert get_cursor(db_session) == STATS_END
    maintenance = db_session.get(RetentionState, retention.MAINTENANCE_STATE_NAME)
    assert maintenance.last_completed_at == NOW


def test_insert_guard_rejects_rows_before_committed_cursor(
    retention_enabled, db_session
):
    monitor = create_monitor(db_session)
    set_cursor(db_session, datetime(2026, 2, 9, tzinfo=timezone.utc))

    with pytest.raises(Exception, match="precedes committed retention cursor"):
        create_result(db_session, monitor.id, datetime(2026, 2, 8, 12, tzinfo=timezone.utc))

    db_session.rollback()
    assert result_ids(db_session) == set()


def test_safe_baseline_rejects_prior_retention_history(retention_enabled, db_session):
    state = retention._ensure_state(db_session, retention.MAINTENANCE_STATE_NAME)
    state.last_completed_at = NOW
    db_session.commit()

    with pytest.raises(retention.RetentionBaselineError, match="prior aggregates"):
        retention.rollup_daily_stats(db_session, now=NOW)


def test_existing_daily_aggregate_is_not_overwritten(retention_enabled, db_session):
    monitor = create_monitor(db_session)
    create_result(db_session, monitor.id, datetime(2026, 2, 9, 1, tzinfo=timezone.utc))
    set_cursor(db_session, datetime(2026, 2, 9, tzinfo=timezone.utc))

    db_session.add(
        DailyMonitorStat(
            id=uuid4(),
            monitor_id=monitor.id,
            day=date(2026, 2, 9),
            total_checks=99,
            successful_checks=99,
            failed_checks=0,
            avg_response_time_ms=1,
            min_response_time_ms=1,
            max_response_time_ms=1,
            p95_response_time_ms=1,
        )
    )
    db_session.commit()

    retention.rollup_daily_stats(db_session, now=NOW)

    stats = daily_stats(db_session)
    assert stats[date(2026, 2, 9)].total_checks == 99


def test_invalid_cursor_fails_closed(retention_enabled, db_session):
    state = db_session.get(RetentionState, retention.ROLLUP_STATE_NAME)
    state.last_cursor_value = "not-a-timestamp"
    state.cursor_provenance = retention.ESTABLISHED_PROVENANCE
    db_session.commit()

    with pytest.raises(retention.RetentionBaselineError, match="cursor is invalid"):
        retention.rollup_daily_stats(db_session, now=NOW)


def test_misaligned_cursor_fails_closed(retention_enabled, db_session):
    set_cursor(db_session, datetime(2026, 2, 9, 12, tzinfo=timezone.utc))

    with pytest.raises(retention.RetentionBaselineError, match="not UTC-day aligned"):
        retention.rollup_daily_stats(db_session, now=NOW)


def test_unlock_failure_discards_session_connection(
    retention_enabled, db_session, monkeypatch
):
    discarded = []
    monkeypatch.setattr(retention, "_advisory_unlock", lambda db: False)
    monkeypatch.setattr(
        retention,
        "_invalidate_session_connection",
        lambda db: discarded.append(True),
    )

    retention.run_retention(db_session, now=NOW)

    assert discarded == [True]


def test_retention_disabled_behavior(db_session, monkeypatch):
    monkeypatch.setattr(settings, "retention_enabled", False)
    monitor = create_monitor(db_session)
    result = create_result(
        db_session, monitor.id, RAW_CUTOFF - timedelta(days=1)
    )

    assert retention.run_retention(db_session, now=NOW) == {}
    assert result_ids(db_session) == {result.id}
    assert db_session.get(RetentionState, retention.ROLLUP_STATE_NAME) is None
