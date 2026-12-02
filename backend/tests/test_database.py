import os
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.engine import make_url

from app.db.base import Base
import app.models
from uuid import uuid4,UUID
from app.models.user import User

BACKEND_DIR = Path(__file__).resolve().parents[1]

load_dotenv(BACKEND_DIR / ".env")

TEST_DATABASE_URL = os.environ["TEST_DATABASE_URL"]

database_name = make_url(TEST_DATABASE_URL).database

if database_name != "averisq_test_db":
    raise RuntimeError(
        "Tests can only run against averisq_test_db"
    )

test_engine = create_engine(
    TEST_DATABASE_URL,
    pool_pre_ping=True
)

TestSessionLocal = sessionmaker(
    bind=test_engine,
    autoflush=False,
    autocommit=False
)

def test_database_session_rollback(db_session):
    from app.models.monitor import Monitor

    test_user = User(
        id=UUID("550e8400-e29b-41d4-a716-446655440000"),
        email="test@example.com",
        password_hash="test_hash"
    )

    db_session.add(test_user)
    db_session.flush()

    monitor = Monitor(
        id=uuid4(),
        user_id=UUID("550e8400-e29b-41d4-a716-446655440000"),
        name="Rollback Test",
        url="https://example.com",
        interval=60,
        status="active"
    )

    db_session.add(monitor)
    db_session.commit()

    saved_monitor = db_session.get(Monitor, monitor.id)

    assert saved_monitor is not None
    assert saved_monitor.name == "Rollback Test"

def test_monitor_does_not_persist(db_session):
    from sqlalchemy import select
    from app.models.monitor import Monitor

    statement = select(Monitor).where(
        Monitor.name == "Rollback Test"
    )

    monitor = db_session.scalar(statement)

    assert monitor is None

def test_monitor_lifecycle(authenticated_client):
    # Create a monitor
    create_response = authenticated_client.post(
        "/api/v1/monitors/",
        json={
            "name": "Lifecycle Monitor",
            "url": "https://example.com",
            "interval": 60
        }
    )

    assert create_response.status_code == 201

    monitor_id = create_response.json()["id"]

    # 1. Retrieve the monitor
    get_response = authenticated_client.get(
        f"/api/v1/monitors/{monitor_id}"
    )

    assert get_response.status_code == 200
    assert get_response.json()["name"] == "Lifecycle Monitor"

    # 2. Update the monitor
    update_response = authenticated_client.patch(
        f"/api/v1/monitors/{monitor_id}",
        json={"name": "Updated Monitor"}
    )

    assert update_response.status_code == 200
    assert update_response.json()["name"] == "Updated Monitor"

    # 3. Delete the monitor
    delete_response = authenticated_client.delete(
        f"/api/v1/monitors/{monitor_id}"
    )

    assert delete_response.status_code == 204
    assert delete_response.content == b""

    # 4. Confirm it no longer exists
    missing_response = authenticated_client.get(
        f"/api/v1/monitors/{monitor_id}"
    )

    assert missing_response.status_code == 404

def test_monitor_not_found(authenticated_client):
    missing_id = UUID("00000000-0000-0000-0000-000000000001")

    # GET
    get_response = authenticated_client.get(
        f"/api/v1/monitors/{missing_id}"
    )
    assert get_response.status_code == 404

    # PATCH
    update_response = authenticated_client.patch(
        f"/api/v1/monitors/{missing_id}",
        json={"name": "Updated"}
    )
    assert update_response.status_code == 404

    # DELETE
    delete_response = authenticated_client.delete(
        f"/api/v1/monitors/{missing_id}"
    )
    assert delete_response.status_code == 404


def test_foreign_key_constraint_names_match_migration():
    from app.models.monitor import Monitor
    from app.models.monitor_result import MonitorResult
    from app.models.incident import Incident
    from app.models.notification import NotificationEvent, NotificationDelivery

    monitor_fks = list(Monitor.__table__.foreign_keys)
    result_fks = list(MonitorResult.__table__.foreign_keys)
    incident_fks = list(Incident.__table__.foreign_keys)
    event_fks = {fk.name for fk in NotificationEvent.__table__.foreign_keys}
    delivery_fks = {fk.name for fk in NotificationDelivery.__table__.foreign_keys}

    assert len(monitor_fks) == 1
    assert monitor_fks[0].name == "fk_monitor_user"
    assert len(result_fks) == 1
    assert result_fks[0].name == "fk_result_monitor"
    assert len(incident_fks) == 1
    assert incident_fks[0].name == "fk_incident_monitor"
    assert event_fks == {
        "fk_notification_event_user",
        "fk_notification_event_monitor",
        "fk_notification_event_incident",
    }
    assert delivery_fks == {"fk_notification_delivery_event"}


def test_notification_constraints_and_indexes_are_declared():
    from app.models.notification import NotificationEvent, NotificationDelivery

    event_checks = {c.name for c in NotificationEvent.__table__.constraints if c.name}
    delivery_checks = {c.name for c in NotificationDelivery.__table__.constraints if c.name}
    event_indexes = {i.name for i in NotificationEvent.__table__.indexes}
    delivery_indexes = {i.name for i in NotificationDelivery.__table__.indexes}

    assert "check_notification_event_type" in event_checks
    assert "uq_notification_events_idempotency" in event_indexes
    assert "idx_notification_events_user_created" in event_indexes
    assert "idx_notification_events_user_unread" in event_indexes
    assert "check_notification_delivery_status" in delivery_checks
    assert "uq_notification_deliveries_event_provider" in delivery_indexes
    assert "idx_notification_deliveries_queue" in delivery_indexes


def test_alembic_revision_chain_is_linear_and_ends_at_expected_head():
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    script = ScriptDirectory.from_config(config)

    assert [revision.revision for revision in script.walk_revisions()] == [
        "e5c9a7b1d3f2",
        "9c4e7a1b2d60",
        "7a9d2c4e6f81",
        "4f1a2b3c4d5e",
        "d4e6f8a9b0c2",
        "c1d2e3f4a5b6",
        "b9e7a1c4d6f8",
        "e9b1c4d7f2a3",
        "c8d1e2f3a4b5",
        "f4b7c2e9d5a1",
        "a7c3e91f2b4d",
        "d3f8b2a6c914",
        "b6362a0c6d9f",
    ]
    assert script.get_current_head() == "e5c9a7b1d3f2"

