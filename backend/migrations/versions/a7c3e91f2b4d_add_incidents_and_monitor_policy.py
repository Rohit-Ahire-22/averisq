"""add incidents and monitor incident policy

Revision ID: a7c3e91f2b4d
Revises: d3f8b2a6c914
Create Date: 2026-11-24 00:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'a7c3e91f2b4d'
down_revision: Union[str, Sequence[str], None] = 'd3f8b2a6c914'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "monitors",
        sa.Column(
            "failure_threshold",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("3"),
        ),
    )
    op.add_column(
        "monitors",
        sa.Column(
            "recovery_threshold",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("2"),
        ),
    )
    op.add_column(
        "monitors",
        sa.Column(
            "last_evaluated_checked_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )
    op.add_column(
        "monitors",
        sa.Column(
            "last_evaluated_result_id",
            sa.UUID(),
            nullable=True,
        ),
    )
    op.create_check_constraint(
        "check_failure_threshold",
        "monitors",
        "failure_threshold >= 1 AND failure_threshold <= 100",
    )
    op.create_check_constraint(
        "check_recovery_threshold",
        "monitors",
        "recovery_threshold >= 1 AND recovery_threshold <= 100",
    )

    op.create_table(
        "incidents",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("monitor_id", sa.UUID(), nullable=False),
        sa.Column(
            "status",
            sa.String(length=10),
            nullable=False,
            server_default=sa.text("'OPEN'"),
        ),
        sa.Column(
            "opened_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "status IN ('OPEN', 'RESOLVED')",
            name="check_incident_status",
        ),
        sa.ForeignKeyConstraint(
            ["monitor_id"],
            ["monitors.id"],
            name="fk_incident_monitor",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "idx_incidents_monitor_opened",
        "incidents",
        ["monitor_id", sa.text("opened_at DESC"), sa.text("id DESC")],
        unique=False,
    )
    op.create_index(
        "idx_incidents_status_opened",
        "incidents",
        ["status", sa.text("opened_at DESC"), sa.text("id DESC")],
        unique=False,
    )
    op.create_index(
        "uq_incidents_one_open_per_monitor",
        "incidents",
        ["monitor_id"],
        unique=True,
        postgresql_where=sa.text("status = 'OPEN'"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_incidents_one_open_per_monitor",
        table_name="incidents",
    )
    op.drop_index("idx_incidents_status_opened", table_name="incidents")
    op.drop_index("idx_incidents_monitor_opened", table_name="incidents")
    op.drop_table("incidents")
    op.drop_constraint("check_recovery_threshold", "monitors", type_="check")
    op.drop_constraint("check_failure_threshold", "monitors", type_="check")
    op.drop_column("monitors", "last_evaluated_result_id")
    op.drop_column("monitors", "last_evaluated_checked_at")
    op.drop_column("monitors", "recovery_threshold")
    op.drop_column("monitors", "failure_threshold")
