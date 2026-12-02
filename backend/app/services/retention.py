from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.phase4 import DailyMonitorStat, RateLimitCounter, RetentionState
from app.models.monitor_result import MonitorResult
from app.models.incident import Incident
from app.models.notification import NotificationEvent


logger = logging.getLogger(__name__)


RETENTION_LOCK_KEY = 2026112901
ROLLUP_STATE_NAME = "raw_results_rollup"
MAINTENANCE_STATE_NAME = "maintenance"
SAFE_EPOCH_CURSOR = "1970-01-01T00:00:00+00:00"
SAFE_BASELINE_PROVENANCE = "safe_epoch_baseline"
ESTABLISHED_PROVENANCE = "established"
INSERT_GUARD_TRIGGER_NAME = "trg_monitor_results_retention_cursor"


class RetentionBaselineError(RuntimeError):
    pass


ROLLUP_SQL = text(
    """
    INSERT INTO daily_monitor_stats (
        id, monitor_id, day, total_checks, successful_checks, failed_checks,
        avg_response_time_ms, min_response_time_ms, max_response_time_ms,
        p95_response_time_ms, last_checked_at, response_time_samples
    )
    SELECT
        gen_random_uuid(),
        mr.monitor_id,
        (
            date_bin(
                INTERVAL '1 day',
                mr.checked_at,
                TIMESTAMPTZ '1970-01-01T00:00:00Z'
            ) AT TIME ZONE 'UTC'
        )::date,
        count(*),
        count(*) FILTER (WHERE mr.is_success),
        count(*) FILTER (WHERE NOT mr.is_success),
        coalesce(avg(mr.response_time_ms) FILTER (WHERE mr.is_success), 0)::integer,
        coalesce(min(mr.response_time_ms) FILTER (WHERE mr.is_success), 0)::integer,
        coalesce(max(mr.response_time_ms) FILTER (WHERE mr.is_success), 0)::integer,
        coalesce(
            percentile_cont(0.95) WITHIN GROUP (
                ORDER BY mr.response_time_ms
            ) FILTER (WHERE mr.is_success),
            0
        )::integer,
        max(mr.checked_at),
        jsonb_agg(mr.response_time_ms ORDER BY mr.response_time_ms)
            FILTER (WHERE mr.is_success)
    FROM monitor_results AS mr
    WHERE mr.checked_at >= :range_start
      AND mr.checked_at < :range_end
    GROUP BY
        mr.monitor_id,
        (
            date_bin(
                INTERVAL '1 day',
                mr.checked_at,
                TIMESTAMPTZ '1970-01-01T00:00:00Z'
            ) AT TIME ZONE 'UTC'
        )::date
    ON CONFLICT (monitor_id, day) DO NOTHING
    """
)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _utc_midnight(value: datetime) -> datetime:
    normalized = _as_utc(value)
    return normalized.replace(hour=0, minute=0, second=0, microsecond=0)


def _format_cursor(value: datetime) -> str:
    return _as_utc(value).isoformat()


def _parse_cursor(value: str | None) -> datetime:
    if not value:
        raise RetentionBaselineError("Retention rollup cursor is missing")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise RetentionBaselineError("Retention rollup cursor is invalid") from exc
    return _as_utc(parsed)


def _ensure_state(db: Session, name: str) -> RetentionState:
    db.execute(
        text(
            """
            INSERT INTO retention_state (name)
            VALUES (:name)
            ON CONFLICT (name) DO NOTHING
            """
        ),
        {"name": name},
    )
    state = db.scalar(
        select(RetentionState)
        .where(RetentionState.name == name)
        .with_for_update()
    )
    if state is None:
        raise RuntimeError(f"Unable to lock retention state row {name!r}")
    return state


def _require_cursor_state(db: Session, *, for_update: bool) -> RetentionState:
    statement = select(RetentionState).where(RetentionState.name == ROLLUP_STATE_NAME)
    if for_update:
        statement = statement.with_for_update()
    state = db.scalar(statement)
    if state is None:
        raise RetentionBaselineError(
            "Safe retention baseline has not been established: rollup cursor row is missing"
        )
    _parse_cursor(state.last_cursor_value)
    return state


def _assert_insert_guard(db: Session) -> None:
    guarded = db.scalar(
        text(
            """
            SELECT EXISTS (
                SELECT 1
                FROM pg_trigger
                WHERE tgrelid = 'public.monitor_results'::regclass
                  AND tgname = :trigger_name
                  AND NOT tgisinternal
            )
            """
        ),
        {"trigger_name": INSERT_GUARD_TRIGGER_NAME},
    )
    if guarded is not True:
        raise RetentionBaselineError(
            "Safe retention baseline has not been established: monitor_results insert guard is missing"
        )


def _prior_retention_history_exists(db: Session) -> bool:
    maintenance_exists = db.scalar(
        select(RetentionState.name)
        .where(RetentionState.name == MAINTENANCE_STATE_NAME)
        .limit(1)
    )
    if maintenance_exists is not None:
        return True
    aggregate_exists = db.scalar(select(DailyMonitorStat.id).limit(1))
    return aggregate_exists is not None


def _bootstrap_cursor(
    db: Session,
    state: RetentionState,
    *,
    current: datetime,
    stats_end: datetime,
) -> None:
    provenance = state.cursor_provenance
    if provenance == ESTABLISHED_PROVENANCE:
        return

    if provenance != SAFE_BASELINE_PROVENANCE:
        raise RetentionBaselineError(
            "Safe retention baseline has not been established: cursor provenance is unknown"
        )

    if _prior_retention_history_exists(db):
        raise RetentionBaselineError(
            "Safe retention baseline has not been established: prior aggregates or retention history exist"
        )

    _parse_cursor(state.last_cursor_value)
    earliest_result = db.scalar(select(func.min(MonitorResult.checked_at)))
    if earliest_result is None:
        bootstrap_value = stats_end
    else:
        bootstrap_value = _utc_midnight(earliest_result)

    state.last_cursor_value = _format_cursor(bootstrap_value)
    state.cursor_provenance = ESTABLISHED_PROVENANCE
    state.updated_at = current
    db.commit()


def _rollup_batch(db: Session, range_start: datetime, range_end: datetime) -> int:
    if (
        range_end <= range_start
        or _utc_midnight(range_start) != range_start
        or _utc_midnight(range_end) != range_end
        or range_end - range_start > timedelta(days=1)
    ):
        raise RetentionBaselineError(
            "Rollup batches must cover exactly one UTC-day-aligned half-open interval"
        )

    result = db.execute(
        ROLLUP_SQL,
        {"range_start": range_start, "range_end": range_end},
    )
    return result.rowcount or 0


def _acquire_retention_lock(db: Session) -> bool:
    acquired = db.scalar(
        text("SELECT pg_try_advisory_lock(:lock_key)"),
        {"lock_key": RETENTION_LOCK_KEY},
    )
    return bool(acquired)


def _advisory_unlock(db: Session) -> bool:
    unlocked = db.scalar(
        text("SELECT pg_advisory_unlock(:lock_key)"),
        {"lock_key": RETENTION_LOCK_KEY},
    )
    return unlocked is True


def _invalidate_session_connection(db: Session) -> None:
    try:
        db.rollback()
    except Exception:
        logger.exception("Failed to roll back session before discarding connection")

    try:
        connection = db.connection()
    except Exception:
        logger.exception("Failed to obtain connection to discard")
        return

    try:
        connection.invalidate()
    except Exception:
        logger.exception("Failed to invalidate physical connection after lock cleanup failure")


def _release_retention_lock(db: Session) -> None:
    try:
        if not _advisory_unlock(db):
            raise RuntimeError("pg_advisory_unlock did not confirm lock release")
    except Exception:
        logger.exception(
            "Failed to release retention advisory lock; discarding physical connection"
        )
        _invalidate_session_connection(db)


def _delete_in_batches(
    db: Session,
    model,
    cutoff,
    column_name: str,
    *,
    extra_condition=None,
) -> int:
    column = getattr(model, column_name)
    conditions = [column < cutoff]
    if extra_condition is not None:
        conditions.append(extra_condition)

    deleted_total = 0
    while True:
        ids = db.scalars(
            select(model.id)
            .where(*conditions)
            .order_by(model.id)
            .limit(settings.retention_batch_size)
        ).all()
        if not ids:
            break

        try:
            result = db.execute(delete(model).where(model.id.in_(ids)))
            deleted_total += result.rowcount or 0
            db.commit()
        except Exception:
            db.rollback()
            raise

    return deleted_total


def rollup_daily_stats(db: Session, *, now: datetime | None = None) -> int:
    current = _as_utc(now or datetime.now(timezone.utc))
    stats_end = _utc_midnight(current)
    _assert_insert_guard(db)
    rolled_up = 0

    while True:
        state = _require_cursor_state(db, for_update=True)
        cursor = _parse_cursor(state.last_cursor_value)
        if cursor != _utc_midnight(cursor):
            raise RetentionBaselineError("Retention rollup cursor is not UTC-day aligned")

        needs_bootstrap = state.cursor_provenance != ESTABLISHED_PROVENANCE
        try:
            _bootstrap_cursor(db, state, current=current, stats_end=stats_end)
        except Exception:
            db.rollback()
            raise

        if needs_bootstrap:
            continue

        cursor = _utc_midnight(cursor)
        if cursor >= stats_end:
            return rolled_up

        range_start = cursor
        range_end = min(stats_end, range_start + timedelta(days=1))
        try:
            rolled_up += _rollup_batch(db, range_start, range_end)
            state.last_cursor_value = _format_cursor(range_end)
            state.cursor_provenance = ESTABLISHED_PROVENANCE
            state.updated_at = current
            db.commit()
        except Exception:
            db.rollback()
            raise


def _read_cursor(db: Session) -> datetime:
    state = _require_cursor_state(db, for_update=False)
    return _parse_cursor(state.last_cursor_value)


def _run_retention_locked(db: Session, current: datetime) -> dict[str, int]:
    stats_end = _utc_midnight(current)
    raw_delete_cutoff = stats_end - timedelta(days=settings.retention_raw_results_days)

    removed: dict[str, int] = {
        "daily_stats_rolled_up": rollup_daily_stats(db, now=current)
    }

    cursor = _read_cursor(db)
    if cursor >= raw_delete_cutoff:
        removed["monitor_results"] = _delete_in_batches(
            db,
            MonitorResult,
            raw_delete_cutoff,
            "checked_at",
        )
    else:
        removed["monitor_results"] = 0

    removed["daily_monitor_stats"] = _delete_in_batches(
        db,
        DailyMonitorStat,
        stats_end.date() - timedelta(days=settings.retention_daily_stats_days),
        "day",
    )
    removed["resolved_incidents"] = _delete_in_batches(
        db,
        Incident,
        current - timedelta(days=settings.retention_resolved_incidents_days),
        "resolved_at",
        extra_condition=Incident.status == "RESOLVED",
    )
    removed["notification_events"] = _delete_in_batches(
        db,
        NotificationEvent,
        current - timedelta(days=settings.retention_notifications_days),
        "created_at",
    )

    db.execute(
        delete(RateLimitCounter).where(RateLimitCounter.expires_at < current)
    )
    db.commit()

    state = _ensure_state(db, MAINTENANCE_STATE_NAME)
    state.last_completed_at = current
    state.updated_at = current
    db.commit()

    return removed


def run_retention(db: Session, *, now: datetime | None = None) -> dict[str, int]:
    if not settings.retention_enabled:
        return {}

    current = _as_utc(now or datetime.now(timezone.utc))
    if not _acquire_retention_lock(db):
        return {}

    try:
        _assert_insert_guard(db)
        return _run_retention_locked(db, current)
    finally:
        _release_retention_lock(db)


class RetentionService:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        poll_interval_seconds: float,
    ) -> None:
        self.session_factory = session_factory
        self.poll_interval_seconds = poll_interval_seconds
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            name="retention-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if (
            thread is not None
            and thread is not threading.current_thread()
            and thread.is_alive()
        ):
            thread.join(timeout=30)

    def run_once(self) -> dict[str, int]:
        db = self.session_factory()
        try:
            return run_retention(db)
        finally:
            db.close()

    def _run_loop(self) -> None:
        if self._stop_event.wait(min(60.0, self.poll_interval_seconds)):
            return
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception:
                logger.exception("Retention iteration failed")
            self._stop_event.wait(self.poll_interval_seconds)
