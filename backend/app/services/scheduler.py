"""Background scheduler for due monitor checks.

The scheduler polls a durable ``next_check_at`` schedule and claims due rows in
PostgreSQL before submitting bounded work to a thread pool.  Each check still
uses the existing ``check_monitor`` function with its own SQLAlchemy session.

Missed-slot policy: a check is scheduled from its previous planned slot, never
from its completion timestamp.  When a claim happens after one or more planned
slots have passed, the next slot is advanced to the earliest future slot.  This
prevents overlapping execution and avoids replaying every missed slot in a
burst.
"""

from __future__ import annotations

import inspect
import logging
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID

from sqlalchemy import bindparam, func, or_, select, text, update
from sqlalchemy.orm import Session, aliased

from app.core.config import settings
from app.db.database import SessionLocal
from app.models.monitor import Monitor
from app.services.monitoring import check_monitor


logger = logging.getLogger(__name__)

DEFAULT_POLL_INTERVAL_SECONDS = settings.monitor_scheduler_poll_interval_seconds
DEFAULT_MAX_CONCURRENT_CHECKS = settings.monitor_scheduler_max_concurrent_checks
DEFAULT_MAX_QUEUED_CHECKS = settings.monitor_scheduler_max_queued_checks
DEFAULT_CHECK_DEADLINE_SECONDS = settings.monitor_scheduler_check_deadline_seconds
DEFAULT_CLAIM_LEASE_SECONDS = settings.monitor_scheduler_claim_lease_seconds
DEFAULT_HEARTBEAT_STATEMENT_TIMEOUT_SECONDS = (
    settings.monitor_scheduler_heartbeat_statement_timeout_seconds
)
DEFAULT_HEARTBEAT_LOCK_TIMEOUT_SECONDS = (
    settings.monitor_scheduler_heartbeat_lock_timeout_seconds
)
DEFAULT_HEARTBEAT_POOL_TIMEOUT_SECONDS = (
    settings.monitor_scheduler_heartbeat_pool_timeout_seconds
)
DEFAULT_DUE_SELECTION_LIMIT = 1000


DueMonitorProvider = Callable[[Session, datetime, int, float], list[UUID]]
CheckFunction = Callable[[Session, Monitor], object]
PostCheckHook = Callable[[Session, Monitor, object], None]


def _noop_post_check(
    db: Session,
    monitor: Monitor,
    result: object,
) -> None:
    return None


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def is_monitor_due(next_check_at: datetime | None, now: datetime) -> bool:
    """Return True when the durable schedule is due at ``now``.

    A null schedule is treated as due so legacy or partially migrated rows can
    recover instead of being skipped forever.
    """
    if next_check_at is None:
        return True
    return _as_utc(next_check_at) <= _as_utc(now)


def next_scheduled_check_at(
    previous_check_at: datetime,
    interval_seconds: int,
    now: datetime,
) -> datetime:
    """Return the next planned slot anchored to ``previous_check_at``.

    Slots that are already past are skipped in whole intervals.  This keeps the
    configured cadence stable after slow checks or delayed polling without
    replaying every missed slot.
    """
    planned = _as_utc(previous_check_at)
    current = _as_utc(now)
    interval = timedelta(seconds=interval_seconds)

    if interval <= timedelta(0):
        raise ValueError("interval_seconds must be greater than zero")

    candidate = planned + interval

    if candidate <= current:
        missed_slots = ((current - candidate) // interval) + 1
        candidate += missed_slots * interval

    return candidate


def _select_due_monitor_rows(
    db: Session,
    now: datetime,
    limit: int,
    *,
    for_update: bool,
) -> list[tuple[UUID, datetime | None, int]]:
    current = _as_utc(now)

    ranked = (
        select(
            Monitor.id.label("id"),
            Monitor.user_id.label("user_id"),
            Monitor.next_check_at.label("next_check_at"),
            func.row_number()
            .over(
                partition_by=Monitor.user_id,
                order_by=(Monitor.next_check_at.asc(), Monitor.id.asc()),
            )
            .label("user_rank"),
        )
        .where(
            Monitor.status == "active",
            or_(Monitor.next_check_at.is_(None), Monitor.next_check_at <= current),
            or_(
                Monitor.check_claimed_at.is_(None),
                Monitor.claim_expires_at.is_(None),
                Monitor.claim_expires_at <= current,
            ),
        )
        .subquery("ranked")
    )

    selected = (
        select(ranked.c.id, ranked.c.user_rank)
        .order_by(ranked.c.user_rank.asc(), ranked.c.id.asc())
        .limit(limit)
        .subquery("selected")
    )

    monitors = aliased(Monitor)
    statement = (
        select(
            monitors.id.label("id"),
            monitors.next_check_at.label("next_check_at"),
            monitors.interval.label("interval_seconds"),
        )
        .join(selected, selected.c.id == monitors.id)
        .order_by(
            selected.c.user_rank.asc(),
            monitors.next_check_at.asc(),
            monitors.id.asc(),
        )
    )

    if for_update:
        statement = statement.with_for_update(of=monitors, skip_locked=True)

    return [
        (row.id, row.next_check_at, row.interval_seconds)
        for row in db.execute(statement).all()
    ]


def get_due_monitor_ids(
    db: Session,
    now: datetime,
    limit: int = DEFAULT_DUE_SELECTION_LIMIT,
) -> list[UUID]:
    """Return due active monitor IDs without claiming them."""
    if limit < 1:
        return []
    return [row[0] for row in _select_due_monitor_rows(db, now, limit, for_update=False)]


def claim_due_monitors(
    db: Session,
    now: datetime,
    limit: int,
    lease_seconds: float = DEFAULT_CLAIM_LEASE_SECONDS,
) -> list[UUID]:
    """Atomically claim due active monitors for one scheduler cycle."""
    if limit < 1:
        return []
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be greater than zero")

    current = _as_utc(now)
    expires_at = current + timedelta(seconds=lease_seconds)

    rows = _select_due_monitor_rows(db, current, limit, for_update=True)
    if not rows:
        return []

    values = [
        {
            "monitor_id": monitor_id,
            "claimed_at": current,
            "expires_at": expires_at,
        }
        for monitor_id, _next_check_at, _interval_seconds in rows
    ]

    monitors_table = Monitor.__table__
    statement = (
        update(monitors_table)
        .where(monitors_table.c.id == bindparam("monitor_id"))
        .values(
            check_claimed_at=bindparam("claimed_at"),
            claim_expires_at=bindparam("expires_at"),
        )
    )

    db.execute(statement, values)
    db.commit()

    return [row[0] for row in rows]


def release_monitor_claim(
    db: Session,
    monitor_id: UUID,
    claimed_at: datetime,
) -> bool:
    """Release a claim without changing the durable schedule."""
    monitors_table = Monitor.__table__
    result = db.execute(
        update(monitors_table)
        .where(
            monitors_table.c.id == monitor_id,
            monitors_table.c.check_claimed_at == _as_utc(claimed_at),
        )
        .values(check_claimed_at=None, claim_expires_at=None),
    )
    db.commit()
    return result.rowcount == 1


def complete_monitor_claim(
    db: Session,
    monitor_id: UUID,
    claimed_at: datetime,
    previous_check_at: datetime,
    interval_seconds: int,
) -> datetime | None:
    """Advance the schedule from its planned slot and release the claim."""
    next_check_at = next_scheduled_check_at(
        previous_check_at,
        interval_seconds,
        claimed_at,
    )

    monitors_table = Monitor.__table__
    result = db.execute(
        update(monitors_table)
        .where(
            monitors_table.c.id == monitor_id,
            monitors_table.c.check_claimed_at == _as_utc(claimed_at),
        )
        .values(
            next_check_at=next_check_at,
            check_claimed_at=None,
            claim_expires_at=None,
        ),
    )
    db.commit()

    if result.rowcount != 1:
        return None

    return next_check_at


def claim_renewal_interval_seconds(lease_seconds: float) -> float:
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be greater than zero")
    return lease_seconds / 3.0


def is_monitor_claim_current(
    db: Session,
    monitor_id: UUID,
    claimed_at: datetime,
    now: datetime,
) -> bool:
    statement = select(Monitor.id).where(
        Monitor.id == monitor_id,
        Monitor.check_claimed_at == _as_utc(claimed_at),
        Monitor.claim_expires_at > _as_utc(now),
    )
    return db.scalar(statement) is not None


def _postgres_timeout_value(seconds: float) -> str:
    return f"{max(1, int(seconds * 1000))}ms"


def _renew_claim_on_connection(
    connection,
    monitor_id: UUID,
    claimed_at: datetime,
    now: datetime,
    lease_seconds: float,
) -> bool:
    current = _as_utc(now)
    result = connection.execute(
        update(Monitor.__table__)
        .where(
            Monitor.__table__.c.id == monitor_id,
            Monitor.__table__.c.check_claimed_at == _as_utc(claimed_at),
            Monitor.__table__.c.claim_expires_at > current,
        )
        .values(claim_expires_at=current + timedelta(seconds=lease_seconds)),
    )
    return result.rowcount == 1


def _apply_heartbeat_timeouts(
    connection,
    statement_timeout_seconds: float,
    lock_timeout_seconds: float,
) -> None:
    connection.execute(
        text("SELECT set_config('statement_timeout', :value, true)"),
        {"value": _postgres_timeout_value(statement_timeout_seconds)},
    )
    connection.execute(
        text("SELECT set_config('lock_timeout', :value, true)"),
        {"value": _postgres_timeout_value(lock_timeout_seconds)},
    )


def renew_monitor_claim(
    db: Session,
    monitor_id: UUID,
    claimed_at: datetime,
    now: datetime,
    lease_seconds: float,
) -> bool:
    if lease_seconds <= 0:
        raise ValueError("lease_seconds must be greater than zero")

    renewed = _renew_claim_on_connection(
        db,
        monitor_id,
        claimed_at,
        now,
        lease_seconds,
    )
    db.commit()
    return renewed


class ClaimHeartbeat:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        monitor_id: UUID,
        claimed_at: datetime,
        lease_seconds: float,
        clock: Callable[[], datetime],
        interval_seconds: float | None = None,
        statement_timeout_seconds: float = (
            DEFAULT_HEARTBEAT_STATEMENT_TIMEOUT_SECONDS
        ),
        lock_timeout_seconds: float = DEFAULT_HEARTBEAT_LOCK_TIMEOUT_SECONDS,
        pool_timeout_seconds: float = DEFAULT_HEARTBEAT_POOL_TIMEOUT_SECONDS,
        stop_timeout_seconds: float | None = None,
    ) -> None:
        maximum_interval = claim_renewal_interval_seconds(lease_seconds)
        resolved_interval = (
            maximum_interval if interval_seconds is None else interval_seconds
        )
        if resolved_interval <= 0 or not math.isfinite(resolved_interval):
            raise ValueError("interval_seconds must be greater than zero")
        if resolved_interval > maximum_interval:
            raise ValueError("interval_seconds cannot exceed lease_seconds / 3")

        timeout_values = {
            "statement_timeout_seconds": statement_timeout_seconds,
            "lock_timeout_seconds": lock_timeout_seconds,
            "pool_timeout_seconds": pool_timeout_seconds,
        }
        for name, value in timeout_values.items():
            if value <= 0 or not math.isfinite(value):
                raise ValueError(f"{name} must be greater than zero")

        minimum_stop_timeout = statement_timeout_seconds + pool_timeout_seconds
        resolved_stop_timeout = (
            minimum_stop_timeout + 2.0
            if stop_timeout_seconds is None
            else stop_timeout_seconds
        )
        if (
            resolved_stop_timeout < minimum_stop_timeout
            or not math.isfinite(resolved_stop_timeout)
        ):
            raise ValueError(
                "stop_timeout_seconds must cover pool and statement timeouts"
            )

        self._session_factory = session_factory
        self._monitor_id = monitor_id
        self._claimed_at = _as_utc(claimed_at)
        self._lease_seconds = lease_seconds
        self._clock = clock
        self._interval_seconds = resolved_interval
        self._statement_timeout_seconds = statement_timeout_seconds
        self._lock_timeout_seconds = lock_timeout_seconds
        self._pool_timeout_seconds = pool_timeout_seconds
        self._stop_timeout_seconds = resolved_stop_timeout
        self._stop_event = threading.Event()
        self._lost_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def lost(self) -> bool:
        return self._lost_event.is_set()

    @property
    def thread_alive(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run,
                name=f"averisq-claim-heartbeat-{self._monitor_id}",
                daemon=True,
            )
            self._thread.start()

    def _run(self) -> None:
        while not self._stop_event.wait(self._interval_seconds):
            if not self.renew_now():
                return

    def renew_now(self) -> bool:
        if self.lost:
            return False

        db = None
        connection = None
        renewed = False

        try:
            db = self._session_factory()
            if self.lost:
                return False

            connection = db.connection(
                execution_options={"pool_timeout": self._pool_timeout_seconds}
            )
            if self.lost:
                return False

            _apply_heartbeat_timeouts(
                connection,
                self._statement_timeout_seconds,
                self._lock_timeout_seconds,
            )
            renewed = _renew_claim_on_connection(
                connection,
                self._monitor_id,
                self._claimed_at,
                _as_utc(self._clock()),
                self._lease_seconds,
            )
            db.commit()
        except Exception:
            logger.exception(
                "Claim renewal failed for monitor %s",
                self._monitor_id,
            )
            renewed = False
            if db is not None:
                try:
                    db.rollback()
                except Exception:
                    logger.exception(
                        "Failed to roll back claim renewal for monitor %s",
                        self._monitor_id,
                    )
        finally:
            if connection is not None:
                try:
                    connection.close()
                except Exception:
                    logger.exception(
                        "Failed to close claim renewal connection for monitor %s",
                        self._monitor_id,
                    )

            if db is not None:
                try:
                    db.close()
                except Exception:
                    logger.exception(
                        "Failed to close claim renewal session for monitor %s",
                        self._monitor_id,
                    )

        if not renewed:
            self.mark_lost()

        return renewed

    def mark_lost(self) -> None:
        self._lost_event.set()
        self._stop_event.set()

    def stop(self) -> None:
        self._stop_event.set()
        thread = self._thread
        if thread is None or thread is threading.current_thread():
            return

        thread.join(timeout=self._stop_timeout_seconds)

        if thread.is_alive():
            logger.warning(
                "Claim heartbeat for monitor %s did not stop promptly",
                self._monitor_id,
            )


class MonitorScheduler:
    """Poll durable due monitors and run checks in a bounded thread pool.

    The in-memory in-flight set prevents duplicate local submissions.  Durable
    claim columns and PostgreSQL row/advisory locks prevent duplicate execution
    across scheduler processes.
    """

    def __init__(
        self,
        *,
        session_factory: Callable[[], Session] = SessionLocal,
        check_function: CheckFunction = check_monitor,
        post_check_hook: PostCheckHook = _noop_post_check,
        due_monitor_provider: DueMonitorProvider = claim_due_monitors,
        poll_interval_seconds: float = DEFAULT_POLL_INTERVAL_SECONDS,
        max_concurrent_checks: int = DEFAULT_MAX_CONCURRENT_CHECKS,
        max_queued_checks: int = DEFAULT_MAX_QUEUED_CHECKS,
        check_deadline_seconds: float = DEFAULT_CHECK_DEADLINE_SECONDS,
        claim_lease_seconds: float = DEFAULT_CLAIM_LEASE_SECONDS,
        clock: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
    ) -> None:
        if poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds must be greater than zero")

        if max_concurrent_checks < 1:
            raise ValueError("max_concurrent_checks must be at least one")

        if max_queued_checks < 0:
            raise ValueError("max_queued_checks cannot be negative")

        if check_deadline_seconds <= 0:
            raise ValueError("check_deadline_seconds must be greater than zero")

        if claim_lease_seconds <= 0:
            raise ValueError("claim_lease_seconds must be greater than zero")

        if claim_lease_seconds <= check_deadline_seconds:
            raise ValueError(
                "claim_lease_seconds must exceed check_deadline_seconds"
            )

        self._session_factory = session_factory
        self._check_function = check_function
        self._post_check_hook = post_check_hook
        self._due_monitor_provider = due_monitor_provider
        self._poll_interval_seconds = poll_interval_seconds
        self._max_concurrent_checks = max_concurrent_checks
        self._max_queued_checks = max_queued_checks
        self._check_deadline_seconds = check_deadline_seconds
        self._claim_lease_seconds = claim_lease_seconds
        self._clock = clock

        self._stop_event = threading.Event()

        self._in_flight_condition = threading.Condition()
        self._in_flight: set[UUID] = set()
        self._queued: set[UUID] = set()

        self._executor: ThreadPoolExecutor | None = None
        self._thread: threading.Thread | None = None
        self._run_immediately = True

    @property
    def is_running(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    @property
    def in_flight_monitor_ids(self) -> set[UUID]:
        with self._in_flight_condition:
            return set(self._in_flight) | set(self._queued)

    def start(self, *, run_immediately: bool = True) -> None:
        """Start the polling thread if it is not already running."""
        if self.is_running:
            return

        self._stop_event.clear()
        self._run_immediately = run_immediately

        self._executor = ThreadPoolExecutor(
            max_workers=self._max_concurrent_checks,
            thread_name_prefix="averisq-monitor-check",
        )

        self._thread = threading.Thread(
            target=self._run_loop,
            name="averisq-monitor-scheduler",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop polling, then wait for checks that are already running."""
        self._stop_event.set()

        thread = self._thread

        if thread is not None:
            thread.join()

        executor = self._executor

        if executor is not None:
            executor.shutdown(wait=True)

        self._thread = None
        self._executor = None

    def wait_for_idle(self, timeout: float | None = None) -> bool:
        """Wait until no checks are in flight and return whether that happened."""
        with self._in_flight_condition:
            return self._in_flight_condition.wait_for(
                lambda: not self._in_flight and not self._queued,
                timeout=timeout,
            )

    def run_once(self) -> list[UUID]:
        """Claim and run one bounded polling cycle."""
        if self._stop_event.is_set() or self._executor is None:
            return []

        now = _as_utc(self._clock())

        with self._in_flight_condition:
            capacity = (
                self._max_concurrent_checks
                + self._max_queued_checks
                - len(self._in_flight)
                - len(self._queued)
            )

        if capacity < 1:
            return []

        db = self._session_factory()

        try:
            due_monitor_ids = self._due_monitor_provider(
                db,
                now,
                capacity,
                self._claim_lease_seconds,
            )
        finally:
            db.close()

        scheduled_monitor_ids: list[UUID] = []

        for monitor_id in due_monitor_ids:
            if self._schedule_check(monitor_id, now):
                scheduled_monitor_ids.append(monitor_id)

        return scheduled_monitor_ids

    def _run_loop(self) -> None:
        if not self._run_immediately:
            self._stop_event.wait(self._poll_interval_seconds)

        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception:
                logger.exception("Monitor scheduler polling cycle failed")

            self._stop_event.wait(self._poll_interval_seconds)

    def _schedule_check(self, monitor_id: UUID, claimed_at: datetime) -> bool:
        executor = self._executor

        if executor is None:
            return False

        capacity = self._max_concurrent_checks + self._max_queued_checks

        with self._in_flight_condition:
            if (
                self._stop_event.is_set()
                or monitor_id in self._in_flight
                or monitor_id in self._queued
                or len(self._in_flight) + len(self._queued) >= capacity
            ):
                return False

            self._queued.add(monitor_id)

            try:
                future = executor.submit(
                    self._run_tracked_check,
                    monitor_id,
                    claimed_at,
                )
            except RuntimeError:
                self._queued.discard(monitor_id)
                self._in_flight_condition.notify_all()
                raise

        future.add_done_callback(
            lambda _future: self._release_check(monitor_id)
        )

        return True

    def _run_tracked_check(
        self,
        monitor_id: UUID,
        claimed_at: datetime,
    ) -> None:
        with self._in_flight_condition:
            self._queued.discard(monitor_id)
            self._in_flight.add(monitor_id)
        self._run_check(monitor_id, claimed_at)

    def _release_check(self, monitor_id: UUID) -> None:
        with self._in_flight_condition:
            self._in_flight.discard(monitor_id)
            self._queued.discard(monitor_id)
            self._in_flight_condition.notify_all()

    @staticmethod
    def _safe_release_claim(
        db: Session,
        monitor_id: UUID,
        claimed_at: datetime,
    ) -> None:
        try:
            release_monitor_claim(db, monitor_id, claimed_at)
        except Exception:
            logger.exception("Failed to release claim for monitor %s", monitor_id)
            try:
                db.rollback()
            except Exception:
                logger.exception(
                    "Failed to roll back claim release for monitor %s",
                    monitor_id,
                )

    @staticmethod
    def _safe_complete_claim(
        db: Session,
        monitor_id: UUID,
        claimed_at: datetime,
        previous_check_at: datetime,
        interval_seconds: int,
    ) -> None:
        try:
            next_check_at = complete_monitor_claim(
                db,
                monitor_id,
                claimed_at,
                previous_check_at,
                interval_seconds,
            )
            if next_check_at is None:
                logger.warning(
                    "Claim completion skipped for stale monitor %s",
                    monitor_id,
                )
        except Exception:
            logger.exception("Failed to complete claim for monitor %s", monitor_id)
            try:
                db.rollback()
            except Exception:
                logger.exception(
                    "Failed to roll back claim completion for monitor %s",
                    monitor_id,
                )

    def _claim_is_owned(
        self,
        db: Session,
        monitor_id: UUID,
        claimed_at: datetime,
        heartbeat: ClaimHeartbeat | None,
    ) -> bool:
        if heartbeat is not None and heartbeat.lost:
            return False

        try:
            return is_monitor_claim_current(
                db,
                monitor_id,
                claimed_at,
                _as_utc(self._clock()),
            )
        except Exception:
            logger.exception(
                "Failed to verify claim ownership for monitor %s",
                monitor_id,
            )
            if heartbeat is not None:
                heartbeat.mark_lost()
            return False

    def _run_check(self, monitor_id: UUID, claimed_at: datetime) -> None:
        db = self._session_factory()
        lock_key = f"averisq:check:{monitor_id}"
        lock_connection = None
        locked = False
        heartbeat: ClaimHeartbeat | None = None
        attempt_started = False
        deadline = time.monotonic() + self._check_deadline_seconds
        claimed_at = _as_utc(claimed_at)

        try:
            get_bind = getattr(db, "get_bind", None)

            if get_bind is not None:
                bind = get_bind()
                connect = getattr(bind, "connect", None)

                if connect is not None:
                    lock_connection = connect()
                    locked = bool(
                        lock_connection.execute(
                            text(
                                "SELECT pg_try_advisory_lock(hashtext(:key)::bigint)"
                            ),
                            {"key": lock_key},
                        ).scalar()
                    )
                    if not locked:
                        logger.info(
                            "Skipping monitor %s because another worker owns it",
                            monitor_id,
                        )
                        self._safe_release_claim(db, monitor_id, claimed_at)
                        return

            monitor = db.get(Monitor, monitor_id)

            if monitor is None:
                logger.info("Skipping deleted monitor %s", monitor_id)
                self._safe_release_claim(db, monitor_id, claimed_at)
                return

            if monitor.status != "active":
                logger.info("Skipping inactive monitor %s", monitor_id)
                self._safe_release_claim(db, monitor_id, claimed_at)
                return

            if not self._claim_is_owned(
                db,
                monitor_id,
                claimed_at,
                None,
            ):
                logger.info(
                    "Skipping monitor %s because its claim is no longer current",
                    monitor_id,
                )
                return

            previous_check_at = _as_utc(
                monitor.next_check_at or claimed_at
            )
            interval_seconds = monitor.interval

            heartbeat = ClaimHeartbeat(
                self._session_factory,
                monitor_id,
                claimed_at,
                self._claim_lease_seconds,
                self._clock,
                interval_seconds=claim_renewal_interval_seconds(
                    self._claim_lease_seconds
                ),
            )
            heartbeat.start()

            check_params = {}
            try:
                signature = inspect.signature(self._check_function)
                if "deadline" in signature.parameters:
                    check_params["deadline"] = deadline
            except (TypeError, ValueError):
                pass

            attempt_started = True
            result = self._check_function(db, monitor, **check_params)

            if not self._claim_is_owned(
                db,
                monitor_id,
                claimed_at,
                heartbeat,
            ):
                logger.warning(
                    "Skipping post-check processing for monitor %s because its claim was lost",
                    monitor_id,
                )
                return

            try:
                self._post_check_hook(db, monitor, result)
            except Exception:
                logger.exception("Post-check hook failed for monitor %s", monitor_id)
                db.rollback()

            if not self._claim_is_owned(
                db,
                monitor_id,
                claimed_at,
                heartbeat,
            ):
                logger.warning(
                    "Skipping claim completion for monitor %s because its claim was lost",
                    monitor_id,
                )
                return

            self._safe_complete_claim(
                db,
                monitor_id,
                claimed_at,
                previous_check_at,
                interval_seconds,
            )

        except Exception:
            logger.exception("Monitor check failed for monitor %s", monitor_id)
            try:
                db.rollback()
            except Exception:
                logger.exception(
                    "Failed to roll back session for monitor %s",
                    monitor_id,
                )

            if attempt_started:
                if self._claim_is_owned(
                    db,
                    monitor_id,
                    claimed_at,
                    heartbeat,
                ):
                    self._safe_complete_claim(
                        db,
                        monitor_id,
                        claimed_at,
                        previous_check_at,
                        interval_seconds,
                    )
                else:
                    logger.warning(
                        "Skipping claim completion for failed monitor %s because its claim was lost",
                        monitor_id,
                    )
            else:
                self._safe_release_claim(db, monitor_id, claimed_at)
        finally:
            if heartbeat is not None:
                try:
                    heartbeat.stop()
                except Exception:
                    logger.exception(
                        "Failed to stop claim heartbeat for monitor %s",
                        monitor_id,
                    )

            if locked and lock_connection is not None:
                try:
                    lock_connection.execute(
                        text(
                            "SELECT pg_advisory_unlock(hashtext(:key)::bigint)"
                        ),
                        {"key": lock_key},
                    )
                except Exception:
                    logger.exception(
                        "Failed to release advisory lock for monitor %s",
                        monitor_id,
                    )

            if lock_connection is not None and lock_connection is not db:
                try:
                    lock_connection.close()
                except Exception:
                    logger.exception(
                        "Failed to close advisory lock connection for monitor %s",
                        monitor_id,
                    )

            db.close()
