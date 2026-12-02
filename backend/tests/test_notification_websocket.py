import asyncio
import json
import queue
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from starlette.websockets import WebSocketDisconnect

from app.api.notifications import get_websocket_auth_session_factory
from app.core.config import settings
from app.core.security import create_access_token, decode_access_token
from app.main import app, lifespan
from app.models.notification import NotificationEvent
from app.models.user import User
from app.services import notification_websocket
from app.services.notification_websocket import (
    DuplicateWebSocketRegistrationError,
    NotificationConnectionManager,
    notification_manager,
)
from tests.test_database import TestSessionLocal
from tests.test_notifications_api import _auth_user, _event, _incident, _monitor

WS_PATH = "/api/v1/notifications/ws"


@pytest.fixture
def websocket_client(authenticated_client, db_session):
    def session_factory_dependency():
        def session_factory():
            return TestSessionLocal(
                bind=db_session.get_bind(),
                join_transaction_mode="create_savepoint",
            )

        return session_factory

    app.dependency_overrides[get_websocket_auth_session_factory] = (
        session_factory_dependency
    )
    yield authenticated_client
    app.dependency_overrides.pop(get_websocket_auth_session_factory, None)


def _auth_message(token):
    return json.dumps({"type": "auth", "token": token})


def _push_message():
    return {
        "type": "notification.created",
        "notification": {
            "id": str(uuid4()),
            "event_type": "INCIDENT_OPENED",
            "incident_id": str(uuid4()),
            "monitor_id": str(uuid4()),
            "created_at": "2026-11-25T10:00:00Z",
        },
    }


def _connect_and_authenticate(client, token):
    context = client.websocket_connect(WS_PATH)
    session = context.__enter__()
    session.send_text(_auth_message(token))
    assert session.receive_json() == {"type": "auth_ok"}
    return context, session


class _TrackingSession:
    def __init__(self, inner):
        self._inner = inner
        self.closed = False

    def get(self, model, identity):
        return self._inner.get(model, identity)

    def rollback(self):
        self._inner.rollback()

    def close(self):
        self.closed = True
        self._inner.close()


class _FailingSession:
    def get(self, model, identity):
        raise SQLAlchemyError("database unavailable")

    def close(self):
        return None


class _FailingCloseSession:
    def get(self, model, identity):
        return object()

    def close(self):
        raise RuntimeError("close failed")


class _UnknownUserFailingCloseSession:
    def get(self, model, identity):
        return None

    def close(self):
        raise RuntimeError("close failed")


class _ControlledLoop:
    def __init__(self, now=0.0):
        self.now = now

    def time(self):
        return self.now


class AsyncFakeWebSocket:
    def __init__(self, receive_factory=None, send_hook=None):
        self.sent = []
        self.closed = False
        self.close_code = None
        self.close_reason = None
        self._receive_factory = receive_factory or self._blocked_receive
        self._send_hook = send_hook

    @staticmethod
    async def _blocked_receive(_socket):
        await asyncio.Event().wait()

    async def receive(self):
        return await self._receive_factory(self)

    async def send_text(self, payload):
        self.sent.append(payload)
        if self._send_hook is not None:
            await self._send_hook(self, payload)

    async def close(self, code=1000, reason=""):
        self.closed = True
        self.close_code = code
        self.close_reason = reason


class _RecordingManager:
    def __init__(self):
        self.calls = []

    def publish_to_user(self, user_id, message):
        self.calls.append((user_id, message))
        return True


def _receive_reader(session):
    box = queue.Queue()

    def read():
        try:
            box.put(("ok", session.receive_json()))
        except Exception as exc:
            box.put(("error", exc))

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    return box, thread


def _wait_for(box, timeout=0.2):
    try:
        return box.get(timeout=timeout)
    except queue.Empty:
        return "timeout", None


async def _wait_until(predicate, timeout=1.0):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while not predicate():
        if loop.time() >= deadline:
            raise AssertionError("condition not met before deadline")
        await asyncio.sleep(0)


def _assert_connection_clean(manager, connection, socket, user_id):
    assert manager.connection_count(user_id) == 0
    assert manager.total_connection_count() == 0
    assert connection.close_complete.is_set()
    assert socket.closed is True
    assert connection.sender_task is None or connection.sender_task.done()
    assert connection.receiver_task is None or connection.receiver_task.done()


def _assert_manager_idle(manager):
    assert manager._closing is False
    assert manager._loop is None
    assert not manager._connections
    assert not manager._websocket_connections
    assert manager._shutdown_task is None


def test_authenticated_connection_registers_and_cleans_up(websocket_client):
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]
    user_id = decode_access_token(token)

    context, session = _connect_and_authenticate(websocket_client, token)
    assert notification_manager.connection_count(user_id) == 1

    session.close()
    context.__exit__(None, None, None)

    deadline = time.monotonic() + 2
    while notification_manager.connection_count(user_id) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert notification_manager.connection_count(user_id) == 0


def test_authentication_session_is_closed_before_long_lived_lifecycle(
    websocket_client,
    db_session,
):
    tracker = None

    def session_factory_dependency():
        def session_factory():
            nonlocal tracker
            session = TestSessionLocal(
                bind=db_session.get_bind(),
                join_transaction_mode="create_savepoint",
            )
            tracker = _TrackingSession(session)
            return tracker

        return session_factory

    app.dependency_overrides[get_websocket_auth_session_factory] = (
        session_factory_dependency
    )
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]

    context, session = _connect_and_authenticate(websocket_client, token)
    assert tracker is not None
    assert tracker.closed is True
    session.close()
    context.__exit__(None, None, None)


def test_database_failure_during_authentication_fails_closed(websocket_client):
    app.dependency_overrides[get_websocket_auth_session_factory] = (
        lambda: lambda: _FailingSession()
    )
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]

    with websocket_client.websocket_connect(WS_PATH) as session:
        session.send_text(_auth_message(token))
        with pytest.raises(WebSocketDisconnect) as exc:
            session.receive_json()
        assert exc.value.code == 1011

    assert notification_manager.total_connection_count() == 0


def test_expired_token_is_rejected(websocket_client):
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]
    user_id = decode_access_token(token)
    now = datetime.now(timezone.utc)
    expired = jwt.encode(
        {
            "sub": str(user_id),
            "iat": now - timedelta(minutes=10),
            "exp": now - timedelta(minutes=5),
        },
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )

    with websocket_client.websocket_connect(WS_PATH) as session:
        session.send_text(_auth_message(expired))
        with pytest.raises(WebSocketDisconnect) as exc:
            session.receive_json()
        assert exc.value.code == 4401

    assert notification_manager.total_connection_count() == 0


def test_missing_authentication_message_does_not_register(websocket_client):
    with websocket_client.websocket_connect(WS_PATH):
        pass

    assert notification_manager.total_connection_count() == 0


def test_disallowed_origin_is_rejected(authenticated_client):
    allowed = settings.comma_list(settings.allowed_origins)[0]
    malicious_origin = f"{allowed}.evil.example"

    with pytest.raises(WebSocketDisconnect) as exc:
        with authenticated_client.websocket_connect(
            WS_PATH,
            headers={"origin": malicious_origin},
        ):
            pass

    assert exc.value.code == 1008
    assert notification_manager.total_connection_count() == 0


def test_invalid_authentication_is_rejected_without_registration(authenticated_client):
    with authenticated_client.websocket_connect(WS_PATH) as session:
        session.send_text(_auth_message("invalid-token-value"))
        with pytest.raises(WebSocketDisconnect) as exc:
            session.receive_json()
        assert exc.value.code == 4401

    assert notification_manager.total_connection_count() == 0


def test_malformed_authentication_is_rejected(authenticated_client):
    with authenticated_client.websocket_connect(WS_PATH) as session:
        session.send_text("{not-json")
        with pytest.raises(WebSocketDisconnect) as exc:
            session.receive_json()
        assert exc.value.code == 4400

    with authenticated_client.websocket_connect(WS_PATH) as session:
        session.send_text(json.dumps({"type": "auth", "token": 123}))
        with pytest.raises(WebSocketDisconnect) as exc:
            session.receive_json()
        assert exc.value.code == 4400

    assert notification_manager.total_connection_count() == 0


def test_authentication_timeout(authenticated_client, monkeypatch):
    monkeypatch.setattr(settings, "notification_ws_auth_timeout_seconds", 0.05)

    with authenticated_client.websocket_connect(WS_PATH) as session:
        with pytest.raises(WebSocketDisconnect) as exc:
            session.receive_json()
        assert exc.value.code == 4408

    assert notification_manager.total_connection_count() == 0


def test_post_auth_malformed_message_does_not_break_delivery(websocket_client):
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]
    context, session = _connect_and_authenticate(websocket_client, token)

    session.send_text("{bad-after-auth")
    session.send_json({"type": "unknown"})

    message = _push_message()
    assert notification_manager.publish_to_user(decode_access_token(token), message)
    assert session.receive_json() == message

    context.__exit__(None, None, None)


def test_multiple_connections_for_one_user_receive_same_signal(websocket_client, db_session):
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]
    user_id = _auth_user(db_session).id

    first_context, first = _connect_and_authenticate(websocket_client, token)
    second_context, second = _connect_and_authenticate(websocket_client, token)
    assert notification_manager.connection_count(user_id) == 2

    message = _push_message()
    assert notification_manager.publish_to_user(user_id, message)
    assert first.receive_json() == message
    assert second.receive_json() == message

    first_context.__exit__(None, None, None)
    second_context.__exit__(None, None, None)
    assert notification_manager.connection_count(user_id) == 0


def test_no_cross_user_delivery(websocket_client, db_session):
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]
    user_id = _auth_user(db_session).id
    other = User(id=uuid4(), email=f"ws-other-{uuid4()}@example.com", password_hash="x")
    db_session.add(other)
    db_session.flush()

    owner_context, owner = _connect_and_authenticate(websocket_client, token)
    other_context, other_session = _connect_and_authenticate(
        websocket_client,
        create_access_token(other.id),
    )

    message = _push_message()
    assert notification_manager.publish_to_user(user_id, message)
    assert owner.receive_json() == message

    box, reader = _receive_reader(other_session)
    assert _wait_for(box)[0] == "timeout"

    other_message = _push_message()
    assert notification_manager.publish_to_user(other.id, other_message)
    status, received = _wait_for(box, timeout=2)
    assert status == "ok"
    assert received == other_message
    reader.join(timeout=2)

    owner_context.__exit__(None, None, None)
    other_context.__exit__(None, None, None)


def test_thread_safe_broadcast_reaches_websocket(websocket_client, db_session):
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]
    user_id = _auth_user(db_session).id
    context, session = _connect_and_authenticate(websocket_client, token)
    message = _push_message()

    thread = threading.Thread(
        target=notification_manager.publish_to_user,
        args=(user_id, message),
    )
    thread.start()
    thread.join(timeout=2)

    assert not thread.is_alive()
    assert session.receive_json() == message
    context.__exit__(None, None, None)


def test_connection_limit(websocket_client, monkeypatch):
    monkeypatch.setattr(notification_manager, "max_connections_per_user", 1)
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]

    first_context, _first = _connect_and_authenticate(websocket_client, token)

    with websocket_client.websocket_connect(WS_PATH) as second:
        second.send_text(_auth_message(token))
        with pytest.raises(WebSocketDisconnect) as exc:
            second.receive_json()
        assert exc.value.code == 1013

    first_context.__exit__(None, None, None)
    assert notification_manager.total_connection_count() == 0


def test_authentication_token_is_not_logged(authenticated_client, caplog):
    secret = "super-secret-ws-token-value"
    with authenticated_client.websocket_connect(WS_PATH) as session:
        session.send_text(_auth_message(secret))
        with pytest.raises(WebSocketDisconnect):
            session.receive_json()

    assert secret not in caplog.text


def test_default_queue_capacity_and_user_limit_are_preserved():
    assert settings.notification_ws_queue_size == 32
    assert settings.notification_ws_max_connections_per_user == 10
    assert notification_manager.queue_size == 32


def test_per_user_limit_is_ten():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=10)
        user_id = uuid4()
        sockets = [AsyncFakeWebSocket() for _ in range(10)]

        for socket in sockets:
            assert await manager.register(user_id, socket) is not None

        assert manager.connection_count(user_id) == 10
        assert await manager.register(user_id, AsyncFakeWebSocket()) is None

        await manager.close_all()
        assert manager.total_connection_count() == 0
        assert all(socket.closed for socket in sockets)
        assert all(socket.close_code == 1013 for socket in sockets)

    asyncio.run(scenario())


def test_sender_failure_cleans_up_registered_connection():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        gate = asyncio.Event()

        async def blocked_receive(_socket):
            await gate.wait()
            return {"type": "websocket.disconnect"}

        socket = AsyncFakeWebSocket(receive_factory=blocked_receive)
        connection = await manager.register(
            user_id,
            socket,
            initial_messages=[{"type": "auth_ok"}],
        )
        server = asyncio.create_task(manager.serve_connection(connection))

        await _wait_until(lambda: socket.sent == ['{"type": "auth_ok"}'])
        connection.sender_task.cancel()
        await _wait_until(lambda: connection.close_complete.is_set())
        await asyncio.wait_for(server, timeout=1)

        assert manager.connection_count(user_id) == 0
        assert socket.closed is True
        assert socket.close_code == 1011
        assert connection.receiver_task.done()
        assert connection.queue.empty()

    asyncio.run(scenario())


def test_receiver_failure_cancels_sender_and_cleans_up():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()

        async def failing_receive(_socket):
            raise RuntimeError("receiver failed")

        socket = AsyncFakeWebSocket(receive_factory=failing_receive)
        connection = await manager.register(user_id, socket)
        await manager.serve_connection(connection)

        assert manager.connection_count(user_id) == 0
        assert socket.closed is True
        assert socket.close_code == 1011
        assert connection.sender_task.cancelled()
        assert connection.queue.empty()

    asyncio.run(scenario())


def test_receiver_disconnect_cancels_sender_without_lingering_tasks():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()

        async def disconnect(_socket):
            return {"type": "websocket.disconnect"}

        socket = AsyncFakeWebSocket(receive_factory=disconnect)
        connection = await manager.register(
            user_id,
            socket,
            initial_messages=[{"type": "auth_ok"}],
        )
        await manager.serve_connection(connection)

        assert manager.connection_count(user_id) == 0
        assert socket.closed is True
        assert socket.close_code == 1000
        assert connection.sender_task.done()
        assert connection.receiver_task.done()
        assert connection.queue.empty()

    asyncio.run(scenario())


def test_server_close_and_repeated_cleanup_are_idempotent():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        connection = await manager.register(user_id, socket)
        server = asyncio.create_task(manager.serve_connection(connection))

        await manager.close_connection(connection, code=1013, reason="Unavailable")
        await asyncio.wait_for(server, timeout=1)
        await manager.close_connection(connection, code=1000, reason="Again")
        await manager.unregister(user_id, socket, code=1000, reason="Again")

        assert manager.connection_count(user_id) == 0
        assert socket.close_code == 1013
        assert connection.close_complete.is_set()

    asyncio.run(scenario())


def test_cancellation_during_serve_connection_cleans_up():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        connection = await manager.register(user_id, socket)
        server = asyncio.create_task(manager.serve_connection(connection))

        await _wait_until(lambda: connection.receiver_task is not None)
        server.cancel()
        with pytest.raises(asyncio.CancelledError):
            await server

        assert manager.connection_count(user_id) == 0
        assert socket.closed is True
        assert socket.close_code == 1000
        assert connection.sender_task.cancelled()
        assert connection.receiver_task.cancelled()

    asyncio.run(scenario())


def test_queue_overflow_drops_oldest_and_isolates_other_users():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=2)
        user_id = uuid4()
        other_user_id = uuid4()

        overloaded_socket = AsyncFakeWebSocket()
        connection = await manager.register(user_id, overloaded_socket)
        server = asyncio.create_task(manager.serve_connection(connection))

        other_socket = AsyncFakeWebSocket()
        other_connection = await manager.register(
            other_user_id,
            other_socket,
            initial_messages=[{"type": "auth_ok"}],
        )
        other_server = asyncio.create_task(manager.serve_connection(other_connection))

        await manager.publish_to_user_async(user_id, {"n": 1})
        await manager.publish_to_user_async(user_id, {"n": 2})
        await manager.publish_to_user_async(user_id, {"n": 3})

        await _wait_until(lambda: len(overloaded_socket.sent) >= 2)
        assert overloaded_socket.closed is False
        assert manager.connection_count(user_id) == 1

        sent_data = [json.loads(s) for s in overloaded_socket.sent]
        assert len(sent_data) == 2
        assert sent_data[0]["n"] == 2
        assert sent_data[1]["n"] == 3

        await _wait_until(lambda: other_socket.sent == ['{"type": "auth_ok"}'])
        assert manager.connection_count(other_user_id) == 1

        await manager.close_connection(connection, code=1000, reason="Done")
        await manager.close_connection(other_connection, code=1000, reason="Done")
        await asyncio.wait_for(server, timeout=1)
        await asyncio.wait_for(other_server, timeout=1)

    asyncio.run(scenario())


def test_manager_enforces_user_scoping_and_bounded_queues():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=2)

        first_user = uuid4()
        second_user = uuid4()
        first_socket = AsyncFakeWebSocket()
        second_socket = AsyncFakeWebSocket()
        other_socket = AsyncFakeWebSocket()

        first = await manager.register(first_user, first_socket)
        second = await manager.register(first_user, second_socket)
        other = await manager.register(second_user, other_socket)
        first_server = asyncio.create_task(manager.serve_connection(first))
        second_server = asyncio.create_task(manager.serve_connection(second))
        other_server = asyncio.create_task(manager.serve_connection(other))

        await manager.publish_to_user_async(first_user, {"n": 1})
        await manager.publish_to_user_async(first_user, {"n": 2})

        await _wait_until(lambda: first_socket.sent == ['{"n": 1}', '{"n": 2}'])
        await _wait_until(lambda: second_socket.sent == ['{"n": 1}', '{"n": 2}'])
        assert other_socket.sent == []

        await manager.close_connection(first, code=1000, reason="Done")
        assert manager.connection_count(first_user) == 1
        assert first_socket.closed is True

        await manager.close_all()
        assert manager.total_connection_count() == 0
        assert second_socket.closed is True
        assert other_socket.closed is True

        await asyncio.wait_for(first_server, timeout=1)
        await asyncio.wait_for(second_server, timeout=1)
        await asyncio.wait_for(other_server, timeout=1)

    asyncio.run(scenario())


def test_evaluator_broadcasts_opened_and_resolved_events(monkeypatch):
    from tests.test_notification_events import _cleanup, _eval, _record_result, _setup

    recorder = _RecordingManager()
    monkeypatch.setattr(notification_websocket, "notification_manager", recorder)

    user_id, monitor_id = _setup(failure_threshold=1, recovery_threshold=1)
    try:
        first = _record_result(
            monitor_id,
            success=False,
            checked_at=datetime.now(timezone.utc),
            error_message="HTTP 500",
        )
        assert _eval(monitor_id, first)[1] == "OPEN"

        second = _record_result(
            monitor_id,
            success=True,
            checked_at=datetime.now(timezone.utc),
        )
        assert _eval(monitor_id, second)[1] == "RESOLVED"

        notification_calls = [
            call
            for call in recorder.calls
            if call[1].get("type", "").startswith("notification.")
        ]
        incident_calls = [
            call
            for call in recorder.calls
            if call[1].get("type", "").startswith("incident.")
        ]
        health_calls = [
            call
            for call in recorder.calls
            if call[1].get("type") == "monitor.health.changed"
        ]

        assert [
            call[1]["notification"]["event_type"] for call in notification_calls
        ] == ["INCIDENT_OPENED", "INCIDENT_RESOLVED"]
        assert all(call[0] == user_id for call in recorder.calls)
        assert all(
            set(call[1]) == {"type", "notification"} for call in notification_calls
        )
        assert all(
            set(call[1]["notification"])
            == {
                "id",
                "event_type",
                "incident_id",
                "monitor_id",
                "created_at",
                "monitor_name",
                "failure_reason",
                "failure_threshold",
                "consecutive_failures",
                "recovery_threshold",
                "consecutive_successes",
            }
            for call in notification_calls
        )
        assert [
            call[1]["notification"]["monitor_name"] for call in notification_calls
        ] == ["Notify Monitor", "Notify Monitor"]
        assert notification_calls[0][1]["notification"]["consecutive_failures"] == 1
        assert notification_calls[1][1]["notification"]["consecutive_successes"] == 1
        assert [call[1]["type"] for call in incident_calls] == [
            "incident.opened",
            "incident.resolved",
        ]
        assert [call[1]["health"] for call in health_calls] == [
            "unhealthy",
            "healthy",
        ]
        assert all(call[1]["reason"] == "incident" for call in health_calls)
        assert all(
            set(call[1])
            == {
                "event_id",
                "occurred_at",
                "schema_version",
                "type",
                "monitor_id",
                "monitor_name",
                "health",
                "reason",
                "incident_id",
                "check_id",
                "open_incidents",
            }
            for call in health_calls
        )
    finally:
        _cleanup(user_id)


def test_evaluator_publishes_check_health_without_incident_transition(monkeypatch):
    from tests.test_notification_events import _cleanup, _eval, _record_result, _setup

    recorder = _RecordingManager()
    monkeypatch.setattr(notification_websocket, "notification_manager", recorder)

    user_id, monitor_id = _setup(failure_threshold=2, recovery_threshold=2)
    try:
        result = _record_result(
            monitor_id,
            success=False,
            checked_at=datetime.now(timezone.utc),
            error_message="HTTP 500",
        )
        assert _eval(monitor_id, result)[1] is None

        health_calls = [
            call
            for call in recorder.calls
            if call[1].get("type") == "monitor.health.changed"
        ]
        assert len(health_calls) == 1
        assert health_calls[0][0] == user_id
        assert health_calls[0][1]["health"] == "degraded"
        assert health_calls[0][1]["reason"] == "check"
        assert health_calls[0][1]["check_id"] == str(result)
        assert health_calls[0][1]["incident_id"] is None
        assert health_calls[0][1]["open_incidents"] == 0
    finally:
        _cleanup(user_id)


def test_notification_persists_without_websocket_clients():
    from tests.test_notification_events import _cleanup, _eval, _record_result, _setup

    user_id, monitor_id = _setup(failure_threshold=1, recovery_threshold=1)
    try:
        result_id = _record_result(
            monitor_id,
            success=False,
            checked_at=datetime.now(timezone.utc),
            error_message="HTTP 500",
        )
        incident_id, status = _eval(monitor_id, result_id)
        assert status == "OPEN"

        db = TestSessionLocal()
        try:
            persisted = db.scalar(
                select(NotificationEvent).where(
                    NotificationEvent.incident_id == incident_id,
                    NotificationEvent.event_type == "INCIDENT_OPENED",
                )
            )
            assert persisted is not None
            assert persisted.user_id == user_id
        finally:
            db.close()
    finally:
        _cleanup(user_id)


def test_websocket_signal_does_not_change_read_state(authenticated_client, db_session):
    user = _auth_user(db_session)
    monitor = _monitor(db_session, user)
    incident = _incident(db_session, monitor)
    event, _delivery = _event(db_session, user, monitor, incident)

    response = authenticated_client.post(f"/api/v1/notifications/{event.id}/read")
    assert response.status_code == 200
    assert response.json()["is_read"] is True

    notification_manager.publish_to_user(user.id, _push_message())
    db_session.refresh(event)
    assert event.read_at is not None
    assert authenticated_client.get("/api/v1/notifications/unread-count").json() == {
        "unread_count": 0
    }


def test_session_close_failure_fails_closed(websocket_client):
    app.dependency_overrides[get_websocket_auth_session_factory] = (
        lambda: lambda: _FailingCloseSession()
    )
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]

    with websocket_client.websocket_connect(WS_PATH) as session:
        session.send_text(_auth_message(token))
        with pytest.raises(WebSocketDisconnect) as exc:
            session.receive_json()
        assert exc.value.code == 1011

    assert notification_manager.total_connection_count() == 0


def test_unknown_user_close_failure_preserves_auth_failure(websocket_client):
    app.dependency_overrides[get_websocket_auth_session_factory] = (
        lambda: lambda: _UnknownUserFailingCloseSession()
    )
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]

    with websocket_client.websocket_connect(WS_PATH) as session:
        session.send_text(_auth_message(token))
        with pytest.raises(WebSocketDisconnect) as exc:
            session.receive_json()
        assert exc.value.code == 4401

    assert notification_manager.total_connection_count() == 0


def test_global_connection_limit_is_enforced():
    async def scenario():
        manager = NotificationConnectionManager(
            max_connections_per_user=10,
            max_global_connections=1,
            queue_size=4,
        )
        first_user = uuid4()
        second_user = uuid4()
        first_socket = AsyncFakeWebSocket()
        second_socket = AsyncFakeWebSocket()

        first = await manager.register(first_user, first_socket)
        assert first is not None
        assert await manager.register(second_user, second_socket) is None

        assert manager.connection_count(first_user) == 1
        assert manager.connection_count(second_user) == 0
        assert manager.total_connection_count() == 1
        assert second_socket.closed is False

        await manager.close_all()
        _assert_connection_clean(manager, first, first_socket, first_user)

    asyncio.run(scenario())


def test_documented_connection_limit_matches_source_default():
    backend_dir = Path(__file__).resolve().parents[1]
    example_text = (backend_dir / ".env.example").read_text(encoding="utf-8")
    readme_text = (backend_dir.parent / "README.md").read_text(encoding="utf-8")

    assert "NOTIFICATION_WS_MAX_CONNECTIONS_PER_USER=10" in example_text
    assert "`10` / `200` / `32`" in readme_text
    assert settings.notification_ws_max_connections_per_user == 10
    assert settings.notification_ws_queue_size == 32


def test_duplicate_websocket_registration_is_rejected_without_new_task():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=5, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()

        first = await manager.register(user_id, socket)
        assert first is not None
        sender_task = first.sender_task

        with pytest.raises(DuplicateWebSocketRegistrationError):
            await manager.register(user_id, socket)

        assert manager.connection_count(user_id) == 1
        assert manager.total_connection_count() == 1
        assert first.sender_task is sender_task
        assert sum(1 for task in (sender_task,) if task is not None) == 1

        distinct_socket = AsyncFakeWebSocket()
        distinct = await manager.register(user_id, distinct_socket)
        assert distinct is not None
        assert manager.connection_count(user_id) == 2
        assert manager.total_connection_count() == 2

        await manager.close_all()
        _assert_connection_clean(manager, first, socket, user_id)
        assert distinct_socket.closed is True

    asyncio.run(scenario())


def test_pong_refreshes_heartbeat_and_keeps_idle_connection_connected(monkeypatch):
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        clock = _ControlledLoop(0.0)
        first_ready = asyncio.Event()
        first_release = asyncio.Event()
        second_ready = asyncio.Event()
        second_release = asyncio.Event()
        third_ready = asyncio.Event()
        third_release = asyncio.Event()
        calls = 0

        async def receive(_socket):
            nonlocal calls
            calls += 1
            if calls == 1:
                first_ready.set()
                await first_release.wait()
                return {"type": "websocket.receive", "text": json.dumps({"type": "pong"})}
            if calls == 2:
                second_ready.set()
                await second_release.wait()
                raise asyncio.TimeoutError
            if calls == 3:
                third_ready.set()
                await third_release.wait()
                raise asyncio.TimeoutError
            await asyncio.Event().wait()

        socket = AsyncFakeWebSocket(receive_factory=receive)
        connection = await manager.register(uuid4(), socket)
        monkeypatch.setattr(
            notification_websocket.asyncio, "get_running_loop", lambda: clock
        )
        monkeypatch.setattr(settings, "notification_ws_ping_interval_seconds", 10.0)
        receiver = asyncio.create_task(manager._receiver(connection))

        try:
            await asyncio.wait_for(first_ready.wait(), timeout=1)
            clock.now = 20.0
            first_release.set()
            await asyncio.wait_for(second_ready.wait(), timeout=1)
            second_release.set()
            await asyncio.sleep(0)
            assert json.loads(connection.queue.get_nowait()) == {"type": "ping"}

            await asyncio.wait_for(third_ready.wait(), timeout=1)
            clock.now = 40.0
            third_release.set()
            await asyncio.sleep(0)
            assert socket.closed is False
            assert json.loads(connection.queue.get_nowait()) == {"type": "ping"}
        finally:
            receiver.cancel()
            try:
                await receiver
            except asyncio.CancelledError:
                pass
            await manager.close_all()

    asyncio.run(scenario())


def test_connection_without_pong_expires_on_heartbeat(monkeypatch):
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        clock = _ControlledLoop(0.0)
        first_ready = asyncio.Event()
        first_release = asyncio.Event()
        second_ready = asyncio.Event()
        second_release = asyncio.Event()
        calls = 0

        async def receive(_socket):
            nonlocal calls
            calls += 1
            if calls == 1:
                first_ready.set()
                await first_release.wait()
                raise asyncio.TimeoutError
            if calls == 2:
                second_ready.set()
                await second_release.wait()
                raise asyncio.TimeoutError
            await asyncio.Event().wait()

        socket = AsyncFakeWebSocket(receive_factory=receive)
        connection = await manager.register(uuid4(), socket)
        monkeypatch.setattr(
            notification_websocket.asyncio, "get_running_loop", lambda: clock
        )
        monkeypatch.setattr(settings, "notification_ws_ping_interval_seconds", 10.0)
        receiver = asyncio.create_task(manager._receiver(connection))

        try:
            await asyncio.wait_for(first_ready.wait(), timeout=1)
            first_release.set()
            await asyncio.wait_for(second_ready.wait(), timeout=1)
            clock.now = 40.0
            second_release.set()
            await asyncio.wait_for(connection.close_complete.wait(), timeout=1)
            assert socket.closed is True
            assert socket.close_code == 1001
        finally:
            if not receiver.done():
                receiver.cancel()
                try:
                    await receiver
                except asyncio.CancelledError:
                    pass
            await manager.close_all()

    asyncio.run(scenario())


def test_unknown_message_does_not_refresh_heartbeat(monkeypatch):
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        clock = _ControlledLoop(0.0)
        first_ready = asyncio.Event()
        first_release = asyncio.Event()
        second_ready = asyncio.Event()
        second_release = asyncio.Event()
        calls = 0

        async def receive(_socket):
            nonlocal calls
            calls += 1
            if calls == 1:
                first_ready.set()
                await first_release.wait()
                return {"type": "websocket.receive", "text": json.dumps({"type": "unknown"})}
            if calls == 2:
                second_ready.set()
                await second_release.wait()
                raise asyncio.TimeoutError
            await asyncio.Event().wait()

        socket = AsyncFakeWebSocket(receive_factory=receive)
        connection = await manager.register(uuid4(), socket)
        monkeypatch.setattr(
            notification_websocket.asyncio, "get_running_loop", lambda: clock
        )
        monkeypatch.setattr(settings, "notification_ws_ping_interval_seconds", 10.0)
        receiver = asyncio.create_task(manager._receiver(connection))

        try:
            await asyncio.wait_for(first_ready.wait(), timeout=1)
            clock.now = 20.0
            first_release.set()
            await asyncio.wait_for(second_ready.wait(), timeout=1)
            clock.now = 60.0
            second_release.set()
            await asyncio.wait_for(connection.close_complete.wait(), timeout=1)
            assert socket.close_code == 1001
        finally:
            if not receiver.done():
                receiver.cancel()
                try:
                    await receiver
                except asyncio.CancelledError:
                    pass
            await manager.close_all()

    asyncio.run(scenario())


def test_pong_does_not_create_notification_events_or_change_read_state(
    websocket_client, db_session
):
    user = _auth_user(db_session)
    before = db_session.scalar(select(func.count()).select_from(NotificationEvent))
    token = websocket_client.headers["Authorization"].split(" ", 1)[1]
    context, session = _connect_and_authenticate(websocket_client, token)

    session.send_text(json.dumps({"type": "pong"}))
    message = _push_message()
    assert notification_manager.publish_to_user(user.id, message)
    assert session.receive_json() == message
    after = db_session.scalar(select(func.count()).select_from(NotificationEvent))

    assert after == before
    assert websocket_client.get("/api/v1/notifications/unread-count").json() == {
        "unread_count": 0
    }
    context.__exit__(None, None, None)


def test_concurrent_close_callers_wait_for_single_cleanup():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        connection = await manager.register(user_id, socket)
        server = asyncio.create_task(manager.serve_connection(connection))
        await _wait_until(lambda: connection.receiver_task is not None)

        first = asyncio.create_task(
            manager.close_connection(connection, code=1013, reason="First")
        )
        await asyncio.sleep(0)
        second = asyncio.create_task(
            manager.close_connection(connection, code=1000, reason="Second")
        )
        await asyncio.gather(first, second)
        await asyncio.wait_for(server, timeout=1)
        await manager.close_connection(connection, code=1000, reason="Again")

        assert socket.close_code == 1013
        _assert_connection_clean(manager, connection, socket, user_id)

    asyncio.run(scenario())


def test_sender_and_receiver_failures_share_cleanup():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        gate = asyncio.Event()

        async def failing_receive(_socket):
            await gate.wait()
            raise RuntimeError("receiver failed")

        async def failing_send(_socket, _payload):
            await gate.wait()
            raise RuntimeError("sender failed")

        socket = AsyncFakeWebSocket(
            receive_factory=failing_receive, send_hook=failing_send
        )
        connection = await manager.register(
            user_id,
            socket,
            initial_messages=[{"type": "auth_ok"}],
        )
        server = asyncio.create_task(manager.serve_connection(connection))
        await _wait_until(lambda: connection.receiver_task is not None)
        gate.set()

        await asyncio.wait_for(server, timeout=1)
        assert socket.close_code == 1011
        _assert_connection_clean(manager, connection, socket, user_id)

    asyncio.run(scenario())


def test_close_all_waits_for_cleanup_already_in_progress():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        close_entered = asyncio.Event()
        release_close = asyncio.Event()

        async def delayed_close(code=1000, reason=""):
            close_entered.set()
            await release_close.wait()
            await AsyncFakeWebSocket.close(socket, code=code, reason=reason)

        socket.close = delayed_close
        connection = await manager.register(user_id, socket)
        server = asyncio.create_task(manager.serve_connection(connection))
        await _wait_until(lambda: connection.receiver_task is not None)

        first = asyncio.create_task(
            manager.close_connection(connection, code=1001, reason="Closing")
        )
        await asyncio.wait_for(close_entered.wait(), timeout=1)

        close_all_task = asyncio.create_task(manager.close_all())
        await asyncio.sleep(0)
        release_close.set()
        await asyncio.wait_for(close_all_task, timeout=1)
        await asyncio.wait_for(first, timeout=1)
        await asyncio.wait_for(server, timeout=1)

        assert socket.close_code == 1001
        assert manager._loop is None
        _assert_connection_clean(manager, connection, socket, user_id)
        _assert_manager_idle(manager)

    asyncio.run(scenario())


def test_cancelled_cleanup_waiter_does_not_cancel_cleanup_owner():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        close_entered = asyncio.Event()
        release_close = asyncio.Event()

        async def delayed_close(code=1000, reason=""):
            close_entered.set()
            await release_close.wait()
            await AsyncFakeWebSocket.close(socket, code=code, reason=reason)

        socket.close = delayed_close
        connection = await manager.register(user_id, socket)
        owner = asyncio.create_task(
            manager.close_connection(connection, code=1013, reason="Owner")
        )
        await asyncio.wait_for(close_entered.wait(), timeout=1)
        waiter = asyncio.create_task(
            manager.close_connection(connection, code=1000, reason="Waiter")
        )
        await asyncio.sleep(0)
        waiter.cancel()

        with pytest.raises(asyncio.CancelledError):
            await waiter

        release_close.set()
        await asyncio.wait_for(owner, timeout=1)
        assert socket.close_code == 1013
        assert connection.close_complete.is_set()
        assert manager.total_connection_count() == 0

    asyncio.run(scenario())


def test_cancelled_cleanup_owner_does_not_abandon_cleanup():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        close_entered = asyncio.Event()
        release_close = asyncio.Event()

        async def delayed_close(code=1000, reason=""):
            close_entered.set()
            await release_close.wait()
            await AsyncFakeWebSocket.close(socket, code=code, reason=reason)

        socket.close = delayed_close
        connection = await manager.register(user_id, socket)
        owner = asyncio.create_task(
            manager.close_connection(connection, code=1013, reason="Owner")
        )
        await asyncio.wait_for(close_entered.wait(), timeout=1)
        owner.cancel()

        with pytest.raises(asyncio.CancelledError):
            await owner

        release_close.set()
        await asyncio.wait_for(connection.cleanup_task, timeout=1)
        assert socket.close_code == 1013
        assert connection.close_complete.is_set()
        assert manager.total_connection_count() == 0

    asyncio.run(scenario())


def test_application_lifespan_closes_active_websocket():
    async def scenario():
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        fake_app = SimpleNamespace(state=SimpleNamespace())

        async with lifespan(fake_app):
            connection = await notification_manager.register(user_id, socket)
            assert connection is not None
            server = asyncio.create_task(notification_manager.serve_connection(connection))
            await _wait_until(lambda: connection.receiver_task is not None)

        await asyncio.wait_for(server, timeout=1)

        assert fake_app.state.notification_ws_manager is None
        assert notification_manager._loop is None
        assert socket.close_code == 1013
        _assert_connection_clean(notification_manager, connection, socket, user_id)
        _assert_manager_idle(notification_manager)

    asyncio.run(scenario())


def test_publish_callback_handles_loop_closing_between_schedule_and_execution():
    class _ClosingLoop:
        def is_closed(self):
            return False

        def call_soon_threadsafe(self, callback):
            callback()
            return True

        def create_task(self, coroutine):
            coroutine.close()
            raise RuntimeError("event loop is closed")

    manager = NotificationConnectionManager(max_connections_per_user=1, queue_size=4)
    manager.bind_loop(_ClosingLoop())

    assert manager.publish_to_user(uuid4(), {"type": "notification.created"}) is True


def test_registration_is_rejected_after_shutdown_begins():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        manager.bind_loop(asyncio.get_running_loop())
        first_socket = AsyncFakeWebSocket()
        first = await manager.register(uuid4(), first_socket)
        assert first is not None

        close_entered = asyncio.Event()
        release_close = asyncio.Event()

        async def delayed_close(code=1000, reason=""):
            close_entered.set()
            await release_close.wait()
            await AsyncFakeWebSocket.close(first_socket, code=code, reason=reason)

        first_socket.close = delayed_close
        shutdown = asyncio.create_task(manager.close_all())
        await asyncio.wait_for(close_entered.wait(), timeout=1)

        late_socket = AsyncFakeWebSocket()
        assert await manager.register(uuid4(), late_socket) is None
        assert late_socket.closed is False
        assert manager._closing is True
        with pytest.raises(RuntimeError):
            manager.bind_loop(asyncio.get_running_loop())

        release_close.set()
        await asyncio.wait_for(shutdown, timeout=1)

        assert first.close_succeeded is True
        _assert_connection_clean(manager, first, first_socket, first.user_id)
        _assert_manager_idle(manager)

    asyncio.run(scenario())


def test_late_registration_during_shutdown_cannot_escape_snapshot():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        other_user_id = uuid4()
        socket = AsyncFakeWebSocket()
        connection = await manager.register(user_id, socket)
        server = asyncio.create_task(manager.serve_connection(connection))
        await _wait_until(lambda: connection.receiver_task is not None)

        close_entered = asyncio.Event()
        release_close = asyncio.Event()

        async def delayed_close(code=1000, reason=""):
            close_entered.set()
            await release_close.wait()
            await AsyncFakeWebSocket.close(socket, code=code, reason=reason)

        socket.close = delayed_close
        shutdown = asyncio.create_task(manager.close_all())
        await asyncio.wait_for(close_entered.wait(), timeout=1)

        assert manager._closing is True
        assert manager._loop is None
        assert manager.connection_count(user_id) == 0
        assert id(socket) in manager._websocket_connections

        late_socket = AsyncFakeWebSocket()
        assert await manager.register(other_user_id, late_socket) is None
        assert late_socket.closed is False
        assert manager.connection_count(other_user_id) == 0
        assert manager.total_connection_count() == 0
        assert id(late_socket) not in manager._websocket_connections

        release_close.set()
        await asyncio.wait_for(shutdown, timeout=1)
        await asyncio.wait_for(server, timeout=1)

        assert socket.close_code == 1013
        assert connection.close_succeeded is True
        _assert_connection_clean(manager, connection, socket, user_id)
        _assert_manager_idle(manager)

    asyncio.run(scenario())


def test_repeated_close_all_uses_single_shutdown_and_cleanup():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        connection = await manager.register(user_id, socket)
        close_entered = asyncio.Event()
        release_close = asyncio.Event()

        async def delayed_close(code=1000, reason=""):
            close_entered.set()
            await release_close.wait()
            await AsyncFakeWebSocket.close(socket, code=code, reason=reason)

        socket.close = delayed_close
        cleanup_owner = asyncio.create_task(
            manager.close_connection(
                connection,
                code=1000,
                reason="Before shutdown",
            )
        )
        await asyncio.wait_for(close_entered.wait(), timeout=1)
        cleanup_task = connection.cleanup_task
        assert cleanup_task is not None

        first_shutdown = asyncio.create_task(manager.close_all())
        second_shutdown = asyncio.create_task(manager.close_all())
        third_shutdown = asyncio.create_task(manager.close_all())
        release_close.set()

        await asyncio.gather(
            cleanup_owner,
            first_shutdown,
            second_shutdown,
            third_shutdown,
        )

        assert connection.cleanup_task is cleanup_task
        assert socket.close_code == 1000
        assert connection.close_succeeded is True
        _assert_connection_clean(manager, connection, socket, user_id)
        _assert_manager_idle(manager)

    asyncio.run(scenario())


def test_direct_cleanup_task_cancellation_records_failure_and_state_consistent():
    async def scenario():
        manager = NotificationConnectionManager(max_connections_per_user=2, queue_size=4)
        user_id = uuid4()
        socket = AsyncFakeWebSocket()
        connection = await manager.register(user_id, socket)
        close_entered = asyncio.Event()

        async def blocked_close(code=1000, reason=""):
            close_entered.set()
            await asyncio.Event().wait()

        socket.close = blocked_close
        shutdown = asyncio.create_task(manager.close_all())
        await asyncio.wait_for(close_entered.wait(), timeout=1)
        cleanup_task = connection.cleanup_task
        assert cleanup_task is not None

        cleanup_task.cancel()
        late_socket = AsyncFakeWebSocket()
        assert await manager.register(uuid4(), late_socket) is None
        assert late_socket.closed is False
        assert manager._closing is True
        assert id(late_socket) not in manager._websocket_connections

        await asyncio.wait_for(shutdown, timeout=1)

        assert cleanup_task.done()
        assert cleanup_task.cancelled() is False
        assert cleanup_task.exception() is None
        assert shutdown.exception() is None
        assert connection.close_complete.is_set()
        assert connection.close_succeeded is False
        assert socket.closed is False

        assert manager.connection_count(user_id) == 0
        assert manager.total_connection_count() == 0
        assert id(socket) not in manager._websocket_connections
        assert connection.sender_task is None or connection.sender_task.done()
        assert connection.receiver_task is None or connection.receiver_task.done()
        _assert_manager_idle(manager)

    asyncio.run(scenario())
