"""Durable monitor scheduling state and claims.

Revision ID: 7a9d2c4e6f81
Revises: 4f1a2b3c4d5e
Create Date: 2026-11-29
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "7a9d2c4e6f81"
down_revision: Union[str, Sequence[str], None] = "4f1a2b3c4d5e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "monitors",
        sa.Column("next_check_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "monitors",
        sa.Column("check_claimed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "monitors",
        sa.Column("claim_expires_at", sa.DateTime(timezone=True), nullable=True),
    )

    op.execute(
        """
        UPDATE monitors
        SET next_check_at = COALESCE(
            latest.checked_at,
            monitors.created_at,
            CURRENT_TIMESTAMP
        ) + (monitors.interval_seconds * INTERVAL '1 second')
        FROM (
            SELECT monitor_id, MAX(checked_at) AS checked_at
            FROM monitor_results
            GROUP BY monitor_id
        ) AS latest
        WHERE latest.monitor_id = monitors.id
        """
    )
    op.execute(
        """
        UPDATE monitors
        SET next_check_at = COALESCE(created_at, CURRENT_TIMESTAMP)
        WHERE next_check_at IS NULL
        """
    )

    op.create_index(
        "idx_monitors_due_schedule",
        "monitors",
        ["next_check_at", "id"],
        postgresql_where=sa.text("status = 'active'"),
    )
    op.create_index(
        "idx_monitors_due_user_schedule",
        "monitors",
        ["user_id", "next_check_at", "id"],
        postgresql_where=sa.text("status = 'active'"),
    )


def downgrade() -> None:
    op.drop_index("idx_monitors_due_user_schedule", table_name="monitors")
    op.drop_index("idx_monitors_due_schedule", table_name="monitors")

    op.drop_column("monitors", "claim_expires_at")
    op.drop_column("monitors", "check_claimed_at")
    op.drop_column("monitors", "next_check_at")
