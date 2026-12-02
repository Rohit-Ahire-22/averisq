from __future__ import annotations

import logging
import threading
from datetime import datetime, timedelta, timezone
from typing import Callable
from uuid import UUID

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.result_processing import MonitorResultProcessing
from app.services.notification_delivery import sanitize_error_message


logger = logging.getLogger(__name__)


def _compute_next_retry_at(
    attempt_count: int,
    retry_base_seconds: float,
    retry_max_seconds: float,
    now: datetime,
) -> datetime:
    exponent = max(attempt_count - 1, 0)
    delay = min(retry_base_seconds * (2**exponent), retry_max_seconds)
    return now + timedelta(seconds=delay)


def claim_due_result_processing(
    db: Session,
    *,
    batch_size: int,
    stale_timeout_seconds: float,
    now: datetime,
) -> list[UUID]:
    stale_cutoff = now - timedelta(seconds=stale_timeout_seconds)
    statement = (
        select(MonitorResultProcessing)
        .where(
            or_(
                and_(
                    MonitorResultProcessing.status == "PENDING",
                    MonitorResultProcessing.next_attempt_at <= now,
                ),
                and_(
                    MonitorResultProcessing.status == "PROCESSING",
                    MonitorResultProcessing.updated_at < stale_cutoff,
                ),
            )
        )
        .order_by(
            MonitorResultProcessing.next_attempt_at.asc(),
            MonitorResultProcessing.result_id.asc(),
        )
        .limit(batch_size)
        .with_for_update(skip_locked=True)
    )

    rows = db.scalars(statement).all()
    claimed: list[UUID] = []
    for row in rows:
        if row.attempt_count >= row.max_attempts:
            row.status = "FAILED"
            row.completed_at = now
            row.claim_expires_at = None
            row.updated_at = now
            row.last_error = row.last_error or "Post-check processing attempts exhausted"
            continue

        row.status = "PROCESSING"
        row.attempt_count += 1
        row.claim_expires_at = now + timedelta(seconds=stale_timeout_seconds)
        row.updated_at = now
        claimed.append(row.result_id)

    if rows:
        db.commit()
    return claimed


def _schedule_retry(
    session_factory: Callable[[], Session],
    *,
    result_id: UUID,
    error: Exception,
    retry_base_seconds: float,
    retry_max_seconds: float,
    now: datetime,
) -> str:
    db = session_factory()
    try:
        row = db.get(MonitorResultProcessing, result_id)
        if row is None:
            return "missing"
        if row.status == "COMPLETED":
            return "completed"

        row.last_error = sanitize_error_message(
            f"{type(error).__name__}: post-check processing failed"
        )
        row.claim_expires_at = None
        row.updated_at = now

        if row.attempt_count >= row.max_attempts:
            row.status = "FAILED"
            row.completed_at = now
            row.next_attempt_at = now
            db.commit()
            return "permanent_failed"

        row.status = "PENDING"
        row.next_attempt_at = _compute_next_retry_at(
            row.attempt_count,
            retry_base_seconds,
            retry_max_seconds,
            now,
        )
        db.commit()
        return "retry_scheduled"
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _process_result(
    session_factory: Callable[[], Session],
    *,
    result_id: UUID,
    notification_provider: str,
    notification_max_attempts: int,
    retry_base_seconds: float,
    retry_max_seconds: float,
    now: datetime,
) -> str:
    from app.services.incident_evaluator import evaluate_completed_check

    db = session_factory()
    try:
        row = db.get(MonitorResultProcessing, result_id)
        if row is None:
            return "missing"
        if row.status != "PROCESSING":
            return "skipped"

        monitor_id = row.monitor_id
        evaluate_completed_check(
            db,
            monitor_id,
            result_id,
            notification_provider=notification_provider,
            notification_max_attempts=notification_max_attempts,
        )
        return "completed"
    except Exception as exc:
        logger.exception("Post-check processing failed for result %s", result_id)
        try:
            db.rollback()
        except Exception:
            logger.exception("Failed to roll back post-check processing session")
        return _schedule_retry(
            session_factory,
            result_id=result_id,
            error=exc,
            retry_base_seconds=retry_base_seconds,
            retry_max_seconds=retry_max_seconds,
            now=now,
        )
    finally:
        db.close()


def process_available_result_processing(
    session_factory: Callable[[], Session],
    *,
    batch_size: int,
    stale_timeout_seconds: float,
    retry_base_seconds: float,
    retry_max_seconds: float,
    notification_provider: str = "dry-run",
    notification_max_attempts: int = 5,
    now: datetime | None = None,
) -> list[str]:
    current_time = now or datetime.now(timezone.utc)
    db = session_factory()
    try:
        result_ids = claim_due_result_processing(
            db,
            batch_size=batch_size,
            stale_timeout_seconds=stale_timeout_seconds,
            now=current_time,
        )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

    outcomes: list[str] = []
    for result_id in result_ids:
        try:
            outcome = _process_result(
                session_factory,
                result_id=result_id,
                notification_provider=notification_provider,
                notification_max_attempts=notification_max_attempts,
                retry_base_seconds=retry_base_seconds,
                retry_max_seconds=retry_max_seconds,
                now=current_time,
            )
        except Exception:
            logger.exception(
                "Unexpected failure finalizing post-check processing for %s",
                result_id,
            )
            outcome = "error"
        outcomes.append(outcome)
    return outcomes


class ResultProcessingWorker:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        *,
        poll_interval_seconds: float,
        batch_size: int,
        stale_timeout_seconds: float,
        retry_base_seconds: float,
        retry_max_seconds: float,
        notification_provider: str,
        notification_max_attempts: int,
    ) -> None:
        self.session_factory = session_factory
        self.poll_interval_seconds = poll_interval_seconds
        self.batch_size = batch_size
        self.stale_timeout_seconds = stale_timeout_seconds
        self.retry_base_seconds = retry_base_seconds
        self.retry_max_seconds = retry_max_seconds
        self.notification_provider = notification_provider
        self.notification_max_attempts = notification_max_attempts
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
            name="result-processing-worker",
            daemon=True,
        )
        self._thread.start()

    def stop(self, *, timeout_seconds: float = 30.0) -> bool:
        self._stop_event.set()
        thread = self._thread
        if (
            thread is not None
            and thread is not threading.current_thread()
            and thread.is_alive()
        ):
            thread.join(timeout=timeout_seconds)
            if thread.is_alive():
                logger.warning(
                    "Post-check result processing worker did not stop within %.1fs timeout",
                    timeout_seconds,
                )
                return False
        self._thread = None
        return True

    def run_once(self) -> list[str]:
        return process_available_result_processing(
            self.session_factory,
            batch_size=self.batch_size,
            stale_timeout_seconds=self.stale_timeout_seconds,
            retry_base_seconds=self.retry_base_seconds,
            retry_max_seconds=self.retry_max_seconds,
            notification_provider=self.notification_provider,
            notification_max_attempts=self.notification_max_attempts,
        )

    def _run_loop(self) -> None:
        if self._stop_event.wait(min(60.0, self.poll_interval_seconds)):
            return
        while not self._stop_event.is_set():
            try:
                self.run_once()
            except Exception:
                logger.exception("Post-check processing iteration failed")
            self._stop_event.wait(self.poll_interval_seconds)
