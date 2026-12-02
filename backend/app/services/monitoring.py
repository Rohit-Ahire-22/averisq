"""Core single-check monitoring engine.

This module performs one HTTP health check for an existing ``Monitor`` and
persists the outcome as a ``MonitorResult``.  It deliberately contains no
scheduling or retry logic; the scheduler calls ``check_monitor`` once per due
monitor.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from uuid import uuid4

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.url_safety import (
    Resolver,
    URLSafetyError,
    resolve_host_addresses,
    validate_and_pin_url,
)
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.result_processing import MonitorResultProcessing
from app.services.notification_websocket import publish_monitor_check_event
from app.services.status_page_service import (
    invalidate_public_status_page_cache_for_monitor,
)


MAX_ERROR_MESSAGE_LENGTH = 300
USER_AGENT = "Averisq-Monitor/1.0"

logger = logging.getLogger(__name__)


def _request_timeout(timeout_seconds: float | None = None) -> httpx.Timeout:
    """Build the HTTPX timeout from centralized settings and monitor overrides."""
    total = timeout_seconds or settings.monitor_http_timeout_seconds
    scale = total / settings.monitor_http_timeout_seconds

    def phase(value: float) -> float:
        return min(value * scale, total)

    return httpx.Timeout(
        timeout=total,
        connect=phase(settings.monitor_http_connect_timeout_seconds),
        read=phase(settings.monitor_http_read_timeout_seconds),
        write=phase(settings.monitor_http_write_timeout_seconds),
        pool=phase(settings.monitor_http_pool_timeout_seconds),
    )


def _redirect_is_disabled() -> bool:
    """Fail closed unless redirects are explicitly disabled.

    Safely following a redirect requires validating each destination against
    the same SSRF policy as the original URL.  That is not implemented yet, so
    the only supported policy is ``disabled``.
    """
    if settings.monitor_redirect_policy != "disabled":
        raise URLSafetyError("Redirect following is not safely supported")

    return False


def _consume_response_limited(response: httpx.Response) -> None:
    """Read up to the configured response-body limit and discard the body.

    ``iter_raw`` is used so compressed responses are not decompressed into
    memory.  Stopping early also lets the response context manager close the
    connection instead of downloading an unbounded body.  A transport that has
    already loaded the body (for example, a mock transport) has nothing left to
    stream.

    The limit is checked after each raw chunk is received.  Consequently the
    final chunk may take the consumed total past the configured limit by less
    than one chunk.  This is the existing boundary behavior, not an exact-byte
    guarantee.
    """
    if response.is_stream_consumed or response.is_closed:
        return

    limit = settings.monitor_max_response_bytes

    if limit <= 0:
        raise ValueError("monitor_max_response_bytes must be positive")

    consumed = 0

    for chunk in response.iter_raw():
        consumed += len(chunk)

        if consumed >= limit:
            break


# Backwards-compatible snapshots for existing imports.  Runtime checks above
# read the centralized settings so environment overrides take effect.
REQUEST_TIMEOUT = _request_timeout()
MAX_RESPONSE_BYTES = settings.monitor_max_response_bytes


def _truncate_error(message: str) -> str:
    return message[:MAX_ERROR_MESSAGE_LENGTH]


def _classify_status(status_code: int) -> bool:
    return 200 <= status_code < 400


def _error_message_for_exception(exc: Exception) -> str:
    """Return a short, sanitized error message.

    Raw exception text is intentionally not stored because it can contain the
    full URL, query parameters, or credentials from a malformed request.
    """
    if isinstance(exc, URLSafetyError):
        return _truncate_error(str(exc))

    if isinstance(exc, httpx.TimeoutException):
        return "Request timed out"

    if isinstance(exc, httpx.ConnectError):
        return "Connection failed"

    if isinstance(exc, httpx.HTTPError):
        return f"HTTP request failed ({type(exc).__name__})"

    if isinstance(exc, OSError):
        return "DNS or network error"

    return f"Request failed ({type(exc).__name__})"


def check_monitor(
    db: Session,
    monitor: Monitor,
    *,
    resolver: Resolver = resolve_host_addresses,
    transport: httpx.BaseTransport | None = None,
    deadline: float | None = None,
) -> MonitorResult:
    """Run one HTTP check for ``monitor`` and persist a ``MonitorResult``.

    Response time is measured with ``time.perf_counter()``.  It includes URL
    validation and DNS resolution, the TCP/TLS connection, the request, and
    reading up to the configured response-body limit.  It excludes database
    persistence and any time spent after the response is closed.
    """
    started_at = time.perf_counter()
    status_code: int | None = None
    is_success = False
    error_message: str | None = None

    def remaining_timeout(requested: float) -> float:
        if deadline is None:
            return requested
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise URLSafetyError("Check deadline exceeded")
        return min(requested, remaining)

    try:
        remaining_timeout(settings.monitor_dns_timeout_seconds)
        target = validate_and_pin_url(monitor.url, resolver=resolver)

        method = (monitor.method or "GET").upper()

        if method not in {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"}:
            raise URLSafetyError("Unsupported HTTP method")

        headers = {
            "Host": target.host_header,
            "User-Agent": USER_AGENT,
            "Accept": "*/*",
        }
        headers.update(monitor.request_headers)

        request_body = (
            monitor.request_body
            if method not in {"GET", "HEAD"} and monitor.request_body
            else None
        )

        with httpx.Client(
            transport=transport,
            trust_env=False,
            follow_redirects=_redirect_is_disabled(),
            timeout=_request_timeout(
                remaining_timeout(
                    monitor.timeout_seconds or settings.monitor_http_timeout_seconds
                )
            ),
            verify=True,
        ) as client:
            with client.stream(
                method,
                target.pinned_url,
                content=request_body,
                headers=headers,
                extensions={"sni_hostname": target.sni_hostname},
            ) as response:
                status_code = response.status_code
                _consume_response_limited(response)

                expected_status_code = monitor.expected_status_code
                if expected_status_code is None:
                    is_success = _classify_status(status_code)
                    if not is_success:
                        error_message = f"HTTP status {status_code}"
                else:
                    is_success = status_code == expected_status_code
                    if not is_success:
                        error_message = (
                            f"HTTP status {status_code}; "
                            f"expected {expected_status_code}"
                        )

    except Exception as exc:
        error_message = _error_message_for_exception(exc)
        is_success = False

    elapsed_ms = max(0, round((time.perf_counter() - started_at) * 1000))
    result_id = uuid4()
    checked_at = datetime.now(timezone.utc)

    result = MonitorResult(
        id=result_id,
        monitor_id=monitor.id,
        status_code=status_code,
        response_time_ms=elapsed_ms,
        is_success=is_success,
        error_message=error_message,
        checked_at=checked_at,
    )

    db.add(result)
    db.add(
        MonitorResultProcessing(
            result_id=result_id,
            monitor_id=monitor.id,
            status="PENDING",
            attempt_count=0,
            max_attempts=settings.monitor_post_check_max_attempts,
            next_attempt_at=checked_at,
        )
    )

    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

    try:
        db.refresh(result)
    except Exception:
        logger.warning(
            "Failed to refresh monitor result %s after commit",
            result_id,
            exc_info=True,
        )
        try:
            db.rollback()
        except Exception:
            logger.warning(
                "Failed to roll back after monitor result refresh failure",
                exc_info=True,
            )
        result = MonitorResult(
            id=result_id,
            monitor_id=monitor.id,
            status_code=status_code,
            response_time_ms=elapsed_ms,
            is_success=is_success,
            error_message=error_message,
            checked_at=checked_at,
        )

    invalidate_public_status_page_cache_for_monitor(db, monitor.id)

    publish_monitor_check_event(
        monitor.user_id,
        result_id=result_id,
        monitor_id=monitor.id,
        monitor_name=monitor.name,
        checked_at=checked_at,
        is_success=is_success,
        status_code=status_code,
        response_time_ms=elapsed_ms,
        error_message=error_message,
    )

    return result
