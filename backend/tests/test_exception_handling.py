import logging
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError

import app.api.monitors as monitors_api
from app.db.database import get_db
from app.main import app


class CollectingHandler(logging.Handler):
    def __init__(self):
        super().__init__()
        self.records = []

    def emit(self, record):
        self.records.append(record)


def test_unexpected_exception_returns_safe_500_and_is_logged():
    def failing_get_db():
        raise RuntimeError("internal failure detail")

    app.dependency_overrides[get_db] = failing_get_db

    logger = logging.getLogger("app.core.exceptions")
    handler = CollectingHandler()
    logger.addHandler(handler)

    try:
        with TestClient(app, raise_server_exceptions=False) as test_client:
            response = test_client.get("/api/v1/monitors")
    finally:
        logger.removeHandler(handler)
        app.dependency_overrides.clear()

    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error"}
    assert "internal failure detail" not in response.text
    assert "Traceback" not in response.text

    messages = [record.getMessage() for record in handler.records]

    assert any("Unhandled exception" in message for message in messages)
    assert any("GET /api/v1/monitors" in message for message in messages)
    assert any(record.levelno == logging.ERROR for record in handler.records)


def test_unauthorized_request_remains_401(client):
    response = client.get("/api/v1/monitors")

    assert response.status_code == 401


def test_missing_monitor_remains_404(authenticated_client):
    response = authenticated_client.get(f"/api/v1/monitors/{uuid4()}")

    assert response.status_code == 404
    assert response.json() == {"detail": "Monitor not found"}


def test_validation_error_remains_422(authenticated_client):
    response = authenticated_client.post("/api/v1/monitors/", json={})

    assert response.status_code == 422
    assert "detail" in response.json()


def test_conflict_response_remains_409(authenticated_client, monkeypatch):
    def failing_update(**kwargs):
        raise IntegrityError("UPDATE monitors", {}, Exception("conflict"))

    monkeypatch.setattr(monitors_api, "update_monitor_service", failing_update)

    response = authenticated_client.patch(
        f"/api/v1/monitors/{uuid4()}",
        json={"name": "Updated Name"},
    )

    assert response.status_code == 409
    assert response.json() == {
        "detail": (
            "Unable to update monitor due to a database constraint conflict."
        )
    }


def test_openapi_documents_expected_error_responses(client):
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]

    assert "409" in paths["/api/v1/auth/register"]["post"]["responses"]
    assert "401" in paths["/api/v1/auth/login"]["post"]["responses"]
    assert "401" in paths["/api/v1/monitors/"]["post"]["responses"]
    assert "409" in paths["/api/v1/monitors/"]["post"]["responses"]
    assert "404" in paths["/api/v1/monitors/{monitor_id}"]["get"]["responses"]
    assert "404" in paths["/api/v1/monitors/{monitor_id}/results"]["get"]["responses"]
    assert "404" in paths["/api/v1/monitors/{monitor_id}/statistics"]["get"]["responses"]
    assert "409" in paths["/api/v1/monitors/{monitor_id}"]["patch"]["responses"]
    assert "404" in paths["/api/v1/monitors/{monitor_id}"]["delete"]["responses"]
