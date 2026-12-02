"""Add durable post-check work and analytics rollup sample columns.

Revision ID: e5c9a7b1d3f2
Revises: 9c4e7a1b2d60
Create Date: 2026-12-01
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "e5c9a7b1d3f2"
down_revision: Union[str, Sequence[str], None] = "9c4e7a1b2d60"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Analytics needs the exact response-time population and the newest
    # observation from each retained daily rollup. Existing rollup rows keep
    # NULL values, which callers report explicitly as incomplete data.
    op.add_column(
        "daily_monitor_stats",
        sa.Column("last_checked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "daily_monitor_stats",
        sa.Column("response_time_samples", postgresql.JSONB(), nullable=True),
    )

    # One durable work row is committed in the same transaction as each
    # monitor_result. Reclaiming this row retries downstream incident and
    # notification processing without requiring another check.
    op.create_table(
        "monitor_result_processing",
        sa.Column(
            "result_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "monitor_results.id",
                ondelete="CASCADE",
                name="fk_result_processing_result",
            ),
            primary_key=True,
        ),
        sa.Column(
            "monitor_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "monitors.id",
                ondelete="CASCADE",
                name="fk_result_processing_monitor",
            ),
            nullable=False,
        ),
        sa.Column(
            "status",
            sa.String(length=20),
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
            "next_attempt_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "claim_expires_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column("last_error", sa.Text(), nullable=True),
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
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'COMPLETED', 'FAILED')",
            name="check_monitor_result_processing_status",
        ),
        sa.CheckConstraint(
            "attempt_count >= 0",
            name="check_monitor_result_processing_attempt_count",
        ),
        sa.CheckConstraint(
            "max_attempts > 0",
            name="check_monitor_result_processing_max_attempts",
        ),
    )
    op.create_index(
        "idx_monitor_result_processing_queue",
        "monitor_result_processing",
        ["status", "next_attempt_at"],
    )
    op.create_index(
        "idx_monitor_result_processing_monitor",
        "monitor_result_processing",
        ["monitor_id"],
    )


def downgrade() -> None:
    op.drop_index(
        "idx_monitor_result_processing_monitor",
        table_name="monitor_result_processing",
    )
    op.drop_index(
        "idx_monitor_result_processing_queue",
        table_name="monitor_result_processing",
    )
    op.drop_table("monitor_result_processing")

    op.drop_column("daily_monitor_stats", "response_time_samples")
    op.drop_column("daily_monitor_stats", "last_checked_at")
