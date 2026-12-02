"""add notification events and deliveries

Revision ID: f4b7c2e9d5a1
Revises: a7c3e91f2b4d
Create Date: 2026-11-24 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'f4b7c2e9d5a1'
down_revision: Union[str, Sequence[str], None] = 'a7c3e91f2b4d'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "notification_events",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("monitor_id", sa.UUID(), nullable=False),
        sa.Column("incident_id", sa.UUID(), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("monitor_name", sa.String(length=100), nullable=False),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "event_type IN ('INCIDENT_OPENED', 'INCIDENT_RESOLVED')",
            name="check_notification_event_type",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_notification_event_user",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["monitor_id"],
            ["monitors.id"],
            name="fk_notification_event_monitor",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["incident_id"],
            ["incidents.id"],
            name="fk_notification_event_incident",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_notification_events_user_created",
        "notification_events",
        ["user_id", sa.text("created_at DESC"), sa.text("id DESC")],
        unique=False,
    )
    op.create_index(
        "idx_notification_events_monitor",
        "notification_events",
        ["monitor_id"],
        unique=False,
    )
    op.create_index(
        "idx_notification_events_incident",
        "notification_events",
        ["incident_id"],
        unique=False,
    )
    op.create_index(
        "uq_notification_events_idempotency",
        "notification_events",
        ["idempotency_key"],
        unique=True,
    )

    op.create_table(
        "notification_deliveries",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("event_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=50), nullable=False),
        sa.Column(
            "status",
            sa.String(length=24),
            nullable=False,
            server_default=sa.text("'PENDING'"),
        ),
        sa.Column(
            "attempt_count",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "max_attempts",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("5"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("provider_reference", sa.String(length=255), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'DELIVERED', 'FAILED', 'PERMANENT_FAILED')",
            name="check_notification_delivery_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="check_notification_attempt_count",
        ),
        sa.CheckConstraint(
            "max_attempts > 0",
            name="check_notification_max_attempts",
        ),
        sa.ForeignKeyConstraint(
            ["event_id"],
            ["notification_events.id"],
            name="fk_notification_delivery_event",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_notification_deliveries_event",
        "notification_deliveries",
        ["event_id"],
        unique=False,
    )
    op.create_index(
        "idx_notification_deliveries_queue",
        "notification_deliveries",
        ["status", "next_retry_at"],
        unique=False,
    )
    op.create_index(
        "uq_notification_deliveries_event_provider",
        "notification_deliveries",
        ["event_id", "provider"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index(
        "uq_notification_deliveries_event_provider",
        table_name="notification_deliveries",
    )
    op.drop_index(
        "idx_notification_deliveries_queue",
        table_name="notification_deliveries",
    )
    op.drop_index(
        "idx_notification_deliveries_event",
        table_name="notification_deliveries",
    )
    op.drop_table("notification_deliveries")
    op.drop_index(
        "uq_notification_events_idempotency",
        table_name="notification_events",
    )
    op.drop_index(
        "idx_notification_events_incident",
        table_name="notification_events",
    )
    op.drop_index(
        "idx_notification_events_monitor",
        table_name="notification_events",
    )
    op.drop_index(
        "idx_notification_events_user_created",
        table_name="notification_events",
    )
    op.drop_table("notification_events")
