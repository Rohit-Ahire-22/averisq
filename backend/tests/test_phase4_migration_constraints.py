from importlib.util import module_from_spec, spec_from_file_location
import json
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATION_PATH = (
    BACKEND_DIR
    / "migrations"
    / "versions"
    / "4f1a2b3c4d5e_phase4_limits_rate_limits_retention.py"
)


class _RecordingOp:
    def __init__(self):
        self.check_constraints = []
        self.indexes = []
        self.tables = []

    def create_check_constraint(self, name, table_name, condition, **kwargs):
        self.check_constraints.append((name, table_name, condition, kwargs))

    def create_index(self, name, table_name, columns, **kwargs):
        self.indexes.append((name, table_name, columns, kwargs))

    def create_table(self, name, *args, **kwargs):
        self.tables.append((name, args, kwargs))


def _load_migration():
    spec = spec_from_file_location("phase4_migration_under_test", MIGRATION_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _upgrade_with_recorder():
    migration = _load_migration()
    recorder = _RecordingOp()
    migration.op = recorder
    migration.upgrade()
    return migration, recorder


def test_phase4_migration_constraints_use_octet_length():
    migration, recorder = _upgrade_with_recorder()

    assert migration.revision == "4f1a2b3c4d5e"
    assert migration.down_revision == "d4e6f8a9b0c2"

    constraints = {
        name: (condition, kwargs)
        for name, _, condition, kwargs in recorder.check_constraints
    }
    assert constraints == {
        "ck_monitors_interval_phase4": (
            "interval_seconds >= 60 AND interval_seconds <= 3600",
            {"postgresql_not_valid": True},
        ),
        "ck_monitors_timeout_phase4": (
            "timeout_seconds <= 15",
            {"postgresql_not_valid": True},
        ),
        "ck_monitors_request_body_phase4": (
            "octet_length(request_body) <= 4096",
            {"postgresql_not_valid": True},
        ),
        "ck_monitors_request_headers_phase4": (
            "octet_length(request_headers_json) <= 5760",
            {"postgresql_not_valid": True},
        ),
    }

    assert [name for name, _, _, _ in recorder.indexes] == [
        "idx_monitors_user_status_created",
        "idx_monitor_results_checked_at",
        "idx_monitor_results_monitor_checked_id",
        "idx_monitor_results_success_checked",
        "idx_incidents_monitor_status_opened",
        "idx_incidents_resolved_at",
        "idx_notification_deliveries_queue_order",
        "idx_notification_deliveries_status_updated",
        "idx_notification_events_created",
        "idx_status_pages_user_created",
        "idx_rate_limit_counters_expires_at",
        "idx_daily_monitor_stats_monitor_day",
        "idx_daily_monitor_stats_day",
    ]
    assert [name for name, _, _ in recorder.tables] == [
        "rate_limit_counters",
        "daily_monitor_stats",
        "retention_state",
    ]


def test_unicode_shows_character_count_is_not_byte_count():
    _, recorder = _upgrade_with_recorder()
    constraints = {
        name: condition for name, _, condition, _ in recorder.check_constraints
    }

    body_condition = constraints["ck_monitors_request_body_phase4"]
    header_condition = constraints["ck_monitors_request_headers_phase4"]
    assert body_condition == "octet_length(request_body) <= 4096"
    assert header_condition == "octet_length(request_headers_json) <= 5760"

    unicode_body = "é" * 4096
    assert len(unicode_body) == 4096
    assert len(unicode_body.encode("utf-8")) == 8192

    byte_limited_body = "é" * 2048
    assert len(byte_limited_body) == 2048
    assert len(byte_limited_body.encode("utf-8")) == 4096

    unicode_header_json = json.dumps(
        {"X-Note": "é" * 16},
        ensure_ascii=False,
    )
    assert len(unicode_header_json.encode("utf-8")) > len(unicode_header_json)
