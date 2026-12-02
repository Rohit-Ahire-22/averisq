from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.core.config import settings
from app.main import app
from app.models.monitor import Monitor
from app.models.user import User
from app.services.incident_evaluator import evaluate_scheduler_check
from app.services.scheduler import (
    MonitorScheduler,
    get_due_monitor_ids,
    is_monitor_due,
    next_scheduled_check_at,
)


FIXED_NOW = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)


def create_user(db_session) -> User:
    user = User(
        id=uuid4(),
        email=f"user-{uuid4()}@example.com",
        password_hash="test_hash",
    )
    db_session.add(user)
    db_session.flush()
    return user


def create_monitor(
    db_session,
    user: User,
    *,
    interval: int = 60,
    status: str = "active",
    next_check_at: datetime | None = FIXED_NOW,
) -> Monitor:
    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name=f"Monitor {uuid4()}",
        url="https://example.com/",
        interval=interval,
        status=status,
        next_check_at=next_check_at,
    )
    db_session.add(monitor)
    db_session.flush()
    return monitor


class FakeResult:
    def __init__(self, scalar_value=None) -> None:
        self.scalar_value = scalar_value
        self.rowcount = 1

    def scalar(self):
        return self.scalar_value


class FakeSession:
    def __init__(self, index: int, monitors: dict[UUID, object]) -> None:
        self.index = index
        self.monitors = monitors
        self.closed = False
        self.rolled_back = False
        self.committed = False
        self.executed: list[object] = []

    def get(self, model, monitor_id):
        return self.monitors.get(monitor_id)

    def get_bind(self):
        return self

    def connect(self):
        return self

    def execute(self, statement, params=None, *, execution_options=None):
        self.executed.append(statement)
        return FakeResult(scalar_value=True)

    def scalar(self, statement, params=None, *, execution_options=None):
        return True

    def rollback(self) -> None:
        self.rolled_back = True

    def commit(self) -> None:
        self.committed = True

    def close(self) -> None:
        self.closed = True


class FakeSessionFactory:
    def __init__(self, monitors: dict[UUID, object]) -> None:
        self.monitors = monitors
        self.sessions: list[FakeSession] = []
        self._lock = threading.Lock()

    def __call__(self) -> FakeSession:
        with self._lock:
            session = FakeSession(len(self.sessions), self.monitors)
            self.sessions.append(session)
            return session


class FakeDueProvider:
    def __init__(self, monitor_ids: list[UUID]) -> None:
        self.monitor_ids = list(monitor_ids)
        self.calls = 0
        self.limits: list[int] = []
        self.leases: list[float] = []
        self._lock = threading.Lock()

    def __call__(
        self,
        db,
        now: datetime,
        limit: int,
        lease_seconds: float,
    ) -> list[UUID]:
        with self._lock:
            self.calls += 1
            self.limits.append(limit)
            self.leases.append(lease_seconds)
            return list(self.monitor_ids[:limit])


class FlakyDueProvider(FakeDueProvider):
    def __init__(self, monitor_ids: list[UUID], failures: int = 1) -> None:
        super().__init__(monitor_ids)
        self.failures = failures

    def __call__(
        self,
        db,
        now: datetime,
        limit: int,
        lease_seconds: float,
    ) -> list[UUID]:
        with self._lock:
            self.calls += 1
            current_call = self.calls

        if current_call <= self.failures:
            raise RuntimeError("simulated polling failure")

        return list(self.monitor_ids[:limit])


def make_scheduler(
    *,
    monitor_ids: list[UUID],
    check_function,
    max_concurrent_checks: int = 4,
    max_queued_checks: int = 8,
    poll_interval_seconds: float = 60.0,
) -> tuple[MonitorScheduler, FakeSessionFactory, FakeDueProvider]:
    monitors = {
        monitor_id: SimpleNamespace(
            id=monitor_id,
            status="active",
            interval=60,
            next_check_at=FIXED_NOW,
        )
        for monitor_id in monitor_ids
    }
    session_factory = FakeSessionFactory(monitors)
    due_provider = FakeDueProvider(monitor_ids)

    scheduler = MonitorScheduler(
        session_factory=session_factory,
        check_function=check_function,
        due_monitor_provider=due_provider,
        poll_interval_seconds=poll_interval_seconds,
        max_concurrent_checks=max_concurrent_checks,
        max_queued_checks=max_queued_checks,
        clock=lambda: FIXED_NOW,
    )

    return scheduler, session_factory, due_provider


def test_scheduler_rejects_lease_that_does_not_exceed_deadline():
    with pytest.raises(
        ValueError,
        match="claim_lease_seconds must exceed check_deadline_seconds",
    ):
        MonitorScheduler(
            check_deadline_seconds=30.0,
            claim_lease_seconds=30.0,
            due_monitor_provider=FakeDueProvider([]),
        )


# ---------------------------------------------------------------------------
# Durable schedule selection
# ---------------------------------------------------------------------------

def test_monitor_without_schedule_is_due(db_session):
    user = create_user(db_session)
    monitor = create_monitor(db_session, user, next_check_at=None)

    assert get_due_monitor_ids(db_session, FIXED_NOW) == [monitor.id]


def test_monitor_becomes_due_at_planned_time(db_session):
    user = create_user(db_session)
    monitor = create_monitor(
        db_session,
        user,
        next_check_at=FIXED_NOW - timedelta(seconds=60),
    )

    assert get_due_monitor_ids(db_session, FIXED_NOW) == [monitor.id]


def test_monitor_before_planned_time_is_not_due(db_session):
    user = create_user(db_session)
    create_monitor(
        db_session,
        user,
        next_check_at=FIXED_NOW + timedelta(seconds=1),
    )

    assert get_due_monitor_ids(db_session, FIXED_NOW) == []


def test_monitor_is_due_exactly_at_next_check_time(db_session):
    user = create_user(db_session)
    monitor = create_monitor(db_session, user, next_check_at=FIXED_NOW)

    assert get_due_monitor_ids(db_session, FIXED_NOW) == [monitor.id]


def test_each_monitor_interval_is_respected_by_its_schedule(db_session):
    user = create_user(db_session)

    short_interval_monitor = create_monitor(
        db_session,
        user,
        interval=60,
        next_check_at=FIXED_NOW - timedelta(seconds=1),
    )
    long_interval_monitor = create_monitor(
        db_session,
        user,
        interval=120,
        next_check_at=FIXED_NOW + timedelta(seconds=30),
    )

    assert get_due_monitor_ids(db_session, FIXED_NOW) == [
        short_interval_monitor.id
    ]
    assert long_interval_monitor.id not in get_due_monitor_ids(
        db_session,
        FIXED_NOW,
    )


def test_inactive_monitor_is_not_due(db_session):
    user = create_user(db_session)

    active_monitor = create_monitor(db_session, user)
    inactive_monitor = create_monitor(db_session, user, status="paused")

    due_ids = get_due_monitor_ids(db_session, FIXED_NOW)

    assert due_ids == [active_monitor.id]
    assert inactive_monitor.id not in due_ids


def test_due_selection_is_bounded(db_session):
    user = create_user(db_session)
    monitors = [
        create_monitor(db_session, user) for _ in range(4)
    ]

    due_ids = get_due_monitor_ids(db_session, FIXED_NOW, limit=2)

    assert len(due_ids) == 2
    assert set(due_ids).issubset({monitor.id for monitor in monitors})


def test_is_monitor_due_handles_naive_timestamps():
    planned = datetime(2026, 1, 1, 11, 59, 0)
    now = datetime(2026, 1, 1, 12, 0, 0)

    assert is_monitor_due(planned, now) is True
    assert is_monitor_due(now + timedelta(seconds=60), now) is False
    assert is_monitor_due(None, now) is True


def test_next_scheduled_slot_is_anchored_to_planned_time():
    planned = FIXED_NOW

    assert next_scheduled_check_at(planned, 60, planned) == planned + timedelta(
        seconds=60
    )
    assert next_scheduled_check_at(
        planned,
        60,
        planned + timedelta(seconds=50),
    ) == planned + timedelta(seconds=60)


def test_missed_slots_are_skipped_without_catch_up_bursts():
    planned = FIXED_NOW

    assert next_scheduled_check_at(
        planned,
        60,
        planned + timedelta(seconds=130),
    ) == planned + timedelta(seconds=180)

    assert next_scheduled_check_at(
        planned,
        60,
        planned + timedelta(seconds=3600),
    ) == planned + timedelta(seconds=3660)


# ---------------------------------------------------------------------------
# Scheduler scheduling and concurrency
# ---------------------------------------------------------------------------

def test_multiple_monitors_are_scheduled():
    monitor_ids = [uuid4() for _ in range(3)]
    calls: list[UUID] = []
    check_sessions: list[FakeSession] = []
    lock = threading.Lock()

    def check(db, monitor):
        with lock:
            calls.append(monitor.id)
            check_sessions.append(db)

    scheduler, session_factory, provider = make_scheduler(
        monitor_ids=monitor_ids,
        check_function=check,
    )

    scheduler.start(run_immediately=False)

    try:
        scheduled = scheduler.run_once()

        assert set(scheduled) == set(monitor_ids)
        assert scheduler.wait_for_idle(2.0) is True
        assert set(calls) == set(monitor_ids)
        assert provider.calls == 1
        assert len({id(session) for session in check_sessions}) == 3
        assert all(session.closed for session in session_factory.sessions)
    finally:
        scheduler.stop()


def test_concurrency_limit_is_respected():
    monitor_ids = [uuid4() for _ in range(5)]
    condition = threading.Condition()
    release = threading.Event()
    active = 0
    max_active = 0

    def check(db, monitor):
        nonlocal active, max_active

        with condition:
            active += 1
            max_active = max(max_active, active)
            condition.notify_all()

        release.wait(5.0)

        with condition:
            active -= 1
            condition.notify_all()

    scheduler, _session_factory, _provider = make_scheduler(
        monitor_ids=monitor_ids,
        check_function=check,
        max_concurrent_checks=2,
    )

    scheduler.start(run_immediately=False)

    try:
        scheduled = scheduler.run_once()

        assert set(scheduled) == set(monitor_ids)

        with condition:
            assert condition.wait_for(lambda: active == 2, timeout=2.0)
            assert max_active == 2

        assert len(scheduler.in_flight_monitor_ids) == 5

        release.set()

        assert scheduler.wait_for_idle(5.0) is True
        assert max_active == 2
    finally:
        release.set()
        scheduler.stop()


def test_scheduler_never_claims_more_than_available_capacity():
    monitor_ids = [uuid4() for _ in range(10)]
    release = threading.Event()
    started = threading.Event()
    lock = threading.Lock()
    active = 0

    def check(db, monitor):
        nonlocal active
        with lock:
            active += 1
            started.set()
        release.wait(5.0)
        with lock:
            active -= 1

    scheduler, _session_factory, provider = make_scheduler(
        monitor_ids=monitor_ids,
        check_function=check,
        max_concurrent_checks=1,
        max_queued_checks=1,
    )

    scheduler.start(run_immediately=False)

    try:
        scheduled = scheduler.run_once()

        assert len(scheduled) == 2
        assert provider.limits == [2]
        assert started.wait(2.0) is True
    finally:
        release.set()
        scheduler.stop()


def test_same_monitor_is_not_scheduled_twice_while_in_flight():
    monitor_id = uuid4()
    started = threading.Event()
    release = threading.Event()
    calls: list[UUID] = []
    lock = threading.Lock()

    def check(db, monitor):
        with lock:
            calls.append(monitor.id)

        started.set()
        release.wait(5.0)

    scheduler, _session_factory, _provider = make_scheduler(
        monitor_ids=[monitor_id],
        check_function=check,
    )

    scheduler.start(run_immediately=False)

    try:
        first = scheduler.run_once()

        assert first == [monitor_id]
        assert started.wait(2.0) is True

        second = scheduler.run_once()

        assert second == []
        assert calls == [monitor_id]
        assert scheduler.in_flight_monitor_ids == {monitor_id}

        release.set()

        assert scheduler.wait_for_idle(5.0) is True
    finally:
        release.set()
        scheduler.stop()


def test_advisory_lock_failure_releases_claim_for_retry(monkeypatch):
    monitor_id = uuid4()
    calls: list[UUID] = []
    released: list[tuple[UUID, datetime]] = []

    class AdvisoryLockFailureSession(FakeSession):
        def execute(self, statement, params=None, *, execution_options=None):
            self.executed.append(statement)
            return FakeResult(scalar_value=False)

    class AdvisoryLockFailureSessionFactory(FakeSessionFactory):
        def __call__(self) -> FakeSession:
            with self._lock:
                session = AdvisoryLockFailureSession(
                    len(self.sessions),
                    self.monitors,
                )
                self.sessions.append(session)
                return session

    monitors = {
        monitor_id: SimpleNamespace(
            id=monitor_id,
            status="active",
            interval=60,
            next_check_at=FIXED_NOW,
        )
    }
    session_factory = AdvisoryLockFailureSessionFactory(monitors)

    def release_recorder(db, claimed_monitor_id, claimed_at):
        released.append((claimed_monitor_id, claimed_at))

    monkeypatch.setattr(
        "app.services.scheduler.release_monitor_claim",
        release_recorder,
    )

    def check(db, monitor):
        calls.append(monitor.id)

    scheduler = MonitorScheduler(
        session_factory=session_factory,
        check_function=check,
        due_monitor_provider=FakeDueProvider([monitor_id]),
        poll_interval_seconds=60.0,
        clock=lambda: FIXED_NOW,
    )

    scheduler.start(run_immediately=False)

    try:
        assert scheduler.run_once() == [monitor_id]
        assert scheduler.wait_for_idle(2.0) is True
        assert calls == []
        assert released == [(monitor_id, FIXED_NOW)]
    finally:
        scheduler.stop()


def test_failed_check_is_released_from_in_flight():
    monitor_id = uuid4()
    calls: list[UUID] = []
    check_sessions: list[FakeSession] = []
    lock = threading.Lock()

    def check(db, monitor):
        with lock:
            calls.append(monitor.id)
            check_sessions.append(db)

        raise RuntimeError("simulated check failure")

    scheduler, _session_factory, _provider = make_scheduler(
        monitor_ids=[monitor_id],
        check_function=check,
    )

    scheduler.start(run_immediately=False)

    try:
        assert scheduler.run_once() == [monitor_id]
        assert scheduler.wait_for_idle(2.0) is True
        assert scheduler.in_flight_monitor_ids == set()

        assert scheduler.run_once() == [monitor_id]
        assert scheduler.wait_for_idle(2.0) is True
        assert len(calls) == 2

        assert len(check_sessions) == 2
        assert all(session.rolled_back for session in check_sessions)
        assert all(session.closed for session in check_sessions)
    finally:
        scheduler.stop()


def test_scheduler_loop_continues_after_a_check_failure():
    monitor_id = uuid4()
    first_failure = threading.Event()
    second_attempt = threading.Event()
    attempts = 0
    lock = threading.Lock()

    def check(db, monitor):
        nonlocal attempts

        with lock:
            attempts += 1
            current_attempt = attempts

        if current_attempt == 1:
            first_failure.set()
            raise RuntimeError("simulated check failure")

        second_attempt.set()

    scheduler, _session_factory, _provider = make_scheduler(
        monitor_ids=[monitor_id],
        check_function=check,
        poll_interval_seconds=0.01,
    )

    scheduler.start()

    try:
        assert first_failure.wait(2.0) is True
        assert second_attempt.wait(2.0) is True
        assert scheduler.is_running is True
    finally:
        scheduler.stop()


def test_scheduler_loop_continues_after_a_polling_failure():
    monitor_id = uuid4()
    checked = threading.Event()

    def check(db, monitor):
        checked.set()

    session_factory = FakeSessionFactory(
        {
            monitor_id: SimpleNamespace(
                id=monitor_id,
                status="active",
                interval=60,
                next_check_at=FIXED_NOW,
            )
        }
    )
    due_provider = FlakyDueProvider([monitor_id], failures=1)

    scheduler = MonitorScheduler(
        session_factory=session_factory,
        check_function=check,
        due_monitor_provider=due_provider,
        poll_interval_seconds=0.01,
        clock=lambda: FIXED_NOW,
    )

    scheduler.start()

    try:
        assert checked.wait(2.0) is True
        assert due_provider.calls >= 2
        assert scheduler.is_running is True
    finally:
        scheduler.stop()


# ---------------------------------------------------------------------------
# Shutdown
# ---------------------------------------------------------------------------

def test_scheduler_stops_and_schedules_nothing_after_shutdown():
    monitor_id = uuid4()
    calls: list[UUID] = []

    def check(db, monitor):
        calls.append(monitor.id)

    scheduler, _session_factory, provider = make_scheduler(
        monitor_ids=[monitor_id],
        check_function=check,
    )

    scheduler.start(run_immediately=False)
    assert scheduler.is_running is True

    scheduler.stop()

    assert scheduler.is_running is False
    assert scheduler.run_once() == []
    assert provider.calls == 0
    assert calls == []

    scheduler.stop()


def test_stop_waits_for_an_in_flight_check_to_finish():
    monitor_id = uuid4()
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def check(db, monitor):
        started.set()
        release.wait(5.0)
        finished.set()

    scheduler, _session_factory, _provider = make_scheduler(
        monitor_ids=[monitor_id],
        check_function=check,
    )

    scheduler.start(run_immediately=False)
    stopper: threading.Thread | None = None

    try:
        assert scheduler.run_once() == [monitor_id]
        assert started.wait(2.0) is True

        stopper = threading.Thread(target=scheduler.stop)
        stopper.start()

        assert scheduler._stop_event.wait(1.0) is True
        assert stopper.is_alive() is True
        assert finished.is_set() is False

        release.set()
        stopper.join(2.0)

        assert stopper.is_alive() is False
        assert finished.is_set() is True
        assert scheduler.is_running is False
    finally:
        release.set()

        if stopper is not None:
            stopper.join(5.0)

        scheduler.stop()


# ---------------------------------------------------------------------------
# Application lifecycle
# ---------------------------------------------------------------------------

class FakeLifecycleScheduler:
    def __init__(self) -> None:
        self.started = False
        self.stopped = False

    def start(self) -> None:
        self.started = True

    def stop(self) -> None:
        self.stopped = True


def test_application_lifespan_starts_and_stops_scheduler(monkeypatch):
    fake_scheduler = FakeLifecycleScheduler()

    monkeypatch.setattr(
        main_module,
        "create_scheduler",
        lambda: fake_scheduler,
    )
    monkeypatch.setattr(settings, "monitor_scheduler_enabled", True)

    with TestClient(app) as test_client:
        assert fake_scheduler.started is True
        assert test_client.app.state.scheduler is fake_scheduler

    assert fake_scheduler.stopped is True
    assert app.state.scheduler is None


def test_application_lifespan_skips_scheduler_when_disabled(monkeypatch):
    monkeypatch.setattr(settings, "monitor_scheduler_enabled", False)
    monkeypatch.setattr(
        main_module,
        "create_scheduler",
        lambda: pytest.fail("scheduler should not be created"),
    )

    with TestClient(app) as test_client:
        assert test_client.app.state.scheduler is None

    assert app.state.scheduler is None


def test_post_check_hook_receives_completed_result():
    monitor_id = uuid4()
    monitor = SimpleNamespace(
        id=monitor_id,
        status="active",
        interval=60,
        next_check_at=FIXED_NOW,
    )
    result = SimpleNamespace(id=uuid4())
    session_factory = FakeSessionFactory({monitor_id: monitor})
    calls = []

    def check_function(db, checked_monitor):
        return result

    def post_check_hook(db, checked_monitor, checked_result):
        calls.append((db, checked_monitor, checked_result))

    scheduler = MonitorScheduler(
        session_factory=session_factory,
        check_function=check_function,
        post_check_hook=post_check_hook,
        due_monitor_provider=FakeDueProvider([monitor_id]),
        poll_interval_seconds=0.01,
        max_concurrent_checks=1,
    )

    scheduler.start()
    try:
        assert scheduler.wait_for_idle(timeout=5.0) is True
    finally:
        scheduler.stop()

    assert len(calls) == 1
    assert calls[0][1] is monitor
    assert calls[0][2] is result
    assert not any(session.rolled_back for session in session_factory.sessions)


def test_post_check_hook_failure_rolls_back_only_after_result_commit():
    monitor_id = uuid4()
    monitor = SimpleNamespace(
        id=monitor_id,
        status="active",
        interval=60,
        next_check_at=FIXED_NOW,
    )
    session_factory = FakeSessionFactory({monitor_id: monitor})

    def check_function(db, checked_monitor):
        return SimpleNamespace(id=uuid4())

    def post_check_hook(db, checked_monitor, checked_result):
        raise RuntimeError("evaluation failed")

    scheduler = MonitorScheduler(
        session_factory=session_factory,
        check_function=check_function,
        post_check_hook=post_check_hook,
        due_monitor_provider=FakeDueProvider([monitor_id]),
        poll_interval_seconds=0.01,
        max_concurrent_checks=1,
    )

    scheduler.start()
    try:
        assert scheduler.wait_for_idle(timeout=5.0) is True
    finally:
        scheduler.stop()

    assert any(session.rolled_back for session in session_factory.sessions)
    assert all(session.closed for session in session_factory.sessions)


def test_application_scheduler_leaves_post_check_processing_to_durable_worker():
    scheduler = main_module.create_scheduler()

    assert scheduler._post_check_hook is main_module._durable_queue_owns_post_check
    assert scheduler._post_check_hook is not evaluate_scheduler_check
    assert scheduler._post_check_hook(None, None, None) is None
