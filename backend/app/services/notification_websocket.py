import asyncio
import json
import logging
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from fastapi import WebSocket

from app.core.config import settings
from app.models.notification import NotificationEvent
from app.schemas.analytics import MonitorCheckMessage
from app.schemas.notification import (
    NotificationCreatedPayload,
    NotificationReadMessage,
    NotificationReadPayload,
    NotificationsReadAllMessage,
    NotificationWebSocketMessage,
)
from app.schemas.realtime import (
    IncidentChangedEvent,
    MonitorConfigEvent,
    MonitorHealthChangedEvent,
    NotificationUpdatedEvent,
)
from app.services.notification_delivery import sanitize_error_message


logger = logging.getLogger(__name__)

_TEARDOWN_TIMEOUT_SECONDS = 1.0


class DuplicateWebSocketRegistrationError(RuntimeError):
    pass


@dataclass(eq=False)
class _Connection:
    user_id: UUID
    websocket: WebSocket
    queue: asyncio.Queue[str]
    sender_task: asyncio.Task[None] | None = None
    receiver_task: asyncio.Task[None] | None = None
    close_started: bool = False
    close_complete: asyncio.Event = field(default_factory=asyncio.Event)
    close_succeeded: bool = False
    cleanup_task: asyncio.Task[None] | None = None


class NotificationConnectionManager:
    def __init__(
        self,
        *,
        max_connections_per_user: int,
        max_global_connections: int = 200,
        queue_size: int = 50,
    ) -> None:
        if max_connections_per_user < 1:
            raise ValueError("max_connections_per_user must be at least one")
        if max_global_connections < 1:
            raise ValueError("max_global_connections must be at least one")
        if queue_size < 1:
            raise ValueError("queue_size must be at least one")

        self.max_connections_per_user = max_connections_per_user
        self.max_global_connections = max_global_connections
        self.queue_size = queue_size
        self._connections: dict[UUID, set[_Connection]] = {}
        self._websocket_connections: dict[int, _Connection] = {}
        self._lock = threading.RLock()
        self._loop: asyncio.AbstractEventLoop | None = None
        # close_all() blocks registrations until shutdown completes; a later
        # lifespan startup may bind a fresh loop before this manager is reused.
        self._closing = False
        self._shutdown_task: asyncio.Task[None] | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        with self._lock:
            if self._closing:
                raise RuntimeError("Notification WebSocket manager is shut down")
            self._loop = loop

    def connection_count(self, user_id: UUID) -> int:
        with self._lock:
            return len(self._connections.get(user_id, ()))

    def total_connection_count(self) -> int:
        with self._lock:
            return sum(len(connections) for connections in self._connections.values())

    async def register(
        self,
        user_id: UUID,
        websocket: WebSocket,
        *,
        initial_messages: Sequence[dict[str, Any]] | None = None,
    ) -> _Connection | None:
        loop = asyncio.get_running_loop()

        with self._lock:
            if self._closing:
                return None
            self._loop = loop
            websocket_identity = id(websocket)
            if websocket_identity in self._websocket_connections:
                raise DuplicateWebSocketRegistrationError(
                    "WebSocket is already registered"
                )

            total = sum(
                len(connections) for connections in self._connections.values()
            )
            if total >= self.max_global_connections:
                return None

            connections = self._connections.setdefault(user_id, set())
            if len(connections) >= self.max_connections_per_user:
                return None

            connection = _Connection(
                user_id=user_id,
                websocket=websocket,
                queue=asyncio.Queue(maxsize=self.queue_size),
            )
            for message in initial_messages or ():
                payload = message if isinstance(message, str) else json.dumps(message)
                try:
                    connection.queue.put_nowait(payload)
                except asyncio.QueueFull:
                    logger.warning("Notification WebSocket initial queue overflow")
                    return None
            connections.add(connection)
            self._websocket_connections[websocket_identity] = connection

        try:
            connection.sender_task = loop.create_task(self._sender(connection))
        except Exception:
            with self._lock:
                connections = self._connections.get(user_id)
                if connections is not None:
                    connections.discard(connection)
                    if not connections:
                        self._connections.pop(user_id, None)
                self._websocket_connections.pop(websocket_identity, None)
            raise
        logger.debug(
            "Notification WebSocket connection registered: total_connections=%s",
            self.total_connection_count(),
        )
        return connection

    async def unregister(
        self,
        user_id: UUID,
        websocket: WebSocket,
        *,
        code: int = 1000,
        reason: str = "Connection closed",
    ) -> None:
        connection = self._remove_connection(user_id, websocket)
        if connection is not None:
            await self.close_connection(connection, code=code, reason=reason)

    async def serve_connection(self, connection: _Connection) -> None:
        receiver_task = asyncio.create_task(self._receiver(connection))
        connection.receiver_task = receiver_task

        try:
            tasks = [
                task
                for task in (connection.sender_task, receiver_task)
                if task is not None
            ]
            done, _pending = await asyncio.wait(
                tasks,
                return_when=asyncio.FIRST_COMPLETED,
            )
            for task in done:
                if task.cancelled():
                    continue
                exc = task.exception()
                if exc is not None:
                    logger.debug(
                        "Notification WebSocket supervised task stopped: %s", exc
                    )
        except asyncio.CancelledError:
            raise
        finally:
            await self.close_connection(
                connection,
                code=1000,
                reason="Connection closed",
            )

    async def close_all(self) -> None:
        current = asyncio.current_task()
        with self._lock:
            if self._shutdown_task is None or self._shutdown_task.done():
                self._closing = True
                self._loop = None
                connections = list(self._websocket_connections.values())
                self._shutdown_task = asyncio.create_task(
                    self._run_shutdown(connections)
                )
            shutdown_task = self._shutdown_task

        if current is shutdown_task:
            return

        try:
            await asyncio.shield(shutdown_task)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("Notification WebSocket shutdown wait failed")

    async def _run_shutdown(self, connections: list[_Connection]) -> None:
        try:
            if connections:
                await asyncio.gather(
                    *(
                        self.close_connection(
                            connection,
                            code=1013,
                            reason="Server shutting down",
                        )
                        for connection in connections
                    ),
                    return_exceptions=True,
                )
        finally:
            with self._lock:
                self._connections.clear()
                self._websocket_connections.clear()
                self._closing = False
                self._shutdown_task = None

    def publish_to_user(self, user_id: UUID, message: dict[str, Any]) -> bool:
        loop = self._loop
        if loop is None or loop.is_closed():
            logger.debug("Notification WebSocket publish skipped: loop unavailable")
            return False

        logger.debug(
            "Notification WebSocket publish scheduled: type=%s connections=%s",
            message.get("type"),
            self.connection_count(user_id),
        )
        def schedule_enqueue() -> None:
            coroutine = self._enqueue_for_user(user_id, message)
            try:
                loop.create_task(coroutine)
            except RuntimeError:
                coroutine.close()
                logger.debug("Notification WebSocket publish callback skipped")

        try:
            loop.call_soon_threadsafe(schedule_enqueue)
            return True
        except RuntimeError:
            logger.debug("Notification WebSocket publish scheduling failed")
            return False

    async def publish_to_user_async(
        self,
        user_id: UUID,
        message: dict[str, Any],
    ) -> None:
        await self._enqueue_for_user(user_id, message)

    def _remove_connection(
        self,
        user_id: UUID,
        websocket: WebSocket,
    ) -> _Connection | None:
        with self._lock:
            connections = self._connections.get(user_id)
            if not connections:
                return None

            connection = next(
                (item for item in connections if item.websocket is websocket),
                None,
            )
            if connection is None:
                return None

            connections.remove(connection)
            if not connections:
                self._connections.pop(user_id, None)
            return connection

    async def close_connection(
        self,
        connection: _Connection,
        *,
        code: int,
        reason: str,
    ) -> None:
        current = asyncio.current_task()
        with self._lock:
            cleanup_task = connection.cleanup_task
            if cleanup_task is None:
                connection.close_started = True
                cleanup_task = asyncio.create_task(
                    self._cleanup_connection(connection, code=code, reason=reason)
                )
                connection.cleanup_task = cleanup_task

        if current is cleanup_task:
            return

        try:
            await asyncio.shield(cleanup_task)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.debug("Notification WebSocket cleanup wait failed")

    async def _cleanup_connection(
        self,
        connection: _Connection,
        *,
        code: int,
        reason: str,
    ) -> None:
        try:
            self._remove_connection(connection.user_id, connection.websocket)
            await self._cancel_tasks(connection)
            self._drain_queue(connection)
            try:
                await asyncio.wait_for(
                    connection.websocket.close(code=code, reason=reason),
                    timeout=_TEARDOWN_TIMEOUT_SECONDS,
                )
                connection.close_succeeded = True
            except asyncio.CancelledError:
                logger.warning("Notification WebSocket cleanup cancelled before close completed")
            except Exception:
                logger.debug("Notification WebSocket close failed")
        except asyncio.CancelledError:
            logger.warning("Notification WebSocket cleanup cancelled")
        except Exception:
            logger.exception("Notification WebSocket cleanup failed")
        finally:
            connection.close_complete.set()
            with self._lock:
                identity = id(connection.websocket)
                if self._websocket_connections.get(identity) is connection:
                    self._websocket_connections.pop(identity, None)

    async def _cancel_tasks(self, connection: _Connection) -> None:
        current = asyncio.current_task()
        tasks = [
            task
            for task in (connection.sender_task, connection.receiver_task)
            if task is not None and task is not current and not task.done()
        ]
        for task in tasks:
            task.cancel()

        if not tasks:
            return

        try:
            await asyncio.wait_for(
                asyncio.gather(*tasks, return_exceptions=True),
                timeout=_TEARDOWN_TIMEOUT_SECONDS,
            )
        except asyncio.TimeoutError:
            logger.warning("Notification WebSocket teardown timed out waiting for tasks")
            for task in tasks:
                if not task.done():
                    task.add_done_callback(self._record_teardown_task)
        except asyncio.CancelledError:
            logger.warning("Notification WebSocket teardown interrupted by cancellation")
            for task in tasks:
                if not task.done():
                    task.add_done_callback(self._record_teardown_task)

    def _record_teardown_task(self, task: asyncio.Task[None]) -> None:
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.debug("Notification WebSocket lingering teardown task failed: %s", exc)

    def _drain_queue(self, connection: _Connection) -> None:
        while True:
            try:
                connection.queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            connection.queue.task_done()

    def _enqueue_control(self, connection: _Connection, message: dict[str, Any]) -> None:
        try:
            connection.queue.put_nowait(json.dumps(message))
        except asyncio.QueueFull:
            logger.debug("Notification WebSocket control message dropped")

    async def _enqueue_for_user(self, user_id: UUID, message: dict[str, Any]) -> None:
        payload = json.dumps(message)

        with self._lock:
            connections = list(self._connections.get(user_id, ()))

        overflowed: list[_Connection] = []
        for connection in connections:
            try:
                connection.queue.put_nowait(payload)
            except asyncio.QueueFull:
                overflowed.append(connection)

        if overflowed:
            for connection in overflowed:
                try:
                    connection.queue.get_nowait()
                    connection.queue.task_done()
                except asyncio.QueueEmpty:
                    pass
                try:
                    connection.queue.put_nowait(payload)
                except asyncio.QueueFull:
                    logger.warning(
                        "Notification WebSocket queue still full after dropping oldest message for user %s",
                        user_id,
                    )
                    await self.close_connection(
                        connection,
                        code=1013,
                        reason="Queue overflow",
                    )

    async def _sender(self, connection: _Connection) -> None:
        try:
            while not connection.close_started:
                payload = await connection.queue.get()
                if connection.close_started:
                    connection.queue.task_done()
                    return
                await connection.websocket.send_text(payload)
                connection.queue.task_done()
        except asyncio.CancelledError:
            if not connection.close_started:
                await self.close_connection(
                    connection,
                    code=1011,
                    reason="Sender cancelled",
                )
            raise
        except Exception:
            logger.debug("Notification WebSocket sender stopped")
            if not connection.close_started:
                await self.close_connection(
                    connection,
                    code=1011,
                    reason="Sender failed",
                )

    async def _receiver(self, connection: _Connection) -> None:
        loop = asyncio.get_running_loop()
        last_activity = loop.time()
        ping_interval = settings.notification_ws_ping_interval_seconds

        while not connection.close_started:
            try:
                message = await asyncio.wait_for(
                    connection.websocket.receive(),
                    timeout=ping_interval,
                )
            except asyncio.TimeoutError:
                if loop.time() - last_activity > ping_interval * 3:
                    await self.close_connection(
                        connection,
                        code=1001,
                        reason="Heartbeat timeout",
                    )
                    return
                self._enqueue_control(connection, {"type": "ping"})
                continue
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.debug("Notification WebSocket receiver stopped")
                if not connection.close_started:
                    await self.close_connection(
                        connection,
                        code=1011,
                        reason="Receiver failed",
                    )
                return

            if message.get("type") == "websocket.disconnect":
                return

            text = message.get("text")
            if not isinstance(text, str):
                continue
            if (
                len(text.encode("utf-8"))
                > settings.notification_ws_max_message_bytes
            ):
                await self.close_connection(
                    connection,
                    code=4409,
                    reason="Message too large",
                )
                return
            try:
                payload = json.loads(text)
            except ValueError:
                continue
            if isinstance(payload, dict) and payload.get("type") == "pong":
                last_activity = loop.time()


notification_manager = NotificationConnectionManager(
    max_connections_per_user=settings.notification_ws_max_connections_per_user,
    max_global_connections=settings.notification_ws_global_max_connections,
    queue_size=settings.notification_ws_queue_size,
)


def publish_notification_event(
    event: NotificationEvent,
    *,
    failure_threshold: int | None = None,
    consecutive_failures: int | None = None,
    recovery_threshold: int | None = None,
    consecutive_successes: int | None = None,
) -> bool:
    try:
        message = NotificationWebSocketMessage(
            notification=NotificationCreatedPayload(
                id=event.id,
                event_type=event.event_type,
                incident_id=event.incident_id,
                monitor_id=event.monitor_id,
                created_at=event.created_at,
                monitor_name=event.monitor_name,
                failure_reason=event.failure_reason,
                failure_threshold=failure_threshold,
                consecutive_failures=consecutive_failures,
                recovery_threshold=recovery_threshold,
                consecutive_successes=consecutive_successes,
            )
        ).model_dump(mode="json")
        return notification_manager.publish_to_user(event.user_id, message)
    except Exception:
        logger.exception("Notification WebSocket broadcast failed")
        return False


def publish_notification_read_event(
    user_id: UUID,
    notification_id: UUID,
    read_at: datetime,
    unread_count: int,
) -> bool:
    try:
        message = NotificationReadMessage(
            notification=NotificationReadPayload(
                id=notification_id,
                read_at=read_at,
                unread_count=unread_count,
            )
        ).model_dump(mode="json")
        return notification_manager.publish_to_user(user_id, message)
    except Exception:
        logger.exception("Notification read WebSocket broadcast failed")
        return False


def publish_notifications_read_all_event(
    user_id: UUID,
    notification_ids: list[UUID],
    read_at: datetime,
    unread_count: int,
) -> bool:
    try:
        message = NotificationsReadAllMessage(
            notification_ids=notification_ids,
            read_at=read_at,
            unread_count=unread_count,
        ).model_dump(mode="json")
        return notification_manager.publish_to_user(user_id, message)
    except Exception:
        logger.exception("Notifications read-all WebSocket broadcast failed")
        return False


def publish_monitor_check_event(
    user_id: UUID,
    *,
    result_id: UUID,
    monitor_id: UUID,
    monitor_name: str,
    checked_at: datetime | None,
    is_success: bool,
    status_code: int | None,
    response_time_ms: int,
    error_message: str | None,
) -> bool:
    try:
        message = MonitorCheckMessage(
            data={
                "event_id": result_id,
                "monitor_id": monitor_id,
                "monitor_name": monitor_name,
                "checked_at": checked_at or datetime.now(timezone.utc),
                "is_success": is_success,
                "status_code": status_code,
                "response_time_ms": response_time_ms,
                "error_message": sanitize_error_message(error_message),
            }
        ).model_dump(mode="json")
        return notification_manager.publish_to_user(user_id, message)
    except Exception:
        logger.exception("Monitor check WebSocket broadcast failed")
        return False


def _publish_realtime_event(user_id: UUID, message: object) -> bool:
    try:
        return notification_manager.publish_to_user(
            user_id,
            message.model_dump(mode="json"),
        )
    except Exception:
        logger.exception("Real-time WebSocket broadcast failed")
        return False


def publish_monitor_config_event(
    user_id: UUID,
    *,
    action: str,
    monitor_id: UUID,
    monitor_name: str,
    status: str,
    interval: int,
    failure_threshold: int,
    recovery_threshold: int,
) -> bool:
    return _publish_realtime_event(
        user_id,
        MonitorConfigEvent(
            event_id=uuid4(),
            occurred_at=datetime.now(timezone.utc),
            type=f"monitor.{action}",
            monitor_id=monitor_id,
            monitor_name=monitor_name,
            status=status,
            interval=interval,
            failure_threshold=failure_threshold,
            recovery_threshold=recovery_threshold,
        ),
    )


def publish_monitor_health_event(
    user_id: UUID,
    *,
    monitor_id: UUID,
    monitor_name: str,
    health: str,
    reason: str,
    check_id: UUID | None = None,
    incident_id: UUID | None = None,
    open_incidents: int = 0,
    occurred_at: datetime | None = None,
) -> bool:
    return _publish_realtime_event(
        user_id,
        MonitorHealthChangedEvent(
            event_id=uuid4(),
            occurred_at=occurred_at or datetime.now(timezone.utc),
            monitor_id=monitor_id,
            monitor_name=monitor_name,
            health=health,
            reason=reason,
            check_id=check_id,
            incident_id=incident_id,
            open_incidents=open_incidents,
        ),
    )


def publish_incident_event(
    user_id: UUID,
    *,
    action: str,
    incident_id: UUID,
    monitor_id: UUID,
    monitor_name: str,
    status: str,
    opened_at: datetime,
    resolved_at: datetime | None = None,
    failure_reason: str | None = None,
    check_id: UUID | None = None,
) -> bool:
    return _publish_realtime_event(
        user_id,
        IncidentChangedEvent(
            event_id=uuid4(),
            occurred_at=resolved_at or opened_at,
            type=f"incident.{action}",
            incident_id=incident_id,
            monitor_id=monitor_id,
            monitor_name=monitor_name,
            status=status,
            opened_at=opened_at,
            resolved_at=resolved_at,
            failure_reason=sanitize_error_message(failure_reason),
            check_id=check_id,
        ),
    )


def publish_notification_updated_event(
    user_id: UUID,
    *,
    notification_id: UUID,
    delivery_id: UUID,
    status: str,
    attempt_count: int,
    max_attempts: int,
    delivered_at: datetime | None = None,
    next_retry_at: datetime | None = None,
    occurred_at: datetime | None = None,
) -> bool:
    return _publish_realtime_event(
        user_id,
        NotificationUpdatedEvent(
            event_id=uuid4(),
            occurred_at=occurred_at or datetime.now(timezone.utc),
            notification_id=notification_id,
            delivery_id=delivery_id,
            status=status,
            attempt_count=attempt_count,
            max_attempts=max_attempts,
            delivered_at=delivered_at,
            next_retry_at=next_retry_at,
        ),
    )
