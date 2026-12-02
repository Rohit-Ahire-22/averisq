from __future__ import annotations

from uuid import uuid4

import httpx
import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.result_processing import MonitorResultProcessing
from app.models.user import User
from app.services import monitoring
from app.services.monitoring import MAX_RESPONSE_BYTES, check_monitor


PUBLIC_IPV4 = "93.184.216.34"
PUBLIC_IPV6 = "2606:4700:4700::1111"


def resolver_returning(*addresses: str):
    def resolve(hostname: str, port: int) -> list[str]:
        return list(addresses)

    return resolve


def resolver_that_must_not_run(hostname: str, port: int) -> list[str]:
    raise AssertionError("resolver should not be called")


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


def make_monitor(url: str) -> Monitor:
    return Monitor(
        id=uuid4(),
        user_id=uuid4(),
        name="Example",
        url=url,
        interval=60,
        status="active",
    )


class RecordingSession:
    def __init__(self) -> None:
        self.added: list[object] = []

    def add(self, obj: object) -> None:
        self.added.append(obj)

    def commit(self) -> None:
        pass

    def refresh(self, obj: object) -> None:
        pass

    def rollback(self) -> None:
        pass


class FailingCommitSession(RecordingSession):
    def __init__(self) -> None:
        super().__init__()
        self.rolled_back = False

    def commit(self) -> None:
        raise SQLAlchemyError("database unavailable")

    def rollback(self) -> None:
        self.rolled_back = True


class FailingRefreshSession(RecordingSession):
    def __init__(self) -> None:
        super().__init__()
        self.committed = False
        self.rolled_back = False

    def commit(self) -> None:
        self.committed = True

    def refresh(self, obj: object) -> None:
        raise SQLAlchemyError("refresh unavailable")

    def rollback(self) -> None:
        self.rolled_back = True


def run_check(
    url: str,
    handler,
    *,
    resolver=resolver_returning(PUBLIC_IPV4),
    session: RecordingSession | None = None,
):
    monitor = make_monitor(url)
    db = session or RecordingSession()
    result = check_monitor(
        db,
        monitor,
        resolver=resolver,
        transport=httpx.MockTransport(handler),
    )
    return result, db, monitor


@pytest.mark.parametrize("status_code", [200, 201, 204, 299, 301, 302, 304, 399])
def test_success_statuses(status_code: int) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(status_code)

    result, db, monitor = run_check("https://example.com/health", handler)

    assert result.is_success is True
    assert result.status_code == status_code
    assert result.error_message is None
    assert result.monitor_id == monitor.id
    assert result.response_time_ms >= 0
    assert len(requests) == 1
    assert db.added


@pytest.mark.parametrize("status_code", [400, 401, 404, 500, 503])
def test_failure_statuses(status_code: int) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return stream_response(status_code)

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert result.is_success is False
    assert result.status_code == status_code
    assert result.error_message == f"HTTP status {status_code}"


def test_redirect_is_not_followed() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(
            302,
            headers={"Location": "http://169.254.169.254/latest/meta-data/"},
        )

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert len(requests) == 1
    assert result.is_success is True
    assert result.status_code == 302
    assert result.error_message is None


def test_timeout_is_recorded_as_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert result.is_success is False
    assert result.status_code is None
    assert result.error_message == "Request timed out"
    assert result.response_time_ms >= 0


def test_connect_error_is_recorded_as_failure() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert result.is_success is False
    assert result.status_code is None
    assert result.error_message == "Connection failed"


def test_dns_failure_is_recorded_as_failure() -> None:
    def resolver(hostname: str, port: int) -> list[str]:
        raise OSError("dns failure")

    result, _db, _monitor = run_check(
        "https://example.com/",
        lambda request: stream_response(200),
        resolver=resolver,
    )

    assert result.is_success is False
    assert result.status_code is None
    assert result.error_message == "Hostname could not be resolved"


def test_empty_dns_answer_is_recorded_as_failure() -> None:
    result, _db, _monitor = run_check(
        "https://example.com/",
        lambda request: stream_response(200),
        resolver=resolver_returning(),
    )

    assert result.is_success is False
    assert result.error_message == "Hostname did not resolve"


def test_invalid_address_from_resolver_is_recorded_as_failure() -> None:
    result, _db, _monitor = run_check(
        "https://example.com/",
        lambda request: stream_response(200),
        resolver=resolver_returning("not-an-ip"),
    )

    assert result.is_success is False
    assert result.error_message == "DNS returned an invalid address"


def test_raw_exception_text_is_not_stored() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(
            "failed to connect to https://user:secret@internal.example/"
        )

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert result.error_message == "Connection failed"
    assert "secret" not in (result.error_message or "")


def test_pre_loaded_response_body_is_supported() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"ok")

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert result.is_success is True
    assert result.status_code == 200
    assert result.error_message is None


def test_body_reading_is_bounded() -> None:
    chunk_size = 1024
    total_size = MAX_RESPONSE_BYTES * 10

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
        return httpx.Response(
            200,
            headers={"Content-Length": str(total_size)},
            stream=counting_stream,
        )

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert result.is_success is True
    assert counting_stream.bytes_yielded <= MAX_RESPONSE_BYTES + chunk_size
    assert counting_stream.bytes_yielded < total_size


def test_request_timeout_uses_centralized_settings(monkeypatch) -> None:
    monkeypatch.setattr(settings, "monitor_http_timeout_seconds", 7.0)
    monkeypatch.setattr(settings, "monitor_http_connect_timeout_seconds", 3.0)
    monkeypatch.setattr(settings, "monitor_http_read_timeout_seconds", 4.0)
    monkeypatch.setattr(settings, "monitor_http_write_timeout_seconds", 2.0)
    monkeypatch.setattr(settings, "monitor_http_pool_timeout_seconds", 1.0)

    timeout = monitoring._request_timeout()

    assert timeout.connect == 3.0
    assert timeout.read == 4.0
    assert timeout.write == 2.0
    assert timeout.pool == 1.0


def test_response_limit_uses_centralized_settings(monkeypatch) -> None:
    chunk_size = 8
    total_size = 100
    monkeypatch.setattr(settings, "monitor_max_response_bytes", 10)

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

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert result.is_success is True
    assert counting_stream.bytes_yielded <= 10 + chunk_size
    assert counting_stream.bytes_yielded < total_size


def test_redirect_policy_fails_closed_if_not_disabled(monkeypatch) -> None:
    requests: list[httpx.Request] = []
    monkeypatch.setattr(settings, "monitor_redirect_policy", "follow")

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert requests == []
    assert result.is_success is False
    assert result.error_message == "Redirect following is not safely supported"


def test_private_target_policy_fails_closed_if_not_block(monkeypatch) -> None:
    requests: list[httpx.Request] = []
    monkeypatch.setattr(settings, "monitor_private_target_policy", "allow")

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    result, _db, _monitor = run_check("https://example.com/", handler)

    assert requests == []
    assert result.is_success is False
    assert result.error_message == "Private-target protection is not enabled"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/",
        "http://127.1.2.3/",
        "http://10.0.0.1/",
        "http://172.16.0.1/",
        "http://192.168.1.1/",
        "http://169.254.169.254/",
        "http://169.254.170.2/",
        "http://100.100.100.200/",
        "http://168.63.129.16/",
        "http://0.0.0.0/",
        "http://[::1]/",
        "http://[fe80::1]/",
        "http://[fd00:ec2::254]/",
        "http://[::ffff:127.0.0.1]/",
        "http://[::ffff:192.168.1.1]/",
    ],
)
def test_non_public_ip_literals_are_rejected(url: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("unsafe URL must not be requested")

    result, _db, _monitor = run_check(
        url,
        handler,
        resolver=resolver_that_must_not_run,
    )

    assert result.is_success is False
    assert result.status_code is None
    assert result.error_message == "URL resolves to a non-public or blocked address"


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost/",
        "http://metadata.google.internal/",
        "http://metadata.goog/",
        "http://instance-data/",
        "http://instance-data.ec2.internal/",
    ],
)
def test_private_hostnames_are_rejected(url: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("unsafe URL must not be requested")

    if "localhost" in url:
        resolver = resolver_returning("127.0.0.1")
    else:
        resolver = resolver_that_must_not_run

    result, _db, _monitor = run_check(url, handler, resolver=resolver)

    assert result.is_success is False
    assert result.error_message in {
        "URL resolves to a non-public or blocked address",
        "URL hostname is not allowed",
    }


def test_mixed_public_and_private_answers_are_rejected() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("unsafe URL must not be requested")

    result, _db, _monitor = run_check(
        "https://example.com/",
        handler,
        resolver=resolver_returning(PUBLIC_IPV4, "10.0.0.5"),
    )

    assert result.is_success is False
    assert result.error_message == "URL resolves to a non-public or blocked address"


@pytest.mark.parametrize(
    "url",
    [
        "https://user:pass@example.com/",
        "https://user@example.com/",
    ],
)
def test_embedded_credentials_are_rejected(url: str) -> None:
    result, _db, _monitor = run_check(
        url,
        lambda request: stream_response(200),
        resolver=resolver_that_must_not_run,
    )

    assert result.is_success is False
    assert result.error_message == "URL must not contain embedded credentials"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/",
        "file:///etc/passwd",
        "gopher://example.com/",
        "not-a-url",
    ],
)
def test_unsupported_schemes_are_rejected(url: str) -> None:
    result, _db, _monitor = run_check(
        url,
        lambda request: stream_response(200),
        resolver=resolver_that_must_not_run,
    )

    assert result.is_success is False
    assert result.error_message == "URL scheme must be http or https"


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com:8443/",
        "http://example.com:8080/",
    ],
)
def test_non_standard_ports_are_rejected(url: str) -> None:
    result, _db, _monitor = run_check(
        url,
        lambda request: stream_response(200),
        resolver=resolver_that_must_not_run,
    )

    assert result.is_success is False
    assert result.error_message == "URL port is not allowed"


def test_dns_rebinding_is_prevented_by_pinning() -> None:
    resolver_calls: list[tuple[str, int]] = []
    requests: list[httpx.Request] = []

    def resolver(hostname: str, port: int) -> list[str]:
        resolver_calls.append((hostname, port))
        return [PUBLIC_IPV4]

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    result, _db, _monitor = run_check(
        "https://example.com/path?query=1",
        handler,
        resolver=resolver,
    )

    assert result.is_success is True
    assert resolver_calls == [("example.com", 443)]
    assert len(requests) == 1

    request = requests[0]
    assert request.url.host == PUBLIC_IPV4
    assert request.url.path == "/path"
    assert request.url.query == b"query=1"
    assert request.headers["host"] == "example.com"
    assert request.extensions["sni_hostname"] == "example.com"


def test_https_default_port_is_pinned() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    result, _db, _monitor = run_check("https://example.com:443/", handler)

    assert result.is_success is True
    assert requests[0].url.host == PUBLIC_IPV4
    assert requests[0].url.scheme == "https"
    assert str(requests[0].url) == f"https://{PUBLIC_IPV4}/"


def test_http_default_port_is_pinned() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    result, _db, _monitor = run_check("http://example.com/", handler)

    assert result.is_success is True
    assert requests[0].url.host == PUBLIC_IPV4
    assert requests[0].url.scheme == "http"
    assert str(requests[0].url) == f"http://{PUBLIC_IPV4}/"


def test_ipv6_public_address_is_pinned() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    result, _db, _monitor = run_check(
        "https://example.com/",
        handler,
        resolver=resolver_returning(PUBLIC_IPV6),
    )

    assert result.is_success is True
    assert requests[0].url.host == PUBLIC_IPV6
    assert requests[0].headers["host"] == "example.com"
    assert requests[0].extensions["sni_hostname"] == "example.com"


def test_ipv4_is_preferred_when_both_families_are_returned() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    result, _db, _monitor = run_check(
        "https://example.com/",
        handler,
        resolver=resolver_returning(PUBLIC_IPV6, PUBLIC_IPV4),
    )

    assert result.is_success is True
    assert requests[0].url.host == PUBLIC_IPV4


def test_result_is_persisted_with_monitor_association(db_session) -> None:
    user = User(
        id=uuid4(),
        email="monitoring_persist@example.com",
        password_hash="test_hash",
    )
    db_session.add(user)
    db_session.flush()

    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name="Persisted",
        url="https://example.com/",
        interval=60,
    )
    db_session.add(monitor)
    db_session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        return stream_response(204)

    result = check_monitor(
        db_session,
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(handler),
    )

    assert result.id is not None
    assert result.monitor_id == monitor.id
    assert result.is_success is True
    assert result.status_code == 204
    assert result.checked_at is not None

    stored = (
        db_session.query(MonitorResult)
        .filter(MonitorResult.monitor_id == monitor.id)
        .all()
    )

    assert len(stored) == 1
    assert stored[0].id == result.id
    assert stored[0].response_time_ms >= 0


def test_unsafe_url_result_is_persisted(db_session) -> None:
    user = User(
        id=uuid4(),
        email="monitoring_unsafe@example.com",
        password_hash="test_hash",
    )
    db_session.add(user)
    db_session.flush()

    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name="Unsafe",
        url="http://127.0.0.1/",
        interval=60,
    )
    db_session.add(monitor)
    db_session.flush()

    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("unsafe URL must not be requested")

    result = check_monitor(
        db_session,
        monitor,
        resolver=resolver_that_must_not_run,
        transport=httpx.MockTransport(handler),
    )

    assert result.monitor_id == monitor.id
    assert result.is_success is False
    assert result.status_code is None
    assert result.error_message == "URL resolves to a non-public or blocked address"
    assert result.checked_at is not None

    stored = (
        db_session.query(MonitorResult)
        .filter(MonitorResult.monitor_id == monitor.id)
        .one()
    )

    assert stored.id == result.id
    assert stored.is_success is False
    assert stored.status_code is None


def test_persistence_failure_rolls_back_and_propagates() -> None:
    session = FailingCommitSession()

    def handler(request: httpx.Request) -> httpx.Response:
        return stream_response(200)

    with pytest.raises(SQLAlchemyError):
        check_monitor(
            session,
            make_monitor("https://example.com/"),
            resolver=resolver_returning(PUBLIC_IPV4),
            transport=httpx.MockTransport(handler),
        )

    assert session.rolled_back is True
    assert len(session.added) == 2
    assert isinstance(session.added[0], MonitorResult)
    assert isinstance(session.added[1], MonitorResultProcessing)
    assert session.added[1].result_id == session.added[0].id


def test_refresh_failure_after_commit_keeps_completed_result() -> None:
    session = FailingRefreshSession()

    def handler(request: httpx.Request) -> httpx.Response:
        return stream_response(200)

    result = check_monitor(
        session,
        make_monitor("https://example.com/"),
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(handler),
    )

    assert session.committed is True
    assert session.rolled_back is True
    assert len(session.added) == 2
    assert result.checked_at is not None
    assert result.id == session.added[0].id
    assert isinstance(session.added[1], MonitorResultProcessing)
    assert session.added[1].result_id == result.id


def test_custom_method_headers_and_body_are_sent() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(204)

    monitor = make_monitor("https://example.com/health")
    monitor.method = "POST"
    monitor.request_headers_json = '{"X-Probe":"phase-2"}'
    monitor.request_body = '{"probe":true}'
    monitor.expected_status_code = 204

    result = check_monitor(
        RecordingSession(),
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(handler),
    )

    assert result.is_success is True
    assert requests[0].method == "POST"
    assert requests[0].headers["X-Probe"] == "phase-2"
    assert requests[0].content == b'{"probe":true}'


def test_expected_status_mismatch_is_recorded() -> None:
    monitor = make_monitor("https://example.com/")
    monitor.expected_status_code = 204

    result = check_monitor(
        RecordingSession(),
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(lambda request: stream_response(200)),
    )

    assert result.is_success is False
    assert result.status_code == 200
    assert result.error_message == "HTTP status 200; expected 204"


def test_monitor_timeout_override_is_used(monkeypatch) -> None:
    observed: list[float | None] = []
    original = monitoring._request_timeout

    def record_timeout(seconds=None):
        observed.append(seconds)
        return original(seconds)

    monkeypatch.setattr(monitoring, "_request_timeout", record_timeout)

    monitor = make_monitor("https://example.com/")
    monitor.timeout_seconds = 3

    check_monitor(
        RecordingSession(),
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(lambda request: stream_response(200)),
    )

    assert observed == [3]


@pytest.mark.parametrize(
    ("method", "sends_body"),
    [
        ("GET", False),
        ("POST", True),
        ("PUT", True),
        ("PATCH", True),
        ("DELETE", True),
        ("HEAD", False),
    ],
)
def test_every_supported_method_is_dispatched_to_http_client(
    method: str,
    sends_body: bool,
) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200)

    monitor = make_monitor("https://example.com/health")
    monitor.method = method
    monitor.request_headers_json = '{"X-Probe":"method-check"}'
    monitor.request_body = '{"probe":true}'

    result = check_monitor(
        RecordingSession(),
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(handler),
    )

    assert len(requests) == 1
    request = requests[0]
    assert request.method == method
    assert request.url.scheme == "https"
    assert request.url.path == "/health"
    assert request.headers["Host"] == "example.com"
    assert request.headers["X-Probe"] == "method-check"
    assert (request.content == b'{"probe":true}') is sends_body
    assert result.status_code == 200
    assert result.is_success is True


def test_unsupported_runtime_method_is_not_dispatched() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("unsupported method should not reach the transport")

    monitor = make_monitor("https://example.com/")
    monitor.method = "TRACE"

    result = check_monitor(
        RecordingSession(),
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(handler),
    )

    assert result.status_code is None
    assert result.is_success is False
    assert result.error_message == "Unsupported HTTP method"


def test_head_response_is_evaluated_without_body() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return stream_response(200, b"")

    monitor = make_monitor("https://example.com/health")
    monitor.method = "HEAD"
    monitor.expected_status_code = 200

    result = check_monitor(
        RecordingSession(),
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(handler),
    )

    assert requests[0].method == "HEAD"
    assert requests[0].content == b""
    assert result.status_code == 200
    assert result.is_success is True
    assert result.error_message is None


def test_expected_status_can_mark_non_2xx_response_as_success() -> None:
    monitor = make_monitor("https://example.com/")
    monitor.expected_status_code = 404

    result = check_monitor(
        RecordingSession(),
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(lambda request: stream_response(404, b"")),
    )

    assert result.status_code == 404
    assert result.is_success is True
    assert result.error_message is None


def test_configured_timeout_is_applied_to_http_client(monkeypatch) -> None:
    captured: dict[str, object] = {}
    real_client = httpx.Client

    def recording_client(*args, **kwargs):
        captured.update(kwargs)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(monitoring.httpx, "Client", recording_client)
    expected_timeout = monitoring._request_timeout(6)

    monitor = make_monitor("https://example.com/")
    monitor.timeout_seconds = 6

    check_monitor(
        RecordingSession(),
        monitor,
        resolver=resolver_returning(PUBLIC_IPV4),
        transport=httpx.MockTransport(lambda request: stream_response(200)),
    )

    applied_timeout = captured["timeout"]
    assert applied_timeout.connect == expected_timeout.connect
    assert applied_timeout.read == expected_timeout.read
    assert applied_timeout.write == expected_timeout.write
    assert applied_timeout.pool == expected_timeout.pool
