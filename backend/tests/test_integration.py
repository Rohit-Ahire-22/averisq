from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import httpx
import pytest
from sqlalchemy import delete, select
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.user import User
from app.services import monitoring
from app.services.monitoring import check_monitor
from app.services.scheduler import MonitorScheduler, claim_due_monitors
from tests.test_database import TestSessionLocal, test_engine


FIXED_NOW = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
PUBLIC_IPV4 = "93.184.216.34"


def resolver_returning(*addresses: str):
    def resolve(hostname: str, port: int) -> list[str]:
        return list(addresses)

    return resolve


def stream_response(
    status_code: int = 200,
    body: bytes = b"ok",
    headers: dict[str, str] | None = None,
) -> httpx.Response:
    return httpx.Response(
        status_code,
        headers=headers,
        stream=httpx.ByteStream(body),
    )


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


class IntegrationData:
    def __init__(self, user: User) -> None:
        self.user = user
        self.monitor_ids: list[UUID] = []

    def create_monitor(
        self,
        *,
        url: str,
        interval: int = 60,
        status: str = "active",
        next_check_at: datetime | None = FIXED_NOW,
    ) -> Monitor:
        monitor = Monitor(
            id=uuid4(),
            user_id=self.user.id,
            name=f"Integration {uuid4()}",
            url=url,
            interval=interval,
            status=status,
            next_check_at=next_check_at,
            check_claimed_at=None,
            claim_expires_at=None,
        )

        with TestSessionLocal() as db:
            db.add(monitor)
            db.commit()
            db.refresh(monitor)

        self.monitor_ids.append(monitor.id)
        return monitor

    def create_result(
        self,
        monitor: Monitor,
        *,
        checked_at: datetime,
        status_code: int = 200,
        is_success: bool = True,
        error_message: str | None = None,
    ) -> MonitorResult:
        result = MonitorResult(
            id=uuid4(),
            monitor_id=monitor.id,
            status_code=status_code,
            response_time_ms=1,
            is_success=is_success,
            error_message=error_message,
            checked_at=checked_at,
        )

        with TestSessionLocal() as db:
            db.add(result)
            db.commit()
            db.refresh(result)

        return result

    def results_for(self, monitor_id: UUID) -> list[MonitorResult]:
        with TestSessionLocal() as db:
            statement = (
                select(MonitorResult)
                .where(MonitorResult.monitor_id == monitor_id)
                .order_by(
                    MonitorResult.checked_at.asc(),
                    MonitorResult.id.asc(),
                )
            )

            return list(db.scalars(statement).all())

    def cleanup(self) -> None:
        with TestSessionLocal() as db:
            if self.monitor_ids:
                db.execute(
                    delete(MonitorResult).where(
                        MonitorResult.monitor_id.in_(self.monitor_ids)
                    )
                )
                db.execute(
                    delete(Monitor).where(
                        Monitor.id.in_(self.monitor_ids)
                    )
                )

            db.execute(delete(User).where(User.id == self.user.id))
            db.commit()


@pytest.fixture
def integration_data():
    database_name = make_url(str(test_engine.url)).database

    if database_name != "averisq_test_db":
        raise RuntimeError(
            "Integration tests must use averisq_test_db"
        )

    user = User(
        id=uuid4(),
        email=f"integration-{uuid4()}@example.com",
        password_hash="test_hash",
    )

    with TestSessionLocal() as db:
        db.add(user)
        db.commit()
        db.refresh(user)

    data = IntegrationData(user)

    try:
        yield data
    finally:
        data.cleanup()


def make_scheduler(
    *,
    transport: httpx.BaseTransport,
    resolver,
    allowed_monitor_ids: list[UUID],
    clock=None,
    max_concurrent_checks: int = 4,
    claim_lease_seconds: float = 90.0,
    check_deadline_seconds: float = 30.0,
) -> MonitorScheduler:
    allowed_ids = set(allowed_monitor_ids)

    def due_provider(
        db,
        now: datetime,
        limit: int,
        lease_seconds: float,
    ) -> list[UUID]:
        # The real claim query runs against the committed test rows.  Filtering
        # to fixture-owned monitors keeps tests isolated from unrelated data.
        return [
            monitor_id
            for monitor_id in claim_due_monitors(
                db,
                now,
                limit,
                lease_seconds,
            )
            if monitor_id in allowed_ids
        ][:limit]

    def check(db, monitor):
        return check_monitor(
            db,
            monitor,
            resolver=resolver,
            transport=transport,
        )

    return MonitorScheduler(
        session_factory=TestSessionLocal,
        check_function=check,
        due_monitor_provider=due_provider,
        poll_interval_seconds=60.0,
        max_concurrent_checks=max_concurrent_checks,
        check_deadline_seconds=check_deadline_seconds,
        claim_lease_seconds=claim_lease_seconds,
        clock=clock or (lambda: FIXED_NOW),
    )


@contextmanager
def running_scheduler(scheduler: MonitorScheduler):
    scheduler.start(run_immediately=False)

    try:
        yield scheduler
    finally:
        scheduler.stop()


def run_once_and_wait(scheduler: MonitorScheduler) -> list[UUID]:
    scheduled = scheduler.run_once()
    assert scheduler.wait_for_idle(5.0) is True
    return scheduled


# ---------------------------------------------------------------------------
# Complete workflow and status handling
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("status_code", [200, 204, 301])
def test_scheduler_persists_successful_check(integration_data, status_code):
    monitor = integration_data.create_monitor(
        url="https://example.com/health"
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(status_code)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert scheduled == [monitor.id]

    assert len(requests) == 1

    request = requests[0]

    assert request.url.host == PUBLIC_IPV4
    assert request.headers["host"] == "example.com"

    results = integration_data.results_for(monitor.id)

    assert len(results) == 1

    result = results[0]

    assert result.monitor_id == monitor.id
    assert result.status_code == status_code
    assert result.is_success is True
    assert result.error_message is None
    assert result.response_time_ms >= 0
    assert result.checked_at is not None


@pytest.mark.parametrize("status_code", [404, 500])
def test_scheduler_persists_http_failure(integration_data, status_code):
    monitor = integration_data.create_monitor(
        url="https://example.com/fail"
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(status_code)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert scheduled == [monitor.id]

    assert len(requests) == 1

    results = integration_data.results_for(monitor.id)

    assert len(results) == 1

    result = results[0]

    assert result.monitor_id == monitor.id
    assert result.status_code == status_code
    assert result.is_success is False
    assert result.error_message == f"HTTP status {status_code}"


def test_scheduler_persists_connection_and_timeout_failures(integration_data):
    connect_monitor = integration_data.create_monitor(
        url="https://example.com/connect-failure"
    )
    connect_timeout_monitor = integration_data.create_monitor(
        url="https://example.com/connect-timeout"
    )
    read_timeout_monitor = integration_data.create_monitor(
        url="https://example.com/read-timeout"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/connect-failure":
            raise httpx.ConnectError("simulated connection failure")

        if request.url.path == "/connect-timeout":
            raise httpx.ConnectTimeout("simulated connection timeout")

        if request.url.path == "/read-timeout":
            raise httpx.ReadTimeout("simulated read timeout")

        raise AssertionError(f"Unexpected path: {request.url.path}")

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert set(scheduled) == {
            connect_monitor.id,
            connect_timeout_monitor.id,
            read_timeout_monitor.id,
        }
        assert scheduler.is_running is True

    expected_errors = {
        connect_monitor.id: "Connection failed",
        connect_timeout_monitor.id: "Request timed out",
        read_timeout_monitor.id: "Request timed out",
    }

    for monitor_id, expected_error in expected_errors.items():
        results = integration_data.results_for(monitor_id)

        assert len(results) == 1

        result = results[0]

        assert result.is_success is False
        assert result.status_code is None
        assert result.error_message == expected_error


def test_scheduler_persists_dns_and_invalid_url_failures(integration_data):
    dns_failure_monitor = integration_data.create_monitor(
        url="https://dns-failure.example/"
    )
    dns_empty_monitor = integration_data.create_monitor(
        url="https://dns-empty.example/"
    )
    invalid_url_monitor = integration_data.create_monitor(
        url="ftp://example.com/"
    )
    requests: list[httpx.Request] = []

    def resolver(hostname: str, port: int) -> list[str]:
        if hostname == "dns-failure.example":
            raise OSError("simulated DNS failure")

        if hostname == "dns-empty.example":
            return []

        raise AssertionError(f"Unexpected resolver call: {hostname}")

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver,
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert set(scheduled) == {
            dns_failure_monitor.id,
            dns_empty_monitor.id,
            invalid_url_monitor.id,
        }

    assert requests == []

    expected_errors = {
        dns_failure_monitor.id: "Hostname could not be resolved",
        dns_empty_monitor.id: "Hostname did not resolve",
        invalid_url_monitor.id: "URL scheme must be http or https",
    }

    for monitor_id, expected_error in expected_errors.items():
        results = integration_data.results_for(monitor_id)

        assert len(results) == 1

        result = results[0]

        assert result.is_success is False
        assert result.status_code is None
        assert result.error_message == expected_error


def test_scheduler_does_not_follow_redirects(integration_data):
    monitor = integration_data.create_monitor(
        url="https://example.com/redirect"
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(
            302,
            headers={
                "Location": "http://169.254.169.254/latest/meta-data/"
            },
        )

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert scheduled == [monitor.id]

    assert len(requests) == 1

    results = integration_data.results_for(monitor.id)

    assert len(results) == 1

    result = results[0]

    assert result.is_success is True
    assert result.status_code == 302
    assert result.error_message is None


# ---------------------------------------------------------------------------
# SSRF and security integration
# ---------------------------------------------------------------------------

def test_scheduler_rejects_private_metadata_and_unsafe_dns_targets(
    integration_data,
):
    cases = [
        (
            "http://127.0.0.1/",
            "URL resolves to a non-public or blocked address",
        ),
        (
            "http://169.254.169.254/",
            "URL resolves to a non-public or blocked address",
        ),
        (
            "http://[::1]/",
            "URL resolves to a non-public or blocked address",
        ),
        (
            "http://[fe80::1]/",
            "URL resolves to a non-public or blocked address",
        ),
        (
            "http://metadata.google.internal/",
            "URL hostname is not allowed",
        ),
        (
            "https://dns-rebind.example/",
            "URL resolves to a non-public or blocked address",
        ),
    ]

    monitors = [
        (integration_data.create_monitor(url=url), expected_error)
        for url, expected_error in cases
    ]
    requests: list[httpx.Request] = []

    def resolver(hostname: str, port: int) -> list[str]:
        if hostname == "dns-rebind.example":
            return ["10.0.0.5"]

        raise AssertionError(f"Unexpected resolver call: {hostname}")

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver,
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert set(scheduled) == {monitor.id for monitor, _ in monitors}

    assert requests == []

    for monitor, expected_error in monitors:
        results = integration_data.results_for(monitor.id)

        assert len(results) == 1

        result = results[0]

        assert result.is_success is False
        assert result.status_code is None
        assert result.error_message == expected_error


def test_scheduler_does_not_persist_sensitive_error_text(integration_data):
    monitor = integration_data.create_monitor(
        url="https://example.com/secret"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(
            "failed to connect to https://user:secret@internal.example/"
        )

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        run_once_and_wait(scheduler)

    results = integration_data.results_for(monitor.id)

    assert len(results) == 1

    result = results[0]

    assert result.is_success is False
    assert result.error_message == "Connection failed"
    assert "secret" not in result.error_message
    assert "internal.example" not in result.error_message


def test_scheduler_check_keeps_secure_httpx_options(
    integration_data,
    monkeypatch,
):
    monitor = integration_data.create_monitor(
        url="https://example.com/secure-options"
    )
    captured: dict[str, object] = {}
    real_client = httpx.Client

    def recording_client(*args, **kwargs):
        captured.update(kwargs)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(
        monitoring.httpx,
        "Client",
        recording_client,
    )
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")

    transport = httpx.MockTransport(
        lambda request: stream_response(200)
    )

    scheduler = make_scheduler(
        transport=transport,
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        run_once_and_wait(scheduler)

    assert captured["trust_env"] is False
    assert captured["verify"] is True
    assert captured["follow_redirects"] is False
    assert captured["transport"] is transport

    results = integration_data.results_for(monitor.id)

    assert len(results) == 1
    assert results[0].is_success is True


# ---------------------------------------------------------------------------
# Response size
# ---------------------------------------------------------------------------

def test_scheduler_respects_configured_response_size_limit(
    integration_data,
    monkeypatch,
):
    chunk_size = 8
    total_size = 200
    monkeypatch.setattr(settings, "monitor_max_response_bytes", 16)

    monitor = integration_data.create_monitor(
        url="https://example.com/large-response"
    )

    class CountingStream(httpx.SyncByteStream):
        def __init__(self) -> None:
            self.bytes_yielded = 0

        def __iter__(self):
            chunk = b"x" * chunk_size

            while self.bytes_yielded < total_size:
                self.bytes_yielded += len(chunk)
                yield chunk

    counting_stream = CountingStream()

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=counting_stream)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert scheduled == [monitor.id]

    results = integration_data.results_for(monitor.id)

    assert len(results) == 1
    assert results[0].is_success is True
    assert counting_stream.bytes_yielded <= 16 + chunk_size
    assert counting_stream.bytes_yielded < total_size


# ---------------------------------------------------------------------------
# Scheduler integration
# ---------------------------------------------------------------------------

def test_scheduler_checks_only_active_due_monitors(integration_data):
    due_monitor = integration_data.create_monitor(
        url="https://example.com/due"
    )
    inactive_monitor = integration_data.create_monitor(
        url="https://example.com/inactive",
        status="paused",
    )
    future_monitor = integration_data.create_monitor(
        url="https://example.com/future",
        next_check_at=FIXED_NOW + timedelta(seconds=30),
    )
    boundary_monitor = integration_data.create_monitor(
        url="https://example.com/boundary"
    )

    future_result = integration_data.create_result(
        future_monitor,
        checked_at=FIXED_NOW - timedelta(seconds=30),
    )
    boundary_result = integration_data.create_result(
        boundary_monitor,
        checked_at=FIXED_NOW - timedelta(seconds=60),
    )
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert set(scheduled) == {
            due_monitor.id,
            boundary_monitor.id,
        }

    assert len(requests) == 2

    due_results = integration_data.results_for(due_monitor.id)

    assert len(due_results) == 1
    assert due_results[0].is_success is True
    assert due_results[0].status_code == 200

    assert integration_data.results_for(inactive_monitor.id) == []

    future_results = integration_data.results_for(future_monitor.id)

    assert len(future_results) == 1
    assert future_results[0].id == future_result.id

    boundary_results = integration_data.results_for(
        boundary_monitor.id
    )
    new_boundary_results = [
        result
        for result in boundary_results
        if result.id != boundary_result.id
    ]

    assert len(boundary_results) == 2
    assert len(new_boundary_results) == 1
    assert new_boundary_results[0].is_success is True


def test_scheduler_processes_different_monitors_concurrently(
    integration_data,
):
    first_monitor = integration_data.create_monitor(
        url="https://example.com/concurrent-1"
    )
    second_monitor = integration_data.create_monitor(
        url="https://example.com/concurrent-2"
    )
    barrier = threading.Barrier(2)

    def handler(request: httpx.Request) -> httpx.Response:
        barrier.wait(timeout=5.0)
        return stream_response(200)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
        max_concurrent_checks=2,
    )

    with running_scheduler(scheduler):
        scheduled = run_once_and_wait(scheduler)

        assert set(scheduled) == {first_monitor.id, second_monitor.id}

    for monitor in (first_monitor, second_monitor):
        results = integration_data.results_for(monitor.id)

        assert len(results) == 1
        assert results[0].is_success is True


def test_scheduler_does_not_duplicate_in_flight_monitor(integration_data):
    monitor = integration_data.create_monitor(
        url="https://example.com/no-duplicate"
    )
    started = threading.Event()
    release = threading.Event()
    request_count = 0
    lock = threading.Lock()

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal request_count

        with lock:
            request_count += 1

        started.set()
        release.wait(5.0)
        return stream_response(200)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    with running_scheduler(scheduler):
        try:
            first = scheduler.run_once()

            assert first == [monitor.id]
            assert started.wait(2.0) is True

            second = scheduler.run_once()

            assert second == []
            assert request_count == 1
            assert scheduler.in_flight_monitor_ids == {monitor.id}
        finally:
            release.set()

        assert scheduler.wait_for_idle(5.0) is True

    results = integration_data.results_for(monitor.id)

    assert len(results) == 1
    assert results[0].is_success is True


@pytest.mark.parametrize(
    ("failure", "expected_requests"),
    [
        ("http_500", 2),
        ("read_timeout", 2),
        ("dns_failure", 0),
    ],
)
def test_scheduler_failed_results_respect_configured_interval(
    integration_data,
    failure,
    expected_requests,
):
    monitor = integration_data.create_monitor(
        url=(
            "https://dns-failure.example/"
            if failure == "dns_failure"
            else "https://example.com/failure-cadence"
        ),
        interval=60,
    )
    requests: list[httpx.Request] = []
    current_now = [FIXED_NOW]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)

        if failure == "http_500":
            return stream_response(500)

        raise httpx.ReadTimeout("simulated read timeout")

    def resolver(hostname: str, port: int) -> list[str]:
        if failure == "dns_failure":
            raise OSError("simulated DNS failure")

        return [PUBLIC_IPV4]

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver,
        allowed_monitor_ids=integration_data.monitor_ids,
        clock=lambda: current_now[0],
    )

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True
        assert len(requests) == expected_requests // 2

        current_now[0] = FIXED_NOW + timedelta(seconds=59)
        assert scheduler.run_once() == []
        assert scheduler.wait_for_idle(5.0) is True
        assert len(requests) == expected_requests // 2

        current_now[0] = FIXED_NOW + timedelta(seconds=60)
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert len(requests) == expected_requests
    results = integration_data.results_for(monitor.id)

    assert len(results) == 2
    assert all(result.is_success is False for result in results)

    with TestSessionLocal() as db:
        stored = db.get(Monitor, monitor.id)
        assert as_utc(stored.next_check_at) == FIXED_NOW + timedelta(seconds=120)
        assert stored.check_claimed_at is None
        assert stored.claim_expires_at is None


def test_refresh_failure_after_commit_does_not_duplicate_check(
    integration_data,
    monkeypatch,
):
    monitor = integration_data.create_monitor(
        url="https://example.com/refresh-failure",
        interval=60,
    )
    requests: list[httpx.Request] = []
    current_now = [FIXED_NOW]
    original_refresh = Session.refresh

    def failing_refresh(session, instance, *args, **kwargs):
        if isinstance(instance, MonitorResult):
            raise SQLAlchemyError("simulated refresh failure")

        return original_refresh(session, instance, *args, **kwargs)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
        clock=lambda: current_now[0],
    )
    monkeypatch.setattr(Session, "refresh", failing_refresh)

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    monkeypatch.undo()
    assert len(requests) == 1
    assert len(integration_data.results_for(monitor.id)) == 1

    with TestSessionLocal() as db:
        stored = db.get(Monitor, monitor.id)
        assert as_utc(stored.next_check_at) == FIXED_NOW + timedelta(seconds=60)
        assert stored.check_claimed_at is None
        assert stored.claim_expires_at is None

    current_now[0] = FIXED_NOW + timedelta(seconds=59)

    with running_scheduler(scheduler):
        assert scheduler.run_once() == []
        assert scheduler.wait_for_idle(5.0) is True
        assert len(requests) == 1

    current_now[0] = FIXED_NOW + timedelta(seconds=60)

    with running_scheduler(scheduler):
        assert scheduler.run_once() == [monitor.id]
        assert scheduler.wait_for_idle(5.0) is True

    assert len(requests) == 2
    assert len(integration_data.results_for(monitor.id)) == 2


# ---------------------------------------------------------------------------
# Scheduler shutdown
# ---------------------------------------------------------------------------

def test_scheduler_shutdown_waits_for_in_flight_and_cleans_up(
    integration_data,
):
    monitor = integration_data.create_monitor(
        url="https://example.com/shutdown"
    )
    started = threading.Event()
    release = threading.Event()
    finished = threading.Event()

    def handler(request: httpx.Request) -> httpx.Response:
        started.set()
        release.wait(5.0)
        finished.set()
        return stream_response(200)

    scheduler = make_scheduler(
        transport=httpx.MockTransport(handler),
        resolver=resolver_returning(PUBLIC_IPV4),
        allowed_monitor_ids=integration_data.monitor_ids,
    )

    scheduler.start(run_immediately=False)
    stopper: threading.Thread | None = None

    try:
        assert scheduler.run_once() == [monitor.id]
        assert started.wait(2.0) is True

        stopper = threading.Thread(target=scheduler.stop)
        stopper.start()

        # stop() sets this event before joining the loop and waiting for the
        # executor, so the check must still be running while stop blocks.
        assert scheduler._stop_event.wait(1.0) is True
        assert stopper.is_alive() is True
        assert scheduler.in_flight_monitor_ids == {monitor.id}
        assert finished.is_set() is False

        release.set()
        stopper.join(5.0)

        assert stopper.is_alive() is False
        assert finished.is_set() is True
        assert scheduler.is_running is False
        assert scheduler.in_flight_monitor_ids == set()
        assert scheduler.run_once() == []
    finally:
        release.set()

        if stopper is not None:
            stopper.join(5.0)

        scheduler.stop()

    results = integration_data.results_for(monitor.id)

    assert len(results) == 1
    assert results[0].is_success is True
