from uuid import UUID, uuid4

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError

from app.api import monitors as monitors_api
from app.core.config import settings
from app.core.security import create_access_token
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.user import User
from app.schemas.monitor import MonitorUpdate
from app.services.monitor_service import update_monitor_service


def test_create_monitor(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Test Monitor",
            "url": "https://example.com",
            "interval": 60
        }
    )

    assert response.status_code == 201

    data = response.json()

    assert data["name"] == "Test Monitor"
    assert data["url"] == "https://example.com/"
    assert data["interval"] == 60
    assert data["status"] == "active"

def test_create_monitor_rejects_invalid_interval(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Invalid Monitor",
            "url": "https://example.com",
            "interval": 5
        }
    )

    assert response.status_code == 422

def test_get_monitors(authenticated_client):
    response = authenticated_client.get("/api/v1/monitors/")

    assert response.status_code == 200

    data = response.json()

    assert "items" in data
    assert "total" in data
    assert data["total"] == 0
    assert data["items"] == []

def test_user_cannot_access_another_users_monitor(client, db_session):
    # Create two users
    user_a = User(
        id=uuid4(),
        email="user_a@example.com",
        password_hash="test_hash"
    )

    user_b = User(
        id=uuid4(),
        email="user_b@example.com",
        password_hash="test_hash"
    )

    db_session.add_all([user_a, user_b])
    db_session.flush()

    # Generate separate access tokens
    token_a = create_access_token(user_a.id)
    token_b = create_access_token(user_b.id)

    # Authenticate as User A
    client.headers.update({
        "Authorization": f"Bearer {token_a}"
    })

    # User A creates a monitor
    create_response = client.post(
        "/api/v1/monitors/",
        json={
            "name": "Private Monitor",
            "url": "https://example.com",
            "interval": 60
        }
    )

    assert create_response.status_code == 201

    monitor_id = create_response.json()["id"]

    # Switch authentication to User B
    client.headers.update({
        "Authorization": f"Bearer {token_b}"
    })

    # User B should not see User A's monitor in their list
    list_response = client.get("/api/v1/monitors/")

    assert list_response.status_code == 200
    assert list_response.json()["total"] == 0

    # User B tries to update User A's monitor
    update_response = client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"name": "Hacked Monitor"}
    )

    assert update_response.status_code == 404

    # User B tries to delete User A's monitor
    delete_response = client.delete(
        f"/api/v1/monitors/{monitor_id}"
    )

    assert delete_response.status_code == 404

    # User B tries to access User A's monitor
    get_response = client.get(
        f"/api/v1/monitors/{monitor_id}"
    )

    assert get_response.status_code == 404

def test_monitor_endpoints_require_authentication(client):
    response = client.get("/api/v1/monitors/")

    assert response.status_code == 401


def test_monitor_crud_requires_authentication(client):
    monitor_id = uuid4()

    responses = [
        client.post(
            "/api/v1/monitors/",
            json={
                "name": "No Auth Monitor",
                "url": "https://example.com",
                "interval": 60,
            },
        ),
        client.get(f"/api/v1/monitors/{monitor_id}"),
        client.patch(
            f"/api/v1/monitors/{monitor_id}",
            json={"name": "No Auth Update"},
        ),
        client.delete(f"/api/v1/monitors/{monitor_id}"),
    ]

    for response in responses:
        assert response.status_code == 401
        assert response.json() == {"detail": "Not authenticated"}


def test_list_monitors_returns_only_owned_monitors(client, db_session):
    user_a = User(
        id=uuid4(),
        email="list_owner_a@example.com",
        password_hash="test_hash",
    )
    user_b = User(
        id=uuid4(),
        email="list_owner_b@example.com",
        password_hash="test_hash",
    )

    db_session.add_all([user_a, user_b])
    db_session.flush()

    token_a = create_access_token(user_a.id)
    token_b = create_access_token(user_b.id)

    create_a = client.post(
        "/api/v1/monitors/",
        json={
            "name": "Owner A Monitor",
            "url": "https://a.example",
            "interval": 60,
        },
        headers={"Authorization": f"Bearer {token_a}"},
    )
    create_b = client.post(
        "/api/v1/monitors/",
        json={
            "name": "Owner B Monitor",
            "url": "https://b.example",
            "interval": 60,
        },
        headers={"Authorization": f"Bearer {token_b}"},
    )

    assert create_a.status_code == 201
    assert create_b.status_code == 201

    list_a = client.get(
        "/api/v1/monitors/",
        headers={"Authorization": f"Bearer {token_a}"},
    )
    list_b = client.get(
        "/api/v1/monitors/",
        headers={"Authorization": f"Bearer {token_b}"},
    )

    assert list_a.status_code == 200
    assert list_b.status_code == 200

    data_a = list_a.json()
    data_b = list_b.json()

    assert set(data_a) == {"items", "total", "limit", "offset"}
    assert data_a["total"] == 1
    assert data_a["limit"] == 10
    assert data_a["offset"] == 0
    assert len(data_a["items"]) == 1

    item_a = data_a["items"][0]

    assert set(item_a) == {
        "id",
        "name",
        "url",
        "interval",
        "status",
        "failure_threshold",
        "recovery_threshold",
        "method",
        "timeout_seconds",
        "expected_status_code",
        "request_headers",
        "has_request_body",
    }
    assert item_a["id"] == create_a.json()["id"]
    assert item_a["name"] == "Owner A Monitor"
    assert item_a["url"] == "https://a.example/"
    assert item_a["interval"] == 60
    assert item_a["status"] == "active"

    assert data_b["total"] == 1
    assert len(data_b["items"]) == 1
    assert data_b["items"][0]["id"] == create_b.json()["id"]
    assert data_b["items"][0]["name"] == "Owner B Monitor"


def test_list_monitors_supports_limit_and_offset(authenticated_client, monkeypatch):
    monkeypatch.setattr(settings, "max_active_monitors_per_user", 5)
    created_ids = []

    for name in ("First Monitor", "Second Monitor", "Third Monitor"):
        response = authenticated_client.post(
            "/api/v1/monitors/",
            json={
                "name": name,
                "url": "https://example.com",
                "interval": 60,
            },
        )

        assert response.status_code == 201
        created_ids.append(response.json()["id"])

    full_response = authenticated_client.get(
        "/api/v1/monitors/", params={"limit": 100}
    )

    assert full_response.status_code == 200

    ordered_ids = [
        item["id"] for item in full_response.json()["items"]
    ]

    assert set(ordered_ids) == set(created_ids)

    page_response = authenticated_client.get(
        "/api/v1/monitors/", params={"limit": 2, "offset": 1}
    )

    assert page_response.status_code == 200

    data = page_response.json()

    assert set(data) == {"items", "total", "limit", "offset"}
    assert data["total"] == 3
    assert data["limit"] == 2
    assert data["offset"] == 1
    assert [item["id"] for item in data["items"]] == ordered_ids[1:3]


@pytest.mark.parametrize(
    "payload",
    [
        {
            "url": "https://example.com",
            "interval": 60,
        },
        {
            "name": "Valid Monitor",
            "interval": 60,
        },
        {
            "name": "",
            "url": "https://example.com",
            "interval": 60,
        },
        {
            "name": "Valid Monitor",
            "url": "not-a-url",
            "interval": 60,
        },
        {
            "name": "Valid Monitor",
            "url": "https://example.com",
            "interval": 3601,
        },
    ],
    ids=[
        "missing_name",
        "missing_url",
        "empty_name",
        "invalid_url",
        "interval_too_high",
    ],
)
def test_create_monitor_rejects_invalid_payloads(
    authenticated_client,
    payload,
):
    response = authenticated_client.post(
        "/api/v1/monitors/",
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    "payload",
    [
        {"name": ""},
        {"url": "not-a-url"},
        {"interval": 5},
    ],
    ids=[
        "empty_name",
        "invalid_url",
        "interval_too_low",
    ],
)
def test_update_monitor_rejects_invalid_payloads(
    authenticated_client,
    payload,
):
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Update Validation Monitor",
            "url": "https://example.com",
            "interval": 60,
        },
    )

    assert create_response.status_code == 201

    response = authenticated_client.patch(
        f"/api/v1/monitors/{create_response.json()['id']}",
        json=payload,
    )

    assert response.status_code == 422


def test_update_monitor_service_rolls_back_on_constraint_conflict(
    authenticated_client,
    db_session,
):
    user = db_session.scalar(
        select(User).where(User.email == "auth_test@example.com")
    )
    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name="Original Name",
        url="https://example.com",
        interval=60,
        status="active",
    )

    db_session.add(monitor)
    db_session.commit()

    invalid_update = MonitorUpdate.model_construct(interval=5)

    with pytest.raises(IntegrityError):
        update_monitor_service(
            db=db_session,
            monitor_id=monitor.id,
            monitor_update=invalid_update,
            user_id=user.id,
        )

    db_session.expire_all()
    persisted = db_session.get(Monitor, monitor.id)

    assert persisted is not None
    assert persisted.name == "Original Name"
    assert persisted.interval == 60


def test_update_monitor_constraint_conflict_returns_409(
    authenticated_client,
    db_session,
    monkeypatch,
):
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Conflict Monitor",
            "url": "https://example.com",
            "interval": 60,
        },
    )

    assert create_response.status_code == 201

    monitor_id = UUID(create_response.json()["id"])

    with pytest.raises(IntegrityError) as captured:
        db_session.execute(
            text(
                "UPDATE monitors SET interval_seconds = :interval "
                "WHERE id = :monitor_id"
            ),
            {"interval": 5, "monitor_id": monitor_id},
        )
        db_session.commit()

    db_session.rollback()
    conflict = captured.value

    def failing_update(**kwargs):
        raise conflict

    monkeypatch.setattr(monitors_api, "update_monitor_service", failing_update)

    response = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"name": "Updated Name"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Unable to update monitor due to a database constraint conflict."
        )
    }


def test_update_monitor_does_not_translate_unexpected_database_errors(
    authenticated_client,
    monkeypatch,
):
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Unexpected Error Monitor",
            "url": "https://example.com",
            "interval": 60,
        },
    )

    assert create_response.status_code == 201

    def failing_update(**kwargs):
        raise OperationalError(
            "SELECT 1", {}, Exception("simulated connection failure")
        )

    monkeypatch.setattr(monitors_api, "update_monitor_service", failing_update)

    with pytest.raises(OperationalError):
        authenticated_client.patch(
            f"/api/v1/monitors/{create_response.json()['id']}",
            json={"name": "Updated Name"},
        )


def test_delete_monitor_with_results_cascades_without_conflict(
    authenticated_client,
    db_session,
):
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Deletable Monitor",
            "url": "https://example.com",
            "interval": 60,
        },
    )

    assert create_response.status_code == 201

    monitor_id = UUID(create_response.json()["id"])
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor_id,
        status_code=200,
        response_time_ms=100,
        is_success=True,
        error_message=None,
    )

    db_session.add(result)
    db_session.flush()
    result_id = result.id

    response = authenticated_client.delete(f"/api/v1/monitors/{monitor_id}")

    assert response.status_code == 204

    db_session.expire_all()

    assert db_session.get(MonitorResult, result_id) is None
    assert db_session.get(Monitor, monitor_id) is None


def test_monitors_user_id_index_is_declared_and_created(db_session):
    model_indexes = [
        index
        for index in Monitor.__table__.indexes
        if index.name == "idx_monitors_user_id"
    ]

    assert len(model_indexes) == 1
    assert [column.name for column in model_indexes[0].columns] == [
        "user_id"
    ]

    inspector = inspect(db_session.get_bind())
    database_indexes = [
        index
        for index in inspector.get_indexes("monitors")
        if index["name"] == "idx_monitors_user_id"
    ]

    assert len(database_indexes) == 1
    assert database_indexes[0]["column_names"] == ["user_id"]
    assert database_indexes[0]["unique"] is False


def test_delete_monitor_rolls_back_when_commit_fails(monkeypatch):
    from unittest.mock import MagicMock

    from sqlalchemy.exc import SQLAlchemyError

    from app.services import monitor_service
    from app.services.monitor_service import delete_monitor_service

    publish = MagicMock()
    monkeypatch.setattr(
        monitor_service, "publish_monitor_config_event", publish
    )

    monitor = MagicMock()
    db = MagicMock()
    db.commit.side_effect = SQLAlchemyError("commit failed")

    monkeypatch.setattr(
        "app.services.monitor_service.get_monitor_by_id_service",
        lambda **kwargs: monitor,
    )

    with pytest.raises(SQLAlchemyError, match="commit failed"):
        delete_monitor_service(
            db=db,
            monitor_id=uuid4(),
            user_id=uuid4(),
        )

    db.delete.assert_called_once_with(monitor)
    db.rollback.assert_called_once_with()
    publish.assert_not_called()


def test_monitor_crud_publishes_realtime_events(monkeypatch, authenticated_client):
    from app.services import monitor_service

    published = []

    def record_publish(user_id, **kwargs):
        published.append((user_id, kwargs))
        return True

    monkeypatch.setattr(
        monitor_service, "publish_monitor_config_event", record_publish
    )

    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Realtime Monitor",
            "url": "https://example.com",
            "interval": 60,
        },
    )
    assert create_response.status_code == 201
    monitor_id = create_response.json()["id"]

    patch_response = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"name": "Renamed Realtime Monitor"},
    )
    assert patch_response.status_code == 200

    delete_response = authenticated_client.delete(
        f"/api/v1/monitors/{monitor_id}"
    )
    assert delete_response.status_code == 204

    assert [call[1]["action"] for call in published] == [
        "created",
        "updated",
        "deleted",
    ]
    assert len({call[0] for call in published}) == 1
    assert {str(call[1]["monitor_id"]) for call in published} == {
        monitor_id
    }


def test_monitor_crud_publishes_health_events(monkeypatch, authenticated_client):
    from app.services import monitor_service

    published = []

    def record_health(user_id, **kwargs):
        published.append((user_id, kwargs))
        return True

    monkeypatch.setattr(
        monitor_service, "publish_monitor_config_event", lambda *args, **kwargs: True
    )
    monkeypatch.setattr(
        monitor_service, "publish_monitor_health_event", record_health
    )

    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Health Monitor",
            "url": "https://example.com",
            "interval": 60,
        },
    )
    assert create_response.status_code == 201
    monitor_id = create_response.json()["id"]

    patch_response = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"name": "Renamed Health Monitor"},
    )
    assert patch_response.status_code == 200

    delete_response = authenticated_client.delete(f"/api/v1/monitors/{monitor_id}")
    assert delete_response.status_code == 204

    assert [
        (call[1]["health"], call[1]["reason"]) for call in published
    ] == [
        ("no_data", "configuration"),
        ("no_data", "configuration"),
        ("no_data", "deleted"),
    ]
    assert len({call[0] for call in published}) == 1
    assert {str(call[1]["monitor_id"]) for call in published} == {monitor_id}


def test_create_monitor_accepts_advanced_request_config(
    authenticated_client,
    db_session,
):
    response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Advanced Monitor",
            "url": "https://example.com/health",
            "interval": 60,
            "method": "post",
            "timeout_seconds": 7,
            "expected_status_code": 204,
            "request_headers": {"X-Environment": "test"},
            "request_body": "{\"probe\": true}",
        },
    )

    assert response.status_code == 201

    data = response.json()

    assert data["method"] == "POST"
    assert data["timeout_seconds"] == 7
    assert data["expected_status_code"] == 204
    assert data["request_headers"] == {"X-Environment": "test"}
    assert data["has_request_body"] is True
    assert "request_body" not in data

    persisted = db_session.get(Monitor, UUID(data["id"]))

    assert persisted.request_body == "{\"probe\": true}"
    assert persisted.timeout_seconds == 7


def test_create_monitor_rejects_sensitive_request_headers(authenticated_client):
    payload = {
        "name": "Sensitive Header Monitor",
        "url": "https://example.com",
        "interval": 60,
        "request_headers": {"Authorization": "Bearer secret"},
    }

    response = authenticated_client.post("/api/v1/monitors/", json=payload)

    assert response.status_code == 422


def test_monitor_status_can_be_paused_and_resumed(authenticated_client):
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Pausable Monitor",
            "url": "https://example.com",
            "interval": 60,
        },
    )

    assert create_response.status_code == 201

    monitor_id = create_response.json()["id"]

    paused = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"status": "paused"},
    )
    resumed = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"status": "active"},
    )

    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "active"


def test_update_monitor_can_clear_advanced_config(authenticated_client):
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Clearable Monitor",
            "url": "https://example.com",
            "interval": 60,
            "method": "PUT",
            "expected_status_code": 200,
            "request_headers": {"X-Environment": "test"},
            "request_body": "payload",
        },
    )

    assert create_response.status_code == 201

    monitor_id = create_response.json()["id"]

    response = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={
            "expected_status_code": None,
            "request_headers": {},
            "request_body": None,
        },
    )

    assert response.status_code == 200

    data = response.json()

    assert data["expected_status_code"] is None
    assert data["request_headers"] == {}
    assert data["has_request_body"] is False


def test_switching_to_get_clears_saved_request_body(authenticated_client):
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Body Monitor",
            "url": "https://example.com",
            "interval": 60,
            "method": "POST",
            "request_body": "payload",
        },
    )

    assert create_response.status_code == 201

    monitor_id = create_response.json()["id"]

    response = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"method": "GET"},
    )

    assert response.status_code == 200
    assert response.json()["has_request_body"] is False


@pytest.mark.parametrize(
    "header_name",
    [
        "Authorization",
        " Cookie ",
        "Proxy-Authorization",
        "X-API-Key",
        "X-Auth-Token",
        "x-password",
    ],
)
def test_create_monitor_rejects_blocked_header_variants(
    authenticated_client,
    header_name,
):
    response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Blocked Header Monitor",
            "url": "https://example.com",
            "interval": 60,
            "request_headers": {header_name: "should-never-be-stored"},
        },
    )

    assert response.status_code == 422
    assert authenticated_client.get("/api/v1/monitors/").json()["total"] == 0


@pytest.mark.parametrize(
    "invalid_config",
    [
        {"method": "TRACE"},
        {"method": ""},
        {"request_headers": []},
        {"request_headers": {"X-Custom": "line\r\nbreak"}},
        {"request_body": "bad\x00body"},
        {"timeout_seconds": 0},
        {"expected_status_code": 99},
    ],
)
def test_create_monitor_rejects_invalid_request_configuration(
    authenticated_client,
    invalid_config,
):
    payload = {
        "name": "Invalid Config Monitor",
        "url": "https://example.com",
        "interval": 60,
    }
    payload.update(invalid_config)

    response = authenticated_client.post("/api/v1/monitors/", json=payload)

    assert response.status_code == 422


def test_saved_advanced_config_survives_get_and_edit(authenticated_client):
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Persisted Monitor",
            "url": "https://example.com/health",
            "interval": 60,
            "method": "PUT",
            "timeout_seconds": 12,
            "expected_status_code": 201,
            "request_headers": {"X-Environment": "staging"},
            "request_body": "super-secret-body",
        },
    )

    assert create_response.status_code == 201
    monitor_id = create_response.json()["id"]

    fetched = authenticated_client.get(f"/api/v1/monitors/{monitor_id}")

    assert fetched.status_code == 200
    assert fetched.json()["method"] == "PUT"
    assert fetched.json()["timeout_seconds"] == 12
    assert fetched.json()["expected_status_code"] == 201
    assert fetched.json()["request_headers"] == {"X-Environment": "staging"}
    assert fetched.json()["has_request_body"] is True
    assert "request_body" not in fetched.json()
    assert "super-secret-body" not in fetched.text

    renamed = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"name": "Renamed Persisted Monitor"},
    )

    assert renamed.status_code == 200
    assert renamed.json()["method"] == "PUT"
    assert renamed.json()["timeout_seconds"] == 12
    assert renamed.json()["expected_status_code"] == 201
    assert renamed.json()["request_headers"] == {"X-Environment": "staging"}
    assert renamed.json()["has_request_body"] is True
    assert "super-secret-body" not in renamed.text

    switched = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"method": "HEAD"},
    )

    assert switched.status_code == 200
    assert switched.json()["method"] == "HEAD"
    assert switched.json()["has_request_body"] is False
