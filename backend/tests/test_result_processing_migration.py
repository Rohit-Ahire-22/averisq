from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
MIGRATION_PATH = (
    BACKEND_DIR
    / "migrations"
    / "versions"
    / "e5c9a7b1d3f2_add_result_processing_and_rollup_samples.py"
)


class _RecordingOp:
    def __init__(self):
        self.added_columns = []
        self.dropped_columns = []
        self.created_tables = []
        self.created_indexes = []
        self.dropped_indexes = []
        self.dropped_tables = []

    def add_column(self, table_name, column, **kwargs):
        self.added_columns.append((table_name, column, kwargs))

    def drop_column(self, table_name, column_name, **kwargs):
        self.dropped_columns.append((table_name, column_name, kwargs))

    def create_table(self, table_name, *args, **kwargs):
        self.created_tables.append((table_name, args, kwargs))

    def create_index(self, name, table_name, columns, **kwargs):
        self.created_indexes.append((name, table_name, columns, kwargs))

    def drop_index(self, name, table_name=None, **kwargs):
        self.dropped_indexes.append((name, table_name, kwargs))

    def drop_table(self, table_name, **kwargs):
        self.dropped_tables.append((table_name, kwargs))


def _load_migration():
    spec = spec_from_file_location("result_processing_migration_under_test", MIGRATION_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _recording_migration():
    migration = _load_migration()
    recorder = _RecordingOp()
    migration.op = recorder
    return migration, recorder


def test_migration_extends_linear_head():
    migration = _load_migration()

    assert migration.revision == "e5c9a7b1d3f2"
    assert migration.down_revision == "9c4e7a1b2d60"


def test_upgrade_adds_rollup_columns_and_durable_work_table():
    migration, recorder = _recording_migration()

    migration.upgrade()

    assert [
        (table_name, column.name)
        for table_name, column, _ in recorder.added_columns
    ] == [
        ("daily_monitor_stats", "last_checked_at"),
        ("daily_monitor_stats", "response_time_samples"),
    ]
    assert [table_name for table_name, _, _ in recorder.created_tables] == [
        "monitor_result_processing"
    ]

    columns, constraints = recorder.created_tables[0][1], []
    for item in columns:
        if hasattr(item, "name") and item.__class__.__name__ == "CheckConstraint":
            constraints.append(item.name)
    assert set(constraints) == {
        "check_monitor_result_processing_status",
        "check_monitor_result_processing_attempt_count",
        "check_monitor_result_processing_max_attempts",
    }
    assert [name for name, _, _, _ in recorder.created_indexes] == [
        "idx_monitor_result_processing_queue",
        "idx_monitor_result_processing_monitor",
    ]


def test_downgrade_reverses_upgrade_without_touching_other_tables():
    migration, recorder = _recording_migration()

    migration.downgrade()

    assert [name for name, _, _ in recorder.dropped_indexes] == [
        "idx_monitor_result_processing_monitor",
        "idx_monitor_result_processing_queue",
    ]
    assert [table_name for table_name, _ in recorder.dropped_tables] == [
        "monitor_result_processing"
    ]
    assert [
        (table_name, column_name)
        for table_name, column_name, _ in recorder.dropped_columns
    ] == [
        ("daily_monitor_stats", "response_time_samples"),
        ("daily_monitor_stats", "last_checked_at"),
    ]
