from __future__ import annotations

import importlib.util
from pathlib import Path

import sqlalchemy as sa

from app.models.monitor import Monitor


BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATION_PATH = (
    BACKEND_DIR
    / "migrations"
    / "versions"
    / "7a9d2c4e6f81_add_monitor_schedule_state.py"
)

spec = importlib.util.spec_from_file_location(
    "monitor_schedule_migration",
    MIGRATION_PATH,
)
migration = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(migration)


class RecordingOp:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple, dict]] = []

    def _record(self, name: str, *args, **kwargs) -> None:
        self.calls.append((name, args, kwargs))

    def add_column(self, *args, **kwargs) -> None:
        self._record("add_column", *args, **kwargs)

    def create_index(self, *args, **kwargs) -> None:
        self._record("create_index", *args, **kwargs)

    def execute(self, *args, **kwargs) -> None:
        self._record("execute", *args, **kwargs)

    def drop_index(self, *args, **kwargs) -> None:
        self._record("drop_index", *args, **kwargs)

    def drop_column(self, *args, **kwargs) -> None:
        self._record("drop_column", *args, **kwargs)


def test_migration_chain_metadata():
    assert migration.revision == "7a9d2c4e6f81"
    assert migration.down_revision == "4f1a2b3c4d5e"


def test_migration_upgrade_adds_schedule_state_and_backfills(monkeypatch):
    recording_op = RecordingOp()
    monkeypatch.setattr(migration, "op", recording_op)

    migration.upgrade()

    added_columns = [
        args[1].name
        for name, args, _kwargs in recording_op.calls
        if name == "add_column" and args[0] == "monitors"
    ]
    assert added_columns == [
        "next_check_at",
        "check_claimed_at",
        "claim_expires_at",
    ]

    created_indexes = [
        args[0]
        for name, args, _kwargs in recording_op.calls
        if name == "create_index"
    ]
    assert created_indexes == [
        "idx_monitors_due_schedule",
        "idx_monitors_due_user_schedule",
    ]

    statements = [
        args[0]
        for name, args, _kwargs in recording_op.calls
        if name == "execute"
    ]
    assert len(statements) == 2
    assert "MAX(checked_at)" in statements[0]
    assert "interval_seconds * INTERVAL '1 second'" in statements[0]
    assert "COALESCE(created_at, CURRENT_TIMESTAMP)" in statements[1]
    assert all("DELETE" not in statement.upper() for statement in statements)
    assert all("DROP TABLE" not in statement.upper() for statement in statements)


def test_migration_downgrade_removes_only_added_schedule_state(monkeypatch):
    recording_op = RecordingOp()
    monkeypatch.setattr(migration, "op", recording_op)

    migration.downgrade()

    dropped_indexes = [
        args[0]
        for name, args, _kwargs in recording_op.calls
        if name == "drop_index"
    ]
    assert dropped_indexes == [
        "idx_monitors_due_user_schedule",
        "idx_monitors_due_schedule",
    ]

    dropped_columns = [
        args[1]
        for name, args, _kwargs in recording_op.calls
        if name == "drop_column"
    ]
    assert dropped_columns == [
        "claim_expires_at",
        "check_claimed_at",
        "next_check_at",
    ]

    assert not any(name == "execute" for name, _args, _kwargs in recording_op.calls)


def test_orm_matches_migration_schedule_state():
    column_names = set(Monitor.__table__.columns.keys())
    index_names = {index.name for index in Monitor.__table__.indexes}

    assert {
        "next_check_at",
        "check_claimed_at",
        "claim_expires_at",
    }.issubset(column_names)
    assert {
        "idx_monitors_due_schedule",
        "idx_monitors_due_user_schedule",
    }.issubset(index_names)

    next_check_at = Monitor.__table__.columns["next_check_at"]
    check_claimed_at = Monitor.__table__.columns["check_claimed_at"]
    claim_expires_at = Monitor.__table__.columns["claim_expires_at"]

    assert isinstance(next_check_at.type, sa.DateTime)
    assert next_check_at.type.timezone is True
    assert isinstance(check_claimed_at.type, sa.DateTime)
    assert check_claimed_at.type.timezone is True
    assert isinstance(claim_expires_at.type, sa.DateTime)
    assert claim_expires_at.type.timezone is True
