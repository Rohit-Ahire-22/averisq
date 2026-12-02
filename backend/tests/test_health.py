import pytest

from app.api.health import check_database_connectivity
from app.db.database import get_db
from app.main import app


@pytest.fixture(autouse=True)
def health_database_override(client):
    app.dependency_overrides[check_database_connectivity] = lambda: True

    yield

    app.dependency_overrides.pop(check_database_connectivity, None)


def test_liveness_returns_ok_without_database(client):
    def database_must_not_be_called():
        raise AssertionError("liveness must not check the database")

    app.dependency_overrides[check_database_connectivity] = (
        database_must_not_be_called
    )

    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_returns_ready_when_database_is_available(client):
    app.dependency_overrides[check_database_connectivity] = lambda: True

    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_readiness_fails_safely_when_database_is_unavailable(client):
    app.dependency_overrides[check_database_connectivity] = lambda: False

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unavailable",
        "detail": "Service unavailable",
    }

    response_text = response.text.lower()

    for leaked_text in (
        "select 1",
        "traceback",
        "password",
        "psycopg",
        "sentinel_db",
        "averisq_test_db",
    ):
        assert leaked_text not in response_text


def test_database_connectivity_check_returns_false_on_exception(monkeypatch):
    class FailingSession:
        def execute(self, statement):
            raise RuntimeError("secret database detail")

        def close(self):
            return None

    monkeypatch.setattr(
        "app.db.database.SessionLocal",
        lambda: FailingSession(),
    )

    assert check_database_connectivity() is False


def test_readiness_does_not_use_request_database_dependency(client):
    def request_db_must_not_be_called():
        raise AssertionError("readiness must not use the request DB dependency")

    app.dependency_overrides[get_db] = request_db_must_not_be_called
    app.dependency_overrides[check_database_connectivity] = lambda: True

    response = client.get("/health/ready")

    assert response.status_code == 200
