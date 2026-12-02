import logging
import threading
from typing import Callable

from sqlalchemy.orm import Session

from app.services.notification_delivery import process_available_deliveries
from app.services.notification_providers import NotificationProvider


logger = logging.getLogger(__name__)


class NotificationDispatcher:
    def __init__(
        self,
        session_factory: Callable[[], Session],
        provider: NotificationProvider,
        poll_interval_seconds: float,
        batch_size: int,
        stale_timeout_seconds: float,
        retry_base_seconds: float,
        retry_max_seconds: float,
    ):
        self.session_factory = session_factory
        self.provider = provider
        self.poll_interval_seconds = poll_interval_seconds
        self.batch_size = batch_size
        self.stale_timeout_seconds = stale_timeout_seconds
        self.retry_base_seconds = retry_base_seconds
        self.retry_max_seconds = retry_max_seconds

        self._stop_event = threading.Event()
        self._condition = threading.Condition()
        self._processing = False
        self._thread: threading.Thread | None = None

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        with self._condition:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(
                target=self._run_loop,
                name="notification-dispatcher",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        with self._condition:
            self._condition.notify_all()

        thread = self._thread
        if (
            thread is not None
            and thread is not threading.current_thread()
            and thread.is_alive()
        ):
            thread.join(timeout=30)

    def wait_for_idle(self, timeout: float | None = None) -> bool:
        with self._condition:
            while self._processing:
                if not self._condition.wait(timeout):
                    return False
            return True

    def run_once(self) -> int:
        with self._condition:
            if self._processing:
                return 0
            self._processing = True

        try:
            outcomes = process_available_deliveries(
                self.session_factory,
                self.provider,
                batch_size=self.batch_size,
                stale_timeout_seconds=self.stale_timeout_seconds,
                retry_base_seconds=self.retry_base_seconds,
                retry_max_seconds=self.retry_max_seconds,
            )
            return len(outcomes)
        finally:
            with self._condition:
                self._processing = False
                self._condition.notify_all()

    def _run_loop(self) -> None:
        while not self._stop_event.wait(self.poll_interval_seconds):
            try:
                self.run_once()
            except Exception:
                logger.exception("Notification delivery polling iteration failed")
