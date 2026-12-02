import sys
from datetime import datetime, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool, StaticPool

import app.db.database as database_module
from app.core.config import settings
from app.models.monitor import Monitor
from app.models.monitor_result import MonitorResult
from app.models.phase4 import DailyMonitorStat, RetentionState
from app.models.user import User
from app.services import retention
from tests.test_database import TEST_DATABASE_URL


BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRATCH_DATABASE_NAME = "averisq_retention_scratch_db"
NOW = datetime(2026, 2, 10, 12, tzinfo=timezone.utc)


class ScratchUrl:
    def __init__(self, url) -> None:
        self.url = url

    def __repr__(self) -> str:
        return "<redacted scratch database URL>"

MIGRATION_PATH = (
    BACKEND_DIR
    / "migrations"
    / "versions"
    / "9c4e7a1b2d60_harden_retention_cursor_bootstrap_and_insert_guard.py"
)
MIGRATION_SPEC = spec_from_file_location(
    "retention_hardening_migration_integration", MIGRATION_PATH
)
MIGRATION = module_from_spec(MIGRATION_SPEC)
MIGRATION_SPEC.loader.exec_module(MIGRATION)


def _admin_engine():
    url = make_url(TEST_DATABASE_URL)
    if url.database != "averisq_test_db":
        raise RuntimeError("Refusing to use a scratch database from an unsafe test URL")
    return create_engine(
        url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )


def _drop_scratch_database(engine) -> None:
    with engine.connect() as connection:
        connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :name AND pid <> pg_backend_pid()"
            ),
            {"name": SCRATCH_DATABASE_NAME},
        )
        connection.execute(
            text(f'DROP DATABASE IF EXISTS "{SCRATCH_DATABASE_NAME}"')
        )


@pytest.fixture(scope="module")
def scratch_url():
    admin_engine = _admin_engine()
    _drop_scratch_database(admin_engine)
    with admin_engine.connect() as connection:
        connection.execute(
            text(f'CREATE DATABASE "{SCRATCH_DATABASE_NAME}"')
        )
    admin_engine.dispose()

    yield ScratchUrl(
        make_url(TEST_DATABASE_URL).set(database=SCRATCH_DATABASE_NAME)
    )

    admin_engine = _admin_engine()
    _drop_scratch_database(admin_engine)
    admin_engine.dispose()


@pytest.fixture(scope="module")
def alembic_config(scratch_url):
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))

    original_database_url = database_module.DATABASE_URL
    database_module.DATABASE_URL = scratch_url.url.render_as_string(
        hide_password=False
    )
    sys.modules.pop("migrations.env", None)

    try:
        command.upgrade(config, "head")
        yield config
    finally:
        database_module.DATABASE_URL = original_database_url
        sys.modules.pop("migrations.env", None)


@pytest.fixture
def scratch_engine(scratch_url):
    engine = create_engine(scratch_url.url, poolclass=NullPool)
    yield engine
    engine.dispose()


@pytest.fixture
def scratch_session(scratch_engine):
    connection = scratch_engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def retention_settings(monkeypatch):
    monkeypatch.setattr(settings, "retention_enabled", True)
    monkeypatch.setattr(settings, "retention_raw_results_days", 7)
    monkeypatch.setattr(settings, "retention_daily_stats_days", 30)
    monkeypatch.setattr(settings, "retention_resolved_incidents_days", 30)
    monkeypatch.setattr(settings, "retention_notifications_days", 14)
    monkeypatch.setattr(settings, "retention_batch_size", 1000)


def _create_monitor(session):
    user = User(
        id=uuid4(),
        email=f"retention-scratch-{uuid4()}@example.com",
        password_hash="test_hash",
    )
    session.add(user)
    session.flush()
    monitor = Monitor(
        id=uuid4(),
        user_id=user.id,
        name="Scratch Retention Monitor",
        url="https://example.com",
        interval=60,
        status="active",
    )
    session.add(monitor)
    session.flush()
    return monitor


def _create_result(session, monitor_id, checked_at):
    result = MonitorResult(
        id=uuid4(),
        monitor_id=monitor_id,
        status_code=200,
        response_time_ms=100,
        is_success=True,
        error_message=None,
        checked_at=checked_at,
    )
    session.add(result)
    session.flush()
    return result


def _set_established_cursor(session, cursor):
    state = session.get(RetentionState, retention.ROLLUP_STATE_NAME)
    state.last_cursor_value = retention._format_cursor(cursor)
    state.cursor_provenance = retention.ESTABLISHED_PROVENANCE
    session.flush()


def _trigger_exists(connection) -> bool:
    return bool(
        connection.execute(
            text(
                "SELECT EXISTS ("
                "SELECT 1 FROM pg_trigger "
                "WHERE tgrelid = 'public.monitor_results'::regclass "
                "AND tgname = :name AND NOT tgisinternal"
                ")",
            ),
            {"name": MIGRATION.TRIGGER_NAME},
        ).scalar()
    )


def test_migration_adds_trigger_and_supports_downgrade(alembic_config, scratch_engine):
    with scratch_engine.connect() as connection:
        assert _trigger_exists(connection)
        assert "cursor_provenance" in [
            column["name"]
            for column in inspect(connection).get_columns("retention_state")
        ]
        assert connection.scalar(
            text("SELECT version_num FROM alembic_version")
        ) == "e5c9a7b1d3f2"

    command.downgrade(alembic_config, MIGRATION.down_revision)

    with scratch_engine.connect() as connection:
        assert not _trigger_exists(connection)
        assert "cursor_provenance" not in [
            column["name"]
            for column in inspect(connection).get_columns("retention_state")
        ]
        assert connection.scalar(
            text("SELECT version_num FROM alembic_version")
        ) == MIGRATION.down_revision

    command.upgrade(alembic_config, "head")

    with scratch_engine.connect() as connection:
        assert _trigger_exists(connection)
        # The retention migration is no longer the head: the durable
        # post-check/analytics migration is applied on top of it.
        assert connection.scalar(
            text("SELECT version_num FROM alembic_version")
        ) == "e5c9a7b1d3f2"


def test_migration_trigger_rejects_historical_inserts(alembic_config, scratch_session):
    monitor = _create_monitor(scratch_session)
    _create_result(
        scratch_session,
        monitor.id,
        datetime(2026, 2, 8, 12, tzinfo=timezone.utc),
    )
    _set_established_cursor(
        scratch_session, datetime(2026, 2, 9, tzinfo=timezone.utc)
    )

    with pytest.raises(DBAPIError, match="precedes committed retention cursor"):
        _create_result(
            scratch_session,
            monitor.id,
            datetime(2026, 2, 8, 13, tzinfo=timezone.utc),
        )

    scratch_session.rollback()
    monitor = _create_monitor(scratch_session)
    _set_established_cursor(
        scratch_session, datetime(2026, 2, 9, tzinfo=timezone.utc)
    )
    accepted = _create_result(
        scratch_session,
        monitor.id,
        datetime(2026, 2, 9, tzinfo=timezone.utc),
    )
    assert accepted.id is not None


def test_trigger_waits_for_retention_cursor_lock(
    alembic_config, scratch_engine, scratch_session
):
    monitor = _create_monitor(scratch_session)
    scratch_session.commit()

    holder = scratch_engine.connect()
    holder_transaction = holder.begin()
    holder.execute(
        text(
            "SELECT last_cursor_value FROM retention_state "
            "WHERE name = :name FOR UPDATE"
        ),
        {"name": retention.ROLLUP_STATE_NAME},
    )

    try:
        writer = scratch_engine.connect()
        writer_transaction = writer.begin()
        writer.execute(text("SET lock_timeout = '1s'"))
        with pytest.raises(DBAPIError, match="lock timeout"):
            writer.execute(
                text(
                    "INSERT INTO monitor_results ("
                    "id, monitor_id, status_code, response_time_ms, "
                    "is_success, checked_at"
                    ") VALUES ("
                    "gen_random_uuid(), :monitor_id, 200, 100, true, :checked_at"
                    ")"
                ),
                {
                    "monitor_id": str(monitor.id),
                    "checked_at": datetime(2026, 2, 10, tzinfo=timezone.utc),
                },
            )
        writer_transaction.rollback()
        writer.close()
    finally:
        holder_transaction.rollback()
        holder.close()
        scratch_session.execute(text("DELETE FROM monitor_results"))
        scratch_session.execute(text("DELETE FROM monitors"))
        scratch_session.execute(text("DELETE FROM users"))
        scratch_session.commit()


def test_safe_baseline_uses_earliest_raw_day(alembic_config, scratch_session):
    monitor = _create_monitor(scratch_session)
    earliest = datetime(2026, 2, 6, 23, tzinfo=timezone.utc)
    _create_result(scratch_session, monitor.id, earliest)

    rolled_up = retention.rollup_daily_stats(scratch_session, now=NOW)

    assert rolled_up == 1
    state = scratch_session.get(RetentionState, retention.ROLLUP_STATE_NAME)
    assert state.cursor_provenance == retention.ESTABLISHED_PROVENANCE
    assert retention._parse_cursor(state.last_cursor_value) == datetime(
        2026, 2, 10, tzinfo=timezone.utc
    )
    stat_days = {
        stat.day for stat in scratch_session.scalars(select(DailyMonitorStat)).all()
    }
    assert stat_days == {earliest.date()}


def test_advisory_lock_is_not_left_on_pooled_connection(
    alembic_config, retention_settings, monkeypatch, scratch_url
):
    monkeypatch.setattr(retention, "_advisory_unlock", lambda db: False)
    engine = create_engine(scratch_url.url, poolclass=StaticPool)
    first_session = Session(engine)
    try:
        retention.run_retention(first_session, now=NOW)
    finally:
        first_session.close()

    second_session = Session(engine)
    try:
        acquired = second_session.scalar(
            text("SELECT pg_try_advisory_lock(:key)"),
            {"key": retention.RETENTION_LOCK_KEY},
        )
        assert acquired is True
        assert second_session.scalar(
            text("SELECT pg_advisory_unlock(:key)"),
            {"key": retention.RETENTION_LOCK_KEY},
        ) is True
    finally:
        second_session.close()
        engine.dispose()
