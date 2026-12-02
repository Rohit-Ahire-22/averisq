import threading
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from tests.test_database import TestSessionLocal
from app.models.incident import Incident
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.user import User
from app.services import incident_evaluator
from app.services.incident_evaluator import (
    evaluate_completed_check,
    evaluate_scheduler_check,
)


def _make_monitor(
    db,
    *,
    failure_threshold=3,
    recovery_threshold=2,
    user=None,
):
    if user is None:
        user = User(
            id=uuid4(),
            email=f"incident-{uuid4()}@example.com",
            password_hash="test_hash",
        )
        db.add(user)
        db.flush()

    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name="Incident Monitor",
        url="https://example.com/health",
        interval=60,
        status="active",
        failure_threshold=failure_threshold,
        recovery_threshold=recovery_threshold,
    )
    db.add(monitor)
    db.flush()
    return monitor, user


def _add_result(
    db,
    monitor,
    *,
    success,
    checked_at=None,
    error_message=None,
):
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor.id,
        status_code=200 if success else 500,
        response_time_ms=25,
        is_success=success,
        error_message=error_message if not success else None,
        checked_at=checked_at or datetime.now(timezone.utc),
    )
    db.add(result)
    db.commit()
    db.refresh(result)
    return result


def _incidents(db, monitor_id):
    return list(
        db.scalars(
            select(Incident)
            .where(Incident.monitor_id == monitor_id)
            .order_by(Incident.opened_at.asc(), Incident.id.asc())
        ).all()
    )


def test_successful_checks_do_not_open_incidents(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=1)
    result = _add_result(db_session, monitor, success=True)

    incident = evaluate_completed_check(db_session, monitor.id, result.id)

    assert incident is None
    assert _incidents(db_session, monitor.id) == []


def test_one_failure_below_threshold_does_not_open_incident(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=2)
    result = _add_result(
        db_session,
        monitor,
        success=False,
        error_message="HTTP status 500",
    )

    incident = evaluate_completed_check(db_session, monitor.id, result.id)

    assert incident is None
    assert _incidents(db_session, monitor.id) == []


def test_reaching_failure_threshold_opens_incident(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=2)

    _add_result(db_session, monitor, success=False, error_message="first")
    second = _add_result(
        db_session,
        monitor,
        success=False,
        error_message="HTTP status 503",
    )

    incident = evaluate_completed_check(db_session, monitor.id, second.id)

    assert incident is not None
    assert incident.status == "OPEN"
    assert incident.opened_at == second.checked_at
    assert incident.resolved_at is None
    assert incident.failure_reason == "HTTP status 503"


def test_success_resets_failure_streak(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=2)

    first = _add_result(db_session, monitor, success=False)
    evaluate_completed_check(db_session, monitor.id, first.id)

    success = _add_result(db_session, monitor, success=True)
    evaluate_completed_check(db_session, monitor.id, success.id)

    next_failure = _add_result(db_session, monitor, success=False)
    incident = evaluate_completed_check(db_session, monitor.id, next_failure.id)

    assert incident is None
    assert _incidents(db_session, monitor.id) == []


def test_open_incident_stays_open_below_recovery_threshold(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=1, recovery_threshold=2)

    failure = _add_result(db_session, monitor, success=False)
    evaluate_completed_check(db_session, monitor.id, failure.id)

    first_success = _add_result(db_session, monitor, success=True)
    incident = evaluate_completed_check(db_session, monitor.id, first_success.id)

    assert incident is None
    incidents = _incidents(db_session, monitor.id)
    assert len(incidents) == 1
    assert incidents[0].status == "OPEN"
    assert incidents[0].resolved_at is None


def test_reaching_recovery_threshold_resolves_incident(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=1, recovery_threshold=2)

    failure = _add_result(db_session, monitor, success=False)
    evaluate_completed_check(db_session, monitor.id, failure.id)

    _add_result(db_session, monitor, success=True)
    second_success = _add_result(db_session, monitor, success=True)

    incident = evaluate_completed_check(db_session, monitor.id, second_success.id)

    assert incident is not None
    assert incident.status == "RESOLVED"
    assert incident.resolved_at == second_success.checked_at


def test_failure_resets_recovery_streak(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=1, recovery_threshold=2)

    failure = _add_result(db_session, monitor, success=False)
    evaluate_completed_check(db_session, monitor.id, failure.id)

    first_success = _add_result(db_session, monitor, success=True)
    evaluate_completed_check(db_session, monitor.id, first_success.id)

    reset_failure = _add_result(db_session, monitor, success=False)
    evaluate_completed_check(db_session, monitor.id, reset_failure.id)

    next_success = _add_result(db_session, monitor, success=True)
    incident = evaluate_completed_check(db_session, monitor.id, next_success.id)

    assert incident is None
    assert _incidents(db_session, monitor.id)[0].status == "OPEN"


def test_new_outage_after_resolution_creates_new_incident(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=1, recovery_threshold=1)

    first_failure = _add_result(db_session, monitor, success=False)
    evaluate_completed_check(db_session, monitor.id, first_failure.id)

    recovery = _add_result(db_session, monitor, success=True)
    evaluate_completed_check(db_session, monitor.id, recovery.id)

    second_failure = _add_result(db_session, monitor, success=False)
    incident = evaluate_completed_check(db_session, monitor.id, second_failure.id)

    assert incident is not None
    assert incident.status == "OPEN"

    incidents = _incidents(db_session, monitor.id)
    assert len(incidents) == 2
    assert incidents[0].status == "RESOLVED"
    assert incidents[1].status == "OPEN"


def test_repeated_failures_do_not_create_duplicate_active_incidents(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=2)

    for _ in range(5):
        result = _add_result(db_session, monitor, success=False)
        evaluate_completed_check(db_session, monitor.id, result.id)

    incidents = _incidents(db_session, monitor.id)
    assert len(incidents) == 1
    assert incidents[0].status == "OPEN"


def test_evaluating_same_result_twice_is_idempotent(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=1)
    result = _add_result(db_session, monitor, success=False)

    first = evaluate_completed_check(db_session, monitor.id, result.id)
    second = evaluate_completed_check(db_session, monitor.id, result.id)

    assert first is not None
    assert second is None
    assert len(_incidents(db_session, monitor.id)) == 1


def test_stale_result_cannot_change_newer_incident_state(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=2, recovery_threshold=1)
    base = datetime.now(timezone.utc) - timedelta(minutes=10)

    stale_success = _add_result(
        db_session,
        monitor,
        success=True,
        checked_at=base,
    )
    _add_result(
        db_session,
        monitor,
        success=False,
        checked_at=base + timedelta(minutes=1),
    )
    newest_failure = _add_result(
        db_session,
        monitor,
        success=False,
        checked_at=base + timedelta(minutes=2),
    )

    evaluate_completed_check(db_session, monitor.id, newest_failure.id)
    stale_change = evaluate_completed_check(db_session, monitor.id, stale_success.id)

    assert stale_change is None
    assert _incidents(db_session, monitor.id)[0].status == "OPEN"


def test_scheduler_hook_evaluates_persisted_result(db_session):
    monitor, _ = _make_monitor(db_session, failure_threshold=1)
    result = _add_result(db_session, monitor, success=False)

    incident = evaluate_scheduler_check(db_session, monitor, result)

    assert incident is not None
    assert incident.monitor_id == monitor.id
    assert len(_incidents(db_session, monitor.id)) == 1


def test_partial_unique_index_rejects_two_open_incidents(db_session):
    monitor, _ = _make_monitor(db_session)
    now = datetime.now(timezone.utc)

    db_session.add(
        Incident(
            id=uuid4(),
            monitor_id=monitor.id,
            status="OPEN",
            opened_at=now,
        )
    )
    db_session.add(
        Incident(
            id=uuid4(),
            monitor_id=monitor.id,
            status="OPEN",
            opened_at=now + timedelta(seconds=1),
        )
    )

    with pytest.raises(IntegrityError):
        db_session.commit()

    db_session.rollback()


def _create_committed_incident_fixture(
    *,
    failures,
    successes,
    pre_evaluate_count=1,
):
    session = TestSessionLocal()
    try:
        user = User(
            id=uuid4(),
            email=f"concurrent-{uuid4()}@example.com",
            password_hash="test_hash",
        )
        session.add(user)
        session.flush()

        monitor = Monitor(
            id=uuid4(),
            user_id=user.id,
            name="Concurrent Monitor",
            url="https://example.com/health",
            interval=60,
            status="active",
            failure_threshold=max(len(failures), 1),
            recovery_threshold=max(len(successes), 1),
        )
        session.add(monitor)
        session.flush()

        now = datetime.now(timezone.utc)
        results = []

        for index, success in enumerate([*failures, *successes]):
            result = MonitorResult(
                id=uuid4(),
                monitor_id=monitor.id,
                status_code=200 if success else 500,
                response_time_ms=10,
                is_success=success,
                error_message=None if success else "HTTP status 500",
                checked_at=now + timedelta(seconds=index),
            )
            session.add(result)
            results.append(result)

        session.commit()

        for result in results[:pre_evaluate_count]:
            evaluate_completed_check(session, monitor.id, result.id)

        return user.id, monitor.id, results[-1].id
    finally:
        session.close()


def _cleanup_committed_user(user_id):
    session = TestSessionLocal()
    try:
        user = session.get(User, user_id)
        if user is not None:
            session.delete(user)
            session.commit()
    finally:
        session.close()


def test_concurrent_evaluations_cannot_create_duplicate_active_incidents():
    user_id, monitor_id, result_id = _create_committed_incident_fixture(
        failures=[False, False],
        successes=[],
    )
    barrier = threading.Barrier(2)
    errors = []

    def run():
        session = TestSessionLocal()
        try:
            barrier.wait()
            evaluate_completed_check(session, monitor_id, result_id)
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    try:
        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert errors == []

        session = TestSessionLocal()
        try:
            open_incidents = list(
                session.scalars(
                    select(Incident).where(
                        Incident.monitor_id == monitor_id,
                        Incident.status == "OPEN",
                    )
                ).all()
            )
            assert len(open_incidents) == 1
        finally:
            session.close()
    finally:
        _cleanup_committed_user(user_id)


def test_concurrent_recovery_evaluations_remain_safe():
    user_id, monitor_id, result_id = _create_committed_incident_fixture(
        failures=[False],
        successes=[True, True],
    )
    barrier = threading.Barrier(2)
    errors = []

    def run():
        session = TestSessionLocal()
        try:
            barrier.wait()
            evaluate_completed_check(session, monitor_id, result_id)
        except Exception as exc:
            errors.append(exc)
        finally:
            session.close()

    try:
        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert errors == []

        session = TestSessionLocal()
        try:
            incidents = list(
                session.scalars(
                    select(Incident).where(Incident.monitor_id == monitor_id)
                ).all()
            )
            assert len(incidents) == 1
            assert incidents[0].status == "RESOLVED"
        finally:
            session.close()
    finally:
        _cleanup_committed_user(user_id)


def test_incident_state_survives_application_restart():
    user_id, monitor_id, result_id = _create_committed_incident_fixture(
        failures=[False, False],
        successes=[],
    )

    try:
        first_session = TestSessionLocal()
        try:
            evaluate_completed_check(first_session, monitor_id, result_id)
        finally:
            first_session.close()

        second_session = TestSessionLocal()
        try:
            monitor = second_session.get(Monitor, monitor_id)
            incidents = list(
                second_session.scalars(
                    select(Incident).where(Incident.monitor_id == monitor_id)
                ).all()
            )

            assert monitor.last_evaluated_result_id == result_id
            assert len(incidents) == 1
            assert incidents[0].status == "OPEN"
        finally:
            second_session.close()
    finally:
        _cleanup_committed_user(user_id)


def test_result_remains_persisted_when_evaluation_fails(db_session, monkeypatch):
    monitor, _ = _make_monitor(db_session, failure_threshold=1)
    result = _add_result(db_session, monitor, success=False)

    def fail(*args, **kwargs):
        raise RuntimeError("evaluation failed")

    monkeypatch.setattr(incident_evaluator, "_consecutive_count", fail)

    with pytest.raises(RuntimeError, match="evaluation failed"):
        evaluate_completed_check(db_session, monitor.id, result.id)

    persisted = db_session.get(MonitorResult, result.id)
    assert persisted is not None
    assert persisted.is_success is False
