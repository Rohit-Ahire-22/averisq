import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

import app.main as main_module
from app.core.config import settings
from app.main import app
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.notification import NotificationEvent
from app.models.result_processing import MonitorResultProcessing
from app.models.user import User
from app.services import incident_evaluator, monitoring, result_processing
from tests.test_database import TestSessionLocal


NOW = datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc)


def _process(**overrides):
    options = {
        "batch_size": 10,
        "stale_timeout_seconds": 120,
        "retry_base_seconds": 2,
        "retry_max_seconds": 60,
        "now": NOW,
    }
    options.update(overrides)
    return result_processing.process_available_result_processing(
        TestSessionLocal, **options
    )


def _seed_monitor(db, *, email=None):
    user = User(
        id=uuid4(),
        email=email or f"rp-{uuid4()}@example.com",
        password_hash="test_hash",
    )
    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name="Post-check Monitor",
        url="https://example.com/health",
        interval=60,
        status="active",
        failure_threshold=1,
        recovery_threshold=1,
    )
    db.add(user)
    db.flush()
    db.add(monitor)
    db.flush()
    return user, monitor


def _seed_result(
    db,
    monitor,
    *,
    max_attempts=3,
    attempt_count=0,
    checked_at=None,
    status="PENDING",
    updated_at=None,
):
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor.id,
        status_code=500,
        response_time_ms=100,
        is_success=False,
        error_message="HTTP 500",
        checked_at=checked_at or NOW,
    )
    work_kwargs = {}
    if updated_at is not None:
        work_kwargs["updated_at"] = updated_at
    work = MonitorResultProcessing(
        result_id=result.id,
        monitor_id=monitor.id,
        status=status,
        attempt_count=attempt_count,
        max_attempts=max_attempts,
        next_attempt_at=NOW,
        **work_kwargs,
    )
    db.add(result)
    db.flush()
    db.add(work)
    db.flush()
    return result.id, monitor.id


def _cleanup(user_ids):
    db = TestSessionLocal()
    try:
        for user_id in user_ids:
            user = db.get(User, user_id)
            if user is not None:
                db.delete(user)
        db.commit()
    finally:
        db.close()


def _work(result_id):
    db = TestSessionLocal()
    try:
        row = db.get(MonitorResultProcessing, result_id)
        if row is None:
            return None
        return (
            row.status,
            row.attempt_count,
            row.next_attempt_at,
            row.completed_at,
            row.last_error,
        )
    finally:
        db.close()


def _counts(monitor_id):
    db = TestSessionLocal()
    try:
        incidents = db.scalar(
            select(func.count())
            .select_from(Incident)
            .where(Incident.monitor_id == monitor_id)
        )
        events = db.scalar(
            select(func.count())
            .select_from(NotificationEvent)
            .where(NotificationEvent.monitor_id == monitor_id)
        )
        return incidents, events
    finally:
        db.close()


def _fail_for(result_id, error=None):
    original = incident_evaluator.evaluate_completed_check

    def fail(db, monitor_id, evaluated_result_id, **kwargs):
        if evaluated_result_id == result_id:
            raise error or RuntimeError("post-check downstream failure")
        return original(db, monitor_id, evaluated_result_id, **kwargs)

    return fail, original


def test_result_and_durable_work_are_added_before_single_commit(monkeypatch):
    class RecordingSession:
        def __init__(self):
            self.added = []
            self.commits = 0

        def add(self, obj):
            self.added.append(obj)

        def commit(self):
            self.commits += 1

        def refresh(self, obj):
            pass

        def rollback(self):
            pass

    def resolver(hostname, port):
        return ["93.184.216.34"]

    def handler(request):
        return httpx.Response(200, stream=httpx.ByteStream(b"ok"))

    monkeypatch.setattr(monitoring, "publish_monitor_check_event", lambda *a, **k: True)
    session = RecordingSession()
    monitor = Monitor(
        id=uuid4(),
        user_id=uuid4(),
        name="Atomic Monitor",
        url="https://example.com/health",
        interval=60,
        status="active",
    )

    monitoring.check_monitor(
        session,
        monitor,
        resolver=resolver,
        transport=httpx.MockTransport(handler),
    )

    kinds = [type(obj) for obj in session.added]
    assert MonitorResult in kinds
    assert MonitorResultProcessing in kinds
    assert session.commits == 1


def test_process_failure_after_result_persistence_leaves_retryable_work(monkeypatch):
    db = TestSessionLocal()
    try:
        user, monitor = _seed_monitor(db)
        result_id, monitor_id = _seed_result(db, monitor)
        user_id = user.id
        db.commit()
    finally:
        db.close()

    try:
        failing, _ = _fail_for(result_id)
        monkeypatch.setattr(incident_evaluator, "evaluate_completed_check", failing)

        assert _process() == ["retry_scheduled"]

        persisted = _work(result_id)
        assert persisted is not None
        assert persisted[0] == "PENDING"
        assert persisted[1] == 1
        assert persisted[2] > NOW
        assert persisted[3] is None
        # Operational details are intentionally not persisted; only the
        # exception class is retained for retry diagnostics.
        assert persisted[4] == "RuntimeError: post-check processing failed"
        assert _counts(monitor_id) == (0, 0)

        # The committed result is still available for a later retry.
        check = TestSessionLocal()
        try:
            assert check.get(MonitorResult, result_id) is not None
        finally:
            check.close()
    finally:
        _cleanup([user_id])


def test_downstream_db_failure_is_retried_without_another_check(monkeypatch):
    db = TestSessionLocal()
    try:
        user, monitor = _seed_monitor(db)
        result_id, monitor_id = _seed_result(db, monitor)
        user_id = user.id
        db.commit()
    finally:
        db.close()

    try:
        database_error = OperationalError("SELECT 1", None, Exception("db down"))
        failing, original = _fail_for(result_id, error=database_error)
        monkeypatch.setattr(incident_evaluator, "evaluate_completed_check", failing)

        assert _process() == ["retry_scheduled"]
        monkeypatch.setattr(incident_evaluator, "evaluate_completed_check", original)
        assert _process(now=NOW + timedelta(seconds=10)) == ["completed"]

        status, attempts, _, completed_at, _ = _work(result_id)
        assert status == "COMPLETED"
        assert attempts == 2
        assert completed_at is not None
        assert _counts(monitor_id) == (1, 1)
    finally:
        _cleanup([user_id])


def test_repeated_processing_is_idempotent():
    db = TestSessionLocal()
    try:
        user, monitor = _seed_monitor(db)
        result_id, monitor_id = _seed_result(db, monitor)
        user_id = user.id
        db.commit()
    finally:
        db.close()

    try:
        assert _process() == ["completed"]
        assert _process(now=NOW + timedelta(days=1)) == []
        assert _counts(monitor_id) == (1, 1)

        direct = TestSessionLocal()
        try:
            incident_evaluator.evaluate_completed_check(direct, monitor_id, result_id)
            direct.commit()
        finally:
            direct.close()

        assert _counts(monitor_id) == (1, 1)
        assert _work(result_id)[0] == "COMPLETED"
    finally:
        _cleanup([user_id])


def test_bounded_retries_prevent_a_poison_result_from_blocking_unrelated_work(
    monkeypatch,
):
    db = TestSessionLocal()
    try:
        user_a, monitor_a = _seed_monitor(db, email="poison@example.com")
        user_b, monitor_b = _seed_monitor(db, email="healthy@example.com")
        poisoned_id, monitor_a_id = _seed_result(db, monitor_a, max_attempts=2)
        healthy_id, monitor_b_id = _seed_result(db, monitor_b, max_attempts=2)
        user_ids = [user_a.id, user_b.id]
        db.commit()
    finally:
        db.close()

    try:
        failing, _ = _fail_for(poisoned_id)
        monkeypatch.setattr(incident_evaluator, "evaluate_completed_check", failing)

        assert set(_process()) == {"retry_scheduled", "completed"}
        assert set(_process(now=NOW + timedelta(seconds=10))) == {
            "permanent_failed"
        }

        assert _work(poisoned_id)[0] == "FAILED"
        assert _work(healthy_id)[0] == "COMPLETED"
        assert _counts(monitor_a_id) == (0, 0)
        assert _counts(monitor_b_id) == (1, 1)
    finally:
        _cleanup(user_ids)


def test_stale_processing_claim_is_reclaimed_without_new_check():
    db = TestSessionLocal()
    try:
        user, monitor = _seed_monitor(db)
        result_id, monitor_id = _seed_result(
            db,
            monitor,
            status="PROCESSING",
            checked_at=NOW - timedelta(minutes=10),
            updated_at=NOW - timedelta(minutes=10),
        )
        user_id = user.id
        db.commit()
    finally:
        db.close()

    try:
        assert _process() == ["completed"]
        assert _work(result_id)[0] == "COMPLETED"
        assert _counts(monitor_id) == (1, 1)
    finally:
        _cleanup([user_id])


def test_stale_processing_with_consumed_attempt_is_recovered_and_evaluated():
    db = TestSessionLocal()
    try:
        user, monitor = _seed_monitor(db)
        result_id, monitor_id = _seed_result(
            db,
            monitor,
            status="PROCESSING",
            attempt_count=1,
            max_attempts=3,
            checked_at=NOW - timedelta(minutes=10),
            updated_at=NOW - timedelta(minutes=10),
        )
        user_id = user.id
        db.commit()
    finally:
        db.close()

    try:
        assert _process() == ["completed"]
        status, attempts, _, completed_at, _ = _work(result_id)
        assert status == "COMPLETED"
        assert attempts == 2
        assert completed_at is not None
        assert _counts(monitor_id) == (1, 1)
    finally:
        _cleanup([user_id])


def test_stale_processing_at_attempt_limit_is_terminal_without_downstream_effects(
    monkeypatch,
):
    db = TestSessionLocal()
    try:
        user, monitor = _seed_monitor(db)
        result_id, monitor_id = _seed_result(
            db,
            monitor,
            status="PROCESSING",
            attempt_count=3,
            max_attempts=3,
            checked_at=NOW - timedelta(minutes=10),
            updated_at=NOW - timedelta(minutes=10),
        )
        user_id = user.id
        db.commit()
    finally:
        db.close()

    try:
        monkeypatch.setattr(
            incident_evaluator,
            "evaluate_completed_check",
            lambda *args, **kwargs: pytest.fail(
                "exhausted work must not be evaluated again"
            ),
        )

        assert _process() == []
        status, attempts, _, completed_at, last_error = _work(result_id)
        assert status == "FAILED"
        assert attempts == 3
        assert completed_at is not None
        assert last_error == "Post-check processing attempts exhausted"
        assert _counts(monitor_id) == (0, 0)
    finally:
        _cleanup([user_id])


def test_result_processing_worker_start_is_idempotent_and_stop_awaits_run(
    monkeypatch,
):
    entered = threading.Event()
    release = threading.Event()
    calls = []

    def blocking_process(*args, **kwargs):
        calls.append(1)
        entered.set()
        release.wait(5)
        return []

    monkeypatch.setattr(
        result_processing,
        "process_available_result_processing",
        blocking_process,
    )
    worker = result_processing.ResultProcessingWorker(
        TestSessionLocal,
        poll_interval_seconds=0.01,
        batch_size=1,
        stale_timeout_seconds=60,
        retry_base_seconds=1,
        retry_max_seconds=2,
        notification_provider="dry-run",
        notification_max_attempts=3,
    )
    stopper = None

    try:
        worker.start()
        assert entered.wait(5)
        worker.start()
        assert len(calls) == 1

        stopper = threading.Thread(target=worker.stop)
        stopper.start()
        stopper.join(timeout=0.2)
        assert stopper.is_alive() is True

        release.set()
        stopper.join(timeout=5)
        assert stopper.is_alive() is False
        assert worker.is_running is False
    finally:
        release.set()
        if stopper is not None:
            stopper.join(timeout=5)
        worker.stop()


class FakeLifecycleResultWorker:
    def __init__(self) -> None:
        self.start_calls = 0
        self.stop_calls = 0
        self.started = False

    def start(self) -> None:
        self.start_calls += 1
        self.started = True

    def stop(self) -> None:
        self.stop_calls += 1
        self.started = False


def _disable_other_background_workers(monkeypatch) -> None:
    monkeypatch.setattr(settings, "monitor_scheduler_enabled", False)
    monkeypatch.setattr(settings, "notification_worker_enabled", False)
    monkeypatch.setattr(settings, "retention_enabled", False)


def test_application_lifespan_starts_and_stops_result_processing_worker(monkeypatch):
    fake_worker = FakeLifecycleResultWorker()
    _disable_other_background_workers(monkeypatch)
    monkeypatch.setattr(settings, "monitor_post_check_worker_enabled", True)
    monkeypatch.setattr(
        main_module,
        "create_result_processing_worker",
        lambda: fake_worker,
    )

    with TestClient(app) as test_client:
        assert fake_worker.started is True
        assert fake_worker.start_calls == 1
        assert test_client.app.state.result_processing_worker is fake_worker

    assert fake_worker.started is False
    assert fake_worker.stop_calls == 1
    assert app.state.result_processing_worker is None


def test_application_lifespan_skips_result_processing_worker_when_disabled(
    monkeypatch,
):
    _disable_other_background_workers(monkeypatch)
    monkeypatch.setattr(settings, "monitor_post_check_worker_enabled", False)
    monkeypatch.setattr(
        main_module,
        "create_result_processing_worker",
        lambda: pytest.fail("result processing worker should not be created"),
    )

    with TestClient(app) as test_client:
        assert test_client.app.state.result_processing_worker is None

    assert app.state.result_processing_worker is None


def test_repeated_application_lifespans_create_one_worker_and_stop_each(
    monkeypatch,
):
    workers: list[FakeLifecycleResultWorker] = []
    _disable_other_background_workers(monkeypatch)
    monkeypatch.setattr(settings, "monitor_post_check_worker_enabled", True)

    def create_worker():
        worker = FakeLifecycleResultWorker()
        workers.append(worker)
        return worker

    monkeypatch.setattr(
        main_module,
        "create_result_processing_worker",
        create_worker,
    )

    with TestClient(app) as first_client:
        assert first_client.app.state.result_processing_worker is workers[0]

    with TestClient(app) as second_client:
        assert second_client.app.state.result_processing_worker is workers[1]

    assert len(workers) == 2
    assert workers[0] is not workers[1]
    assert [worker.start_calls for worker in workers] == [1, 1]
    assert [worker.stop_calls for worker in workers] == [1, 1]


def test_create_result_processing_worker_uses_configured_settings(monkeypatch):
    captured: dict = {}

    class FakeWorkerConstructor:
        def __init__(self, **kwargs):
            captured.update(kwargs)

    monkeypatch.setattr(main_module, "ResultProcessingWorker", FakeWorkerConstructor)
    monkeypatch.setattr(
        settings, "monitor_post_check_poll_interval_seconds", 1.5
    )
    monkeypatch.setattr(settings, "monitor_post_check_batch_size", 7)
    monkeypatch.setattr(
        settings, "monitor_post_check_processing_timeout_seconds", 42.0
    )
    monkeypatch.setattr(
        settings, "monitor_post_check_retry_base_seconds", 3.0
    )
    monkeypatch.setattr(
        settings, "monitor_post_check_retry_max_seconds", 30.0
    )
    monkeypatch.setattr(settings, "notification_provider", "email")
    monkeypatch.setattr(settings, "notification_max_attempts", 4)

    main_module.create_result_processing_worker()

    assert captured == {
        "session_factory": main_module.SessionLocal,
        "poll_interval_seconds": 1.5,
        "batch_size": 7,
        "stale_timeout_seconds": 42.0,
        "retry_base_seconds": 3.0,
        "retry_max_seconds": 30.0,
        "notification_provider": "email",
        "notification_max_attempts": 4,
    }


def test_configured_worker_processes_committed_pending_work(monkeypatch):
    db = TestSessionLocal()
    try:
        user, monitor = _seed_monitor(db)
        result_id, monitor_id = _seed_result(db, monitor)
        user_id = user.id
        db.commit()
    finally:
        db.close()

    try:
        monkeypatch.setattr(main_module, "SessionLocal", TestSessionLocal)
        worker = main_module.create_result_processing_worker()

        assert worker.run_once() == ["completed"]
        assert _work(result_id)[0] == "COMPLETED"
        assert _counts(monitor_id) == (1, 1)
    finally:
        _cleanup([user_id])


def test_scheduler_hook_and_durable_worker_do_not_duplicate_downstream_effects(
    monkeypatch,
):
    db = TestSessionLocal()
    try:
        user, monitor = _seed_monitor(db)
        result_id, monitor_id = _seed_result(db, monitor)
        user_id = user.id
        db.commit()
    finally:
        db.close()

    published: list[str] = []
    monkeypatch.setattr(
        incident_evaluator,
        "publish_incident_event",
        lambda *args, **kwargs: published.append("incident"),
    )
    monkeypatch.setattr(
        incident_evaluator,
        "publish_monitor_health_event",
        lambda *args, **kwargs: published.append("health"),
    )
    monkeypatch.setattr(
        incident_evaluator,
        "publish_notification_event",
        lambda *args, **kwargs: published.append("notification"),
    )

    try:
        monkeypatch.setattr(main_module, "SessionLocal", TestSessionLocal)
        scheduler = main_module.create_scheduler()
        scheduler._post_check_hook(None, None, None)

        worker = main_module.create_result_processing_worker()
        assert worker.run_once() == ["completed"]
        assert sorted(published) == ["health", "incident", "notification"]

        assert worker.run_once() == []
        assert sorted(published) == ["health", "incident", "notification"]
        assert _work(result_id)[0] == "COMPLETED"
        assert _counts(monitor_id) == (1, 1)
    finally:
        _cleanup([user_id])


def test_worker_stop_reports_timeout_when_thread_remains_alive(monkeypatch, caplog):
    import logging
    import threading

    started = threading.Event()
    release = threading.Event()

    worker = result_processing.ResultProcessingWorker(
        TestSessionLocal,
        poll_interval_seconds=0.01,
        batch_size=1,
        stale_timeout_seconds=30.0,
        retry_base_seconds=1.0,
        retry_max_seconds=10.0,
        notification_provider="dry-run",
        notification_max_attempts=3,
    )

    def blocking_run_once() -> list[str]:
        started.set()
        release.wait(timeout=5.0)
        return []

    monkeypatch.setattr(worker, "run_once", blocking_run_once)

    worker.start()
    try:
        assert started.wait(timeout=2.0)
        with caplog.at_level(logging.WARNING):
            stopped = worker.stop(timeout_seconds=0.05)

        assert stopped is False
        assert worker.is_running is True
        assert "did not stop within" in caplog.text
    finally:
        release.set()
        assert worker.stop(timeout_seconds=2.0) is True
        assert worker.is_running is False


def test_lifespan_logs_warning_when_worker_stop_times_out(monkeypatch, capsys):
    class TimedOutWorker:
        def start(self) -> None:
            return None

        def stop(self) -> bool:
            return False

    monkeypatch.setattr(main_module.settings, "monitor_scheduler_enabled", False)
    monkeypatch.setattr(
        main_module.settings, "monitor_post_check_worker_enabled", True
    )
    monkeypatch.setattr(main_module.settings, "notification_worker_enabled", False)
    monkeypatch.setattr(main_module.settings, "retention_enabled", False)
    monkeypatch.setattr(
        main_module, "create_result_processing_worker", lambda: TimedOutWorker()
    )

    with TestClient(app):
        pass

    stderr = capsys.readouterr().err
    assert "Post-check result processing worker shutdown timed out" in stderr
    assert "Post-check result processing worker stopped" not in stderr
