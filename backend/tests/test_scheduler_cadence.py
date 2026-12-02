from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from threading import Event, Thread
from time import monotonic, sleep
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.user import User
from app.schemas.monitor import MonitorCreate
from app.services.monitor_service import (
    create_monitor_service,
    update_monitor_service,
)
from app.services import scheduler as scheduler_module
from app.services.scheduler import (
    ClaimHeartbeat,
    MonitorScheduler,
    claim_due_monitors,
    claim_renewal_interval_seconds,
    complete_monitor_claim,
    get_due_monitor_ids,
    is_monitor_claim_current,
    release_monitor_claim,
    renew_monitor_claim,
)
from app.schemas.monitor import MonitorUpdate
from tests.test_database import TestSessionLocal, test_engine


PLANNED_NOW = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def wait_until(predicate, timeout=2.0):
    deadline = monotonic() + timeout

    while monotonic() < deadline:
        if predicate():
            return True
        sleep(0.01)

    return predicate()


def claim_expiry(monitor_id):
    stored = reload_monitor(monitor_id)
    return None if stored.claim_expires_at is None else _as_utc(stored.claim_expires_at)


@pytest.fixture
def cadence_data():
    database_name = make_url(str(test_engine.url)).database

    if database_name != "averisq_test_db":
        raise RuntimeError("Cadence tests must use averisq_test_db")

    user = User(
        id=uuid4(),
        email=f"cadence-{uuid4()}@example.com",
        password_hash="test_hash",
    )

    with TestSessionLocal() as db:
        db.add(user)
        db.commit()
        db.refresh(user)

    monitor_ids: list = []

    def create_monitor(
        *,
        interval: int = 60,
        status: str = "active",
        next_check_at: datetime | None = PLANNED_NOW,
    ) -> Monitor:
        monitor = Monitor(
            id=uuid4(),
            user_id=user.id,
            name=f"Cadence monitor {uuid4()}",
            url="https://example.com/",
            interval=interval,
            status=status,
            next_check_at=next_check_at,
        )

        with TestSessionLocal() as db:
            db.add(monitor)
            db.commit()
            db.refresh(monitor)

        monitor_ids.append(monitor.id)
        return monitor

    try:
        yield user, create_monitor, monitor_ids
    finally:
        with TestSessionLocal() as db:
            if monitor_ids:
                db.execute(
                    delete(MonitorResult).where(
                        MonitorResult.monitor_id.in_(monitor_ids)
                    )
                )
                db.execute(delete(Monitor).where(Monitor.id.in_(monitor_ids)))
            db.execute(delete(User).where(User.id == user.id))
            db.commit()


def reload_monitor(monitor_id):
    with TestSessionLocal() as db:
        return db.get(Monitor, monitor_id)


@contextmanager
def running_scheduler(scheduler):
    scheduler.start(run_immediately=False)

    try:
        yield scheduler
    finally:
        scheduler.stop()


def make_db_scheduler(
    check_function,
    current_now,
    *,
    claim_lease_seconds: float = 90.0,
    check_deadline_seconds: float = 30.0,
    due_monitor_provider=None,
    post_check_hook=None,
    session_factory=TestSessionLocal,
):
    return MonitorScheduler(
        session_factory=session_factory,
        check_function=check_function,
        post_check_hook=post_check_hook or (lambda db, monitor, result: None),
        due_monitor_provider=due_monitor_provider or claim_due_monitors,
        poll_interval_seconds=5.0,
        check_deadline_seconds=check_deadline_seconds,
        claim_lease_seconds=claim_lease_seconds,
        clock=lambda: current_now[0],
    )


class FailingResultCommitSession:
    def __init__(self, session) -> None:
        self._session = session
        self.fail_result_commit = False

    def __getattr__(self, name):
        return getattr(self._session, name)

    def add(self, instance):
        if isinstance(instance, MonitorResult):
            self.fail_result_commit = True

        return self._session.add(instance)

    def commit(self):
        if self.fail_result_commit:
            self.fail_result_commit = False
            raise SQLAlchemyError("simulated result commit failure")

        return self._session.commit()

    def rollback(self):
        return self._session.rollback()


class FailingRenewalConnection:
    def __init__(self, connection) -> None:
        self._connection = connection

    def __getattr__(self, name):
        return getattr(self._connection, name)

    def execute(self, *args, **kwargs):
        raise SQLAlchemyError("simulated renewal failure")

    def close(self):
        return self._connection.close()


class FailingRenewalSession:
    def __init__(self, session) -> None:
        self._session = session

    def __getattr__(self, name):
        return getattr(self._session, name)

    def connection(self, *args, **kwargs):
        return FailingRenewalConnection(
            self._session.connection(*args, **kwargs)
        )

    def close(self):
        return self._session.close()


class RecordingHeartbeat(ClaimHeartbeat):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.stop_called = False

    def stop(self):
        self.stop_called = True
        return super().stop()


class TrackingSession(Session):
    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.closed_count = 0
        self.connections: list = []

    def connection(self, bind_arguments=None, execution_options=None):
        connection = super().connection(
            bind_arguments=bind_arguments,
            execution_options=execution_options,
        )
        self.connections.append(connection)
        return connection

    def close(self):
        self.closed_count += 1
        return super().close()


def tracked_session_factory():
    sessions: list[TrackingSession] = []

    def factory():
        session = TrackingSession(
            bind=test_engine,
            autoflush=False,
            autocommit=False,
        )
        sessions.append(session)
        return session

    return factory, sessions


def assert_heartbeat_resources_closed(sessions):
    assert sessions
    assert all(session.closed_count == 1 for session in sessions)
    assert all(len(session.connections) == 1 for session in sessions)
    assert all(
        connection.closed
        for session in sessions
        for connection in session.connections
    )


def test_new_monitor_receives_immediate_initial_schedule(cadence_data):
    user, _create_monitor, monitor_ids = cadence_data

    before = datetime.now(timezone.utc)

    with TestSessionLocal() as db:
        monitor = create_monitor_service(
            db,
            MonitorCreate(name="Fresh monitor", url="https://example.com/"),
            user.id,
        )
        monitor_ids.append(monitor.id)

    after = datetime.now(timezone.utc)
    stored = reload_monitor(monitor.id)

    assert stored.next_check_at is not None
    assert before <= _as_utc(stored.next_check_at) <= after
    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None


def test_sixty_second_monitor_is_due_at_planned_time(cadence_data):
    user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert get_due_monitor_ids(
            db,
            PLANNED_NOW - timedelta(seconds=1),
        ) == []
        assert get_due_monitor_ids(db, PLANNED_NOW) == [monitor.id]


def test_completion_duration_does_not_shift_future_schedule(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        claimed = claim_due_monitors(db, PLANNED_NOW, 10, 90)
    assert claimed == [monitor.id]

    slow_completion = PLANNED_NOW + timedelta(seconds=50)

    with TestSessionLocal() as db:
        next_check_at = complete_monitor_claim(
            db,
            monitor.id,
            PLANNED_NOW,
            PLANNED_NOW,
            monitor.interval,
        )

    assert next_check_at == PLANNED_NOW + timedelta(seconds=60)
    stored = reload_monitor(monitor.id)
    assert _as_utc(stored.next_check_at) == PLANNED_NOW + timedelta(seconds=60)
    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None
    assert slow_completion > _as_utc(stored.next_check_at) - timedelta(seconds=20)


def test_claimed_monitor_cannot_be_reclaimed_while_lease_is_active(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]

    with TestSessionLocal() as db:
        assert claim_due_monitors(
            db,
            PLANNED_NOW + timedelta(seconds=30),
            10,
            90,
        ) == []


def test_missed_slots_are_skipped_without_a_catch_up_burst(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    delayed_claim = PLANNED_NOW + timedelta(seconds=130)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, delayed_claim, 10, 90) == [monitor.id]
        next_check_at = complete_monitor_claim(
            db,
            monitor.id,
            delayed_claim,
            PLANNED_NOW,
            monitor.interval,
        )

    assert next_check_at == PLANNED_NOW + timedelta(seconds=180)

    with TestSessionLocal() as db:
        assert get_due_monitor_ids(
            db,
            PLANNED_NOW + timedelta(seconds=130),
        ) == []


def test_different_monitors_are_selected_independently(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data

    first = create_monitor(next_check_at=PLANNED_NOW)
    second = create_monitor(next_check_at=PLANNED_NOW + timedelta(seconds=10))

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [first.id]
        assert claim_due_monitors(
            db,
            PLANNED_NOW + timedelta(seconds=10),
            10,
            90,
        ) == [second.id]


def test_interval_update_recalculates_next_schedule(cadence_data):
    user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(
        interval=60,
        next_check_at=PLANNED_NOW + timedelta(seconds=30),
    )

    original_next_check_at = _as_utc(monitor.next_check_at)
    before_update = datetime.now(timezone.utc)

    with TestSessionLocal() as db:
        update_monitor_service(
            db,
            monitor.id,
            MonitorUpdate(interval=120),
            user.id,
        )

    after_update = datetime.now(timezone.utc)
    stored = reload_monitor(monitor.id)

    assert original_next_check_at - timedelta(seconds=60) == PLANNED_NOW - (
        timedelta(seconds=30)
    )
    assert before_update <= _as_utc(stored.next_check_at) <= after_update
    assert stored.interval == 120
    assert stored.name == monitor.name
    assert stored.status == "active"


def test_paused_monitor_is_excluded_and_resume_is_immediately_eligible(
    cadence_data,
):
    user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(status="active", next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]
        release_monitor_claim(db, monitor.id, PLANNED_NOW)

        update_monitor_service(
            db,
            monitor.id,
            MonitorUpdate(status="paused"),
            user.id,
        )

    with TestSessionLocal() as db:
        assert get_due_monitor_ids(db, PLANNED_NOW + timedelta(days=1)) == []

    with TestSessionLocal() as db:
        update_monitor_service(
            db,
            monitor.id,
            MonitorUpdate(status="active"),
            user.id,
        )

    stored = reload_monitor(monitor.id)

    assert stored.status == "active"
    assert _as_utc(stored.next_check_at) <= datetime.now(timezone.utc)
    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None


def test_deleted_monitor_cannot_execute_stale_work(cadence_data):
    _user, create_monitor, monitor_ids = cadence_data
    monitor = create_monitor(next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]
        db.delete(db.get(Monitor, monitor.id))
        db.commit()

    with TestSessionLocal() as db:
        release_monitor_claim(db, monitor.id, PLANNED_NOW)
        assert get_due_monitor_ids(db, PLANNED_NOW) == []

    monitor_ids.remove(monitor.id)


def test_two_scheduler_processes_cannot_claim_the_same_monitor(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(next_check_at=PLANNED_NOW)

    with TestSessionLocal() as first_db:
        first_claim = claim_due_monitors(first_db, PLANNED_NOW, 10, 90)

    with TestSessionLocal() as second_db:
        second_claim = claim_due_monitors(second_db, PLANNED_NOW, 10, 90)

    assert first_claim == [monitor.id]
    assert second_claim == []


def test_expired_claim_is_recoverable(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 1) == [monitor.id]

        stored = db.get(Monitor, monitor.id)
        assert _as_utc(stored.claim_expires_at) == PLANNED_NOW + timedelta(seconds=1)

    with TestSessionLocal() as db:
        assert claim_due_monitors(
            db,
            PLANNED_NOW + timedelta(seconds=2),
            10,
            90,
        ) == [monitor.id]

        stored = db.get(Monitor, monitor.id)
        assert _as_utc(stored.check_claimed_at) == PLANNED_NOW + timedelta(seconds=2)
        assert _as_utc(stored.claim_expires_at) == PLANNED_NOW + timedelta(seconds=92)
        assert _as_utc(stored.next_check_at) == PLANNED_NOW


def test_shutdown_leaves_no_permanent_durable_claim(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(next_check_at=PLANNED_NOW)

    scheduler = MonitorScheduler(
        session_factory=TestSessionLocal,
        check_function=lambda db, checked_monitor: None,
        poll_interval_seconds=60.0,
        clock=lambda: PLANNED_NOW,
    )

    scheduler.start(run_immediately=False)

    try:
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True
    finally:
        scheduler.stop()

    stored = reload_monitor(monitor.id)

    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None
    assert _as_utc(stored.next_check_at) == PLANNED_NOW + timedelta(seconds=60)


def test_unexpected_check_exception_advances_schedule_without_poll_retry(
    cadence_data,
):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    calls: list = []

    def check(_db, checked_monitor):
        calls.append(checked_monitor.id)
        raise RuntimeError("simulated unexpected check failure")

    scheduler = make_db_scheduler(check, current_now)

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert len(calls) == 1
    stored = reload_monitor(monitor.id)
    assert _as_utc(stored.next_check_at) == PLANNED_NOW + timedelta(seconds=60)
    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None

    current_now[0] = PLANNED_NOW + timedelta(seconds=59)

    with running_scheduler(scheduler):
        assert scheduler.run_once() == []
        assert scheduler.wait_for_idle(5.0) is True

    assert len(calls) == 1

    current_now[0] = PLANNED_NOW + timedelta(seconds=60)

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert len(calls) == 2


def test_advisory_lock_skip_does_not_advance_schedule(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    calls: list = []
    lock_key = f"averisq:check:{monitor.id}"

    def check(_db, checked_monitor):
        calls.append(checked_monitor.id)

    scheduler = make_db_scheduler(check, current_now)

    with test_engine.connect() as lock_connection:
        lock_connection.execute(
            text("SELECT pg_advisory_lock(hashtext(:key)::bigint)"),
            {"key": lock_key},
        )

        try:
            with running_scheduler(scheduler):
                assert scheduler.run_once() == [monitor.id]
                assert scheduler.wait_for_idle(5.0) is True

            assert calls == []
            stored = reload_monitor(monitor.id)
            assert _as_utc(stored.next_check_at) == PLANNED_NOW
            assert stored.check_claimed_at is None
            assert stored.claim_expires_at is None
        finally:
            lock_connection.execute(
                text("SELECT pg_advisory_unlock(hashtext(:key)::bigint)"),
                {"key": lock_key},
            )

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert calls == [monitor.id]


def test_result_commit_failure_advances_schedule_without_poll_retry(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    calls: list = []

    def check(db, checked_monitor):
        calls.append(checked_monitor.id)
        db.add(
            MonitorResult(
                id=uuid4(),
                monitor_id=checked_monitor.id,
                status_code=200,
                response_time_ms=1,
                is_success=True,
                checked_at=datetime.now(timezone.utc),
            )
        )
        db.commit()

    def session_factory():
        return FailingResultCommitSession(TestSessionLocal())

    scheduler = make_db_scheduler(
        check,
        current_now,
        session_factory=session_factory,
    )

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert calls == [monitor.id]

    with TestSessionLocal() as db:
        results = list(
            db.scalars(
                select(MonitorResult).where(
                    MonitorResult.monitor_id == monitor.id
                )
            )
        )

    assert results == []
    stored = reload_monitor(monitor.id)
    assert _as_utc(stored.next_check_at) == PLANNED_NOW + timedelta(seconds=60)
    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None

    current_now[0] = PLANNED_NOW + timedelta(seconds=59)

    with running_scheduler(scheduler):
        assert scheduler.run_once() == []
        assert scheduler.wait_for_idle(5.0) is True

    assert len(calls) == 1


def test_non_default_claim_lease_reaches_claim_operation(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    leases: list[float] = []
    expiries: list[datetime] = []

    def due_provider(db, now, limit, lease_seconds):
        leases.append(lease_seconds)
        return claim_due_monitors(db, now, limit, lease_seconds)

    def check(db, checked_monitor):
        stored = db.get(Monitor, checked_monitor.id)
        expiries.append(_as_utc(stored.claim_expires_at))

    scheduler = make_db_scheduler(
        check,
        current_now,
        claim_lease_seconds=17.0,
        check_deadline_seconds=5.0,
        due_monitor_provider=due_provider,
    )

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert leases == [17.0]
    assert expiries == [PLANNED_NOW + timedelta(seconds=17)]


def test_stale_worker_cannot_release_or_complete_newer_claim(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    first_claim_at = PLANNED_NOW
    second_claim_at = PLANNED_NOW + timedelta(seconds=2)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, first_claim_at, 10, 1) == [monitor.id]

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, second_claim_at, 10, 90) == [monitor.id]

        stored = db.get(Monitor, monitor.id)
        assert _as_utc(stored.check_claimed_at) == second_claim_at

    with TestSessionLocal() as db:
        assert release_monitor_claim(db, monitor.id, first_claim_at) is False

        stored = db.get(Monitor, monitor.id)
        assert _as_utc(stored.check_claimed_at) == second_claim_at

    with TestSessionLocal() as db:
        assert (
            complete_monitor_claim(
                db,
                monitor.id,
                first_claim_at,
                PLANNED_NOW,
                monitor.interval,
            )
            is None
        )

        stored = db.get(Monitor, monitor.id)
        assert _as_utc(stored.check_claimed_at) == second_claim_at
        assert _as_utc(stored.next_check_at) == PLANNED_NOW

    with TestSessionLocal() as db:
        assert complete_monitor_claim(
            db,
            monitor.id,
            second_claim_at,
            PLANNED_NOW,
            monitor.interval,
        ) == PLANNED_NOW + timedelta(seconds=60)

    stored = reload_monitor(monitor.id)
    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None
    assert _as_utc(stored.next_check_at) == PLANNED_NOW + timedelta(seconds=60)


def test_claim_renewal_extends_expiry_by_configured_lease(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 1) == [monitor.id]

    renewed_at = PLANNED_NOW + timedelta(seconds=0.5)

    with TestSessionLocal() as db:
        assert renew_monitor_claim(
            db,
            monitor.id,
            PLANNED_NOW,
            renewed_at,
            17.0,
        ) is True

    assert claim_expiry(monitor.id) == PLANNED_NOW + timedelta(seconds=17.5)

    with TestSessionLocal() as db:
        assert is_monitor_claim_current(
            db,
            monitor.id,
            PLANNED_NOW,
            PLANNED_NOW + timedelta(seconds=17),
        ) is True
        assert is_monitor_claim_current(
            db,
            monitor.id,
            PLANNED_NOW,
            PLANNED_NOW + timedelta(seconds=18),
        ) is False


def test_claim_heartbeat_renews_unexpired_claim(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 3) == [monitor.id]

    heartbeat = ClaimHeartbeat(
        TestSessionLocal,
        monitor.id,
        PLANNED_NOW,
        3.0,
        lambda: current_now[0],
        interval_seconds=0.05,
    )
    heartbeat.start()

    try:
        current_now[0] = PLANNED_NOW + timedelta(seconds=1)
        assert wait_until(
            lambda: claim_expiry(monitor.id)
            == PLANNED_NOW + timedelta(seconds=4)
        )
        assert heartbeat.lost is False
    finally:
        heartbeat.stop()

    assert heartbeat.thread_alive is False


def test_claim_heartbeat_cannot_renew_expired_claim(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 1) == [monitor.id]

    heartbeat = ClaimHeartbeat(
        TestSessionLocal,
        monitor.id,
        PLANNED_NOW,
        3.0,
        lambda: PLANNED_NOW + timedelta(seconds=2),
        interval_seconds=1.0,
    )

    assert heartbeat.renew_now() is False
    assert heartbeat.lost is True
    assert claim_expiry(monitor.id) == PLANNED_NOW + timedelta(seconds=1)


def test_claim_heartbeat_cannot_renew_newer_claim(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    first_claim_at = PLANNED_NOW
    second_claim_at = PLANNED_NOW + timedelta(seconds=2)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, first_claim_at, 10, 1) == [monitor.id]

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, second_claim_at, 10, 90) == [monitor.id]

    heartbeat = ClaimHeartbeat(
        TestSessionLocal,
        monitor.id,
        first_claim_at,
        3.0,
        lambda: second_claim_at,
        interval_seconds=1.0,
    )

    assert heartbeat.renew_now() is False
    assert heartbeat.lost is True

    stored = reload_monitor(monitor.id)
    assert _as_utc(stored.check_claimed_at) == second_claim_at
    assert _as_utc(stored.claim_expires_at) == second_claim_at + timedelta(
        seconds=90
    )


def test_claim_heartbeat_marks_missing_claim_as_lost(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]
        assert release_monitor_claim(db, monitor.id, PLANNED_NOW) is True

    heartbeat = ClaimHeartbeat(
        TestSessionLocal,
        monitor.id,
        PLANNED_NOW,
        90.0,
        lambda: PLANNED_NOW,
        interval_seconds=30.0,
    )

    assert heartbeat.renew_now() is False
    assert heartbeat.lost is True
    assert claim_expiry(monitor.id) is None


def test_claim_heartbeat_renewal_failure_is_conservative(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]

    heartbeat = ClaimHeartbeat(
        lambda: FailingRenewalSession(TestSessionLocal()),
        monitor.id,
        PLANNED_NOW,
        90.0,
        lambda: PLANNED_NOW,
        interval_seconds=30.0,
    )

    assert heartbeat.renew_now() is False
    assert heartbeat.lost is True
    assert claim_expiry(monitor.id) == PLANNED_NOW + timedelta(seconds=90)


def test_renewal_failure_prevents_post_check_and_completion(
    cadence_data, monkeypatch
):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    created: list[RecordingHeartbeat] = []
    post_calls: list = []

    def check(_db, checked_monitor):
        created[0].mark_lost()
        return None

    def post_check(_db, checked_monitor, result):
        post_calls.append(checked_monitor.id)

    def heartbeat_factory(*args, **kwargs):
        heartbeat = RecordingHeartbeat(*args, **kwargs)
        created.append(heartbeat)
        return heartbeat

    monkeypatch.setattr(
        scheduler_module,
        "ClaimHeartbeat",
        heartbeat_factory,
    )

    scheduler = make_db_scheduler(
        check,
        current_now,
        post_check_hook=post_check,
    )

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert post_calls == []
    assert len(created) == 1
    assert created[0].stop_called is True

    stored = reload_monitor(monitor.id)
    assert _as_utc(stored.next_check_at) == PLANNED_NOW
    assert _as_utc(stored.check_claimed_at) == PLANNED_NOW
    assert _as_utc(stored.claim_expires_at) == PLANNED_NOW + timedelta(seconds=90)


def test_successful_check_stops_claim_heartbeat(cadence_data, monkeypatch):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    created: list[RecordingHeartbeat] = []

    def heartbeat_factory(*args, **kwargs):
        heartbeat = RecordingHeartbeat(*args, **kwargs)
        created.append(heartbeat)
        return heartbeat

    monkeypatch.setattr(
        scheduler_module,
        "ClaimHeartbeat",
        heartbeat_factory,
    )

    scheduler = make_db_scheduler(
        lambda _db, _checked_monitor: None,
        current_now,
    )

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert len(created) == 1
    assert created[0].stop_called is True
    assert created[0].thread_alive is False


def test_failed_check_stops_claim_heartbeat(cadence_data, monkeypatch):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    created: list[RecordingHeartbeat] = []

    def check(_db, _checked_monitor):
        raise RuntimeError("simulated check failure")

    def heartbeat_factory(*args, **kwargs):
        heartbeat = RecordingHeartbeat(*args, **kwargs)
        created.append(heartbeat)
        return heartbeat

    monkeypatch.setattr(
        scheduler_module,
        "ClaimHeartbeat",
        heartbeat_factory,
    )

    scheduler = make_db_scheduler(check, current_now)

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert len(created) == 1
    assert created[0].stop_called is True
    assert created[0].thread_alive is False

    stored = reload_monitor(monitor.id)
    assert _as_utc(stored.next_check_at) == PLANNED_NOW + timedelta(seconds=60)
    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None


def test_scheduler_shutdown_stops_active_claim_heartbeat(
    cadence_data, monkeypatch
):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    created: list[RecordingHeartbeat] = []
    check_started = Event()
    release_check = Event()
    stop_done = Event()

    def check(_db, _checked_monitor):
        check_started.set()
        assert release_check.wait(5.0) is True

    def heartbeat_factory(*args, **kwargs):
        heartbeat = RecordingHeartbeat(*args, **kwargs)
        created.append(heartbeat)
        return heartbeat

    monkeypatch.setattr(
        scheduler_module,
        "ClaimHeartbeat",
        heartbeat_factory,
    )

    scheduler = make_db_scheduler(check, current_now)
    stopper = None
    scheduler.start(run_immediately=False)

    try:
        assert scheduler.run_once() == [monitor.id]
        assert check_started.wait(5.0) is True

        def stop_scheduler():
            scheduler.stop()
            stop_done.set()

        stopper = Thread(target=stop_scheduler, daemon=True)
        stopper.start()
        release_check.set()

        assert stop_done.wait(5.0) is True
    finally:
        release_check.set()
        if stopper is not None:
            stopper.join(timeout=5.0)
        scheduler.stop()

    assert len(created) == 1
    assert created[0].stop_called is True
    assert created[0].thread_alive is False


def test_heartbeat_uses_session_independent_from_check_session(
    cadence_data, monkeypatch
):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    created: list[RecordingHeartbeat] = []
    sessions: list = []
    worker_sessions: list = []
    renewed_expiries: list = []

    def session_factory():
        session = TestSessionLocal()
        sessions.append(session)
        return session

    def check(db, checked_monitor):
        worker_sessions.append(db)
        created[0].renew_now()
        renewed_expiries.append(claim_expiry(checked_monitor.id))
        return None

    def heartbeat_factory(*args, **kwargs):
        heartbeat = RecordingHeartbeat(*args, **kwargs)
        created.append(heartbeat)
        return heartbeat

    monkeypatch.setattr(
        scheduler_module,
        "ClaimHeartbeat",
        heartbeat_factory,
    )

    scheduler = make_db_scheduler(
        check,
        current_now,
        session_factory=session_factory,
    )

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert len(created) == 1
    assert len(sessions) >= 2
    assert worker_sessions[0] in sessions
    assert any(session is not worker_sessions[0] for session in sessions)
    assert renewed_expiries == [PLANNED_NOW + timedelta(seconds=90)]


def test_slow_post_check_keeps_healthy_claim_from_expiring(
    cadence_data, monkeypatch
):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)
    current_now = [PLANNED_NOW]
    created: list[RecordingHeartbeat] = []

    def check(_db, _checked_monitor):
        return None

    def post_check(_db, checked_monitor, _result):
        current_now[0] = PLANNED_NOW + timedelta(seconds=2)
        assert wait_until(
            lambda: claim_expiry(checked_monitor.id)
            == PLANNED_NOW + timedelta(seconds=5),
            timeout=3.0,
        )
        current_now[0] = PLANNED_NOW + timedelta(seconds=4)

    def heartbeat_factory(*args, **kwargs):
        heartbeat = RecordingHeartbeat(*args, **kwargs)
        created.append(heartbeat)
        return heartbeat

    monkeypatch.setattr(
        scheduler_module,
        "ClaimHeartbeat",
        heartbeat_factory,
    )

    scheduler = make_db_scheduler(
        check,
        current_now,
        claim_lease_seconds=3.0,
        check_deadline_seconds=1.0,
        post_check_hook=post_check,
    )

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert claim_renewal_interval_seconds(3.0) == 1.0
    assert len(created) == 1
    stored = reload_monitor(monitor.id)
    assert _as_utc(stored.next_check_at) == PLANNED_NOW + timedelta(seconds=60)
    assert stored.check_claimed_at is None
    assert stored.claim_expires_at is None


def test_heartbeat_renewal_closes_resources_on_success(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]

    session_factory, sessions = tracked_session_factory()
    heartbeat = ClaimHeartbeat(
        session_factory,
        monitor.id,
        PLANNED_NOW,
        90.0,
        lambda: PLANNED_NOW,
        interval_seconds=30.0,
    )

    assert heartbeat.renew_now() is True
    assert heartbeat.lost is False
    assert claim_expiry(monitor.id) == PLANNED_NOW + timedelta(seconds=90)
    assert_heartbeat_resources_closed(sessions)


def test_heartbeat_operation_timeout_closes_resources(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]

    session_factory, sessions = tracked_session_factory()
    heartbeat = ClaimHeartbeat(
        session_factory,
        monitor.id,
        PLANNED_NOW,
        90.0,
        lambda: PLANNED_NOW + timedelta(seconds=1),
        interval_seconds=30.0,
        statement_timeout_seconds=0.2,
        lock_timeout_seconds=1.0,
        pool_timeout_seconds=0.5,
    )

    with test_engine.connect() as lock_connection:
        locked = lock_connection.execute(
            select(Monitor.id)
            .where(Monitor.id == monitor.id)
            .with_for_update()
        ).scalar_one()
        assert locked == monitor.id

        assert heartbeat.renew_now() is False

    assert heartbeat.lost is True
    assert claim_expiry(monitor.id) == PLANNED_NOW + timedelta(seconds=90)
    assert_heartbeat_resources_closed(sessions)


def test_heartbeat_stop_while_renewal_is_blocked_cleans_up(
    cadence_data,
):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]

    session_factory, sessions = tracked_session_factory()
    renewal_started = Event()

    def tracked_factory():
        renewal_started.set()
        return session_factory()

    heartbeat = ClaimHeartbeat(
        tracked_factory,
        monitor.id,
        PLANNED_NOW,
        90.0,
        lambda: PLANNED_NOW + timedelta(seconds=1),
        interval_seconds=0.01,
        statement_timeout_seconds=0.2,
        lock_timeout_seconds=1.0,
        pool_timeout_seconds=0.5,
    )

    with test_engine.connect() as lock_connection:
        locked = lock_connection.execute(
            select(Monitor.id)
            .where(Monitor.id == monitor.id)
            .with_for_update()
        ).scalar_one()
        assert locked == monitor.id

        heartbeat.start()
        assert renewal_started.wait(2.0) is True
        heartbeat.stop()

        assert heartbeat.thread_alive is False

    assert heartbeat.lost is True
    assert claim_expiry(monitor.id) == PLANNED_NOW + timedelta(seconds=90)
    assert_heartbeat_resources_closed(sessions)


def test_heartbeat_does_not_renew_after_ownership_loss(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]

    session_factory, sessions = tracked_session_factory()
    heartbeat = ClaimHeartbeat(
        session_factory,
        monitor.id,
        PLANNED_NOW,
        90.0,
        lambda: PLANNED_NOW + timedelta(seconds=1),
        interval_seconds=30.0,
    )
    heartbeat.mark_lost()

    assert heartbeat.renew_now() is False
    assert sessions == []
    assert claim_expiry(monitor.id) == PLANNED_NOW + timedelta(seconds=90)


def test_heartbeat_failure_closes_resources(cadence_data, monkeypatch):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]

    def fail_timeouts(_connection, _statement_timeout, _lock_timeout):
        raise SQLAlchemyError("simulated timeout setup failure")

    monkeypatch.setattr(
        scheduler_module,
        "_apply_heartbeat_timeouts",
        fail_timeouts,
    )

    session_factory, sessions = tracked_session_factory()
    heartbeat = ClaimHeartbeat(
        session_factory,
        monitor.id,
        PLANNED_NOW,
        90.0,
        lambda: PLANNED_NOW,
        interval_seconds=30.0,
    )

    assert heartbeat.renew_now() is False
    assert heartbeat.lost is True
    assert claim_expiry(monitor.id) == PLANNED_NOW + timedelta(seconds=90)
    assert_heartbeat_resources_closed(sessions)


def test_repeated_heartbeat_cycles_close_resources(cadence_data):
    _user, create_monitor, _monitor_ids = cadence_data
    monitor = create_monitor(interval=60, next_check_at=PLANNED_NOW)

    with TestSessionLocal() as db:
        assert claim_due_monitors(db, PLANNED_NOW, 10, 90) == [monitor.id]

    session_factory, sessions = tracked_session_factory()
    current_now = [PLANNED_NOW]

    def clock():
        current_now[0] += timedelta(seconds=1)
        return current_now[0]

    heartbeat = ClaimHeartbeat(
        session_factory,
        monitor.id,
        PLANNED_NOW,
        90.0,
        clock,
        interval_seconds=0.02,
        statement_timeout_seconds=1.0,
        lock_timeout_seconds=0.5,
        pool_timeout_seconds=0.5,
    )

    heartbeat.start()
    try:
        assert wait_until(lambda: len(sessions) >= 3, timeout=2.0) is True
    finally:
        heartbeat.stop()

    assert heartbeat.lost is False
    assert heartbeat.thread_alive is False
    assert len(sessions) >= 3
    assert_heartbeat_resources_closed(sessions)
