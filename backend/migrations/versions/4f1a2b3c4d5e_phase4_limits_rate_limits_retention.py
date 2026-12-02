"""Phase 4 resource limits, rate limiting and retention tables.

Revision ID: 4f1a2b3c4d5e
Revises: d4e6f8a9b0c2
Create Date: 2026-11-29
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "4f1a2b3c4d5e"
down_revision: Union[str, Sequence[str], None] = "d4e6f8a9b0c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


MIN_INTERVAL = 60
MAX_INTERVAL = 3600
MAX_TIMEOUT = 15
MAX_BODY_BYTES = 4096
MAX_HEADERS_SERIALIZED_BYTES = 10 * (64 + 512)


def upgrade() -> None:
    # NOT VALID keeps pre-existing rows intact while enforcing the new
    # limits on every INSERT and UPDATE.
    op.create_check_constraint(
        "ck_monitors_interval_phase4",
        "monitors",
        f"interval_seconds >= {MIN_INTERVAL} AND interval_seconds <= {MAX_INTERVAL}",
        postgresql_not_valid=True,
    )
    op.create_check_constraint(
        "ck_monitors_timeout_phase4",
        "monitors",
        f"timeout_seconds <= {MAX_TIMEOUT}",
        postgresql_not_valid=True,
    )
    op.create_check_constraint(
        "ck_monitors_request_body_phase4",
        "monitors",
        f"octet_length(request_body) <= {MAX_BODY_BYTES}",
        postgresql_not_valid=True,
    )
    op.create_check_constraint(
        "ck_monitors_request_headers_phase4",
        "monitors",
        (
            "octet_length(request_headers_json) <= "
            f"{MAX_HEADERS_SERIALIZED_BYTES}"
        ),
        postgresql_not_valid=True,
    )

    op.create_index(
        "idx_monitors_user_status_created",
        "monitors",
        ["user_id", "status", sa.text("created_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "idx_monitor_results_checked_at",
        "monitor_results",
        [sa.text("checked_at DESC")],
    )
    op.create_index(
        "idx_monitor_results_monitor_checked_id",
        "monitor_results",
        ["monitor_id", sa.text("checked_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "idx_monitor_results_success_checked",
        "monitor_results",
        ["monitor_id", "is_success", sa.text("checked_at DESC")],
    )
    op.create_index(
        "idx_incidents_monitor_status_opened",
        "incidents",
        ["monitor_id", "status", sa.text("opened_at DESC"), sa.text("id DESC")],
    )
    op.create_index(
        "idx_incidents_resolved_at",
        "incidents",
        [sa.text("resolved_at")],
        postgresql_where=sa.text("status = 'RESOLVED'"),
    )
    op.create_index(
        "idx_notification_deliveries_queue_order",
        "notification_deliveries",
        ["status", sa.text("created_at ASC"), sa.text("id ASC")],
    )
    op.create_index(
        "idx_notification_deliveries_status_updated",
        "notification_deliveries",
        ["status", sa.text("updated_at")],
    )
    op.create_index(
        "idx_notification_events_created",
        "notification_events",
        [sa.text("created_at ASC"), sa.text("id ASC")],
    )
    op.create_index(
        "idx_status_pages_user_created",
        "status_pages",
        ["user_id", sa.text("created_at DESC"), sa.text("id DESC")],
    )

    op.create_table(
        "rate_limit_counters",
        sa.Column("bucket_key", sa.String(length=255), primary_key=True),
        sa.Column(
            "window_start", sa.DateTime(timezone=True), nullable=False
        ),
        sa.Column("count", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "idx_rate_limit_counters_expires_at",
        "rate_limit_counters",
        ["expires_at"],
    )

    op.create_table(
        "daily_monitor_stats",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "monitor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("monitors.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("total_checks", sa.Integer(), nullable=False),
        sa.Column("successful_checks", sa.Integer(), nullable=False),
        sa.Column("failed_checks", sa.Integer(), nullable=False),
        sa.Column("avg_response_time_ms", sa.Integer(), nullable=False),
        sa.Column("min_response_time_ms", sa.Integer(), nullable=False),
        sa.Column("max_response_time_ms", sa.Integer(), nullable=False),
        sa.Column("p95_response_time_ms", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.UniqueConstraint(
            "monitor_id", "day", name="uq_daily_monitor_stats_monitor_day"
        ),
    )
    op.create_index(
        "idx_daily_monitor_stats_monitor_day",
        "daily_monitor_stats",
        ["monitor_id", sa.text("day DESC")],
    )
    op.create_index("idx_daily_monitor_stats_day", "daily_monitor_stats", ["day"])

    op.create_table(
        "retention_state",
        sa.Column("name", sa.String(length=64), primary_key=True),
        sa.Column("last_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_cursor_value", sa.Text(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
    )


def downgrade() -> None:
    op.drop_table("retention_state")
    op.drop_index("idx_daily_monitor_stats_day", table_name="daily_monitor_stats")
    op.drop_index(
        "idx_daily_monitor_stats_monitor_day", table_name="daily_monitor_stats"
    )
    op.drop_table("daily_monitor_stats")

    op.drop_index(
        "idx_rate_limit_counters_expires_at", table_name="rate_limit_counters"
    )
    op.drop_table("rate_limit_counters")

    op.drop_index("idx_status_pages_user_created", table_name="status_pages")
    op.drop_index("idx_notification_events_created", table_name="notification_events")
    op.drop_index(
        "idx_notification_deliveries_status_updated",
        table_name="notification_deliveries",
    )
    op.drop_index(
        "idx_notification_deliveries_queue_order",
        table_name="notification_deliveries",
    )
    op.drop_index("idx_incidents_resolved_at", table_name="incidents")
    op.drop_index("idx_incidents_monitor_status_opened", table_name="incidents")
    op.drop_index(
        "idx_monitor_results_success_checked", table_name="monitor_results"
    )
    op.drop_index(
        "idx_monitor_results_monitor_checked_id", table_name="monitor_results"
    )
    op.drop_index("idx_monitor_results_checked_at", table_name="monitor_results")
    op.drop_index("idx_monitors_user_status_created", table_name="monitors")

    op.drop_constraint(
        "ck_monitors_request_headers_phase4", "monitors", type_="check"
    )
    op.drop_constraint("ck_monitors_request_body_phase4", "monitors", type_="check")
    op.drop_constraint("ck_monitors_timeout_phase4", "monitors", type_="check")
    op.drop_constraint("ck_monitors_interval_phase4", "monitors", type_="check")
