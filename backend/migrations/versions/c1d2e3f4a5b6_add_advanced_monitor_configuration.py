"""add advanced monitor request configuration

Revision ID: c1d2e3f4a5b6
Revises: b9e7a1c4d6f8
Create Date: 2026-11-26 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c1d2e3f4a5b6"
down_revision: Union[str, Sequence[str], None] = "b9e7a1c4d6f8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "monitors",
        sa.Column(
            "method",
            sa.String(length=10),
            server_default=sa.text("'GET'"),
            nullable=False,
        ),
    )
    op.add_column(
        "monitors",
        sa.Column(
            "timeout_seconds",
            sa.Integer(),
            server_default=sa.text("10"),
            nullable=False,
        ),
    )
    op.add_column(
        "monitors",
        sa.Column("expected_status_code", sa.Integer(), nullable=True),
    )
    op.add_column(
        "monitors",
        sa.Column("request_headers_json", sa.Text(), nullable=True),
    )
    op.add_column(
        "monitors",
        sa.Column("request_body", sa.Text(), nullable=True),
    )

    op.create_check_constraint(
        "check_monitor_status",
        "monitors",
        "status IN ('active', 'paused')",
    )
    op.create_check_constraint(
        "check_monitor_method",
        "monitors",
        "method IN ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD')",
    )
    op.create_check_constraint(
        "check_monitor_timeout",
        "monitors",
        "timeout_seconds >= 1 AND timeout_seconds <= 60",
    )
    op.create_check_constraint(
        "check_monitor_expected_status",
        "monitors",
        "expected_status_code IS NULL OR "
        "(expected_status_code >= 100 AND expected_status_code <= 599)",
    )


def downgrade() -> None:
    op.drop_constraint(
        "check_monitor_expected_status",
        "monitors",
        type_="check",
    )
    op.drop_constraint(
        "check_monitor_timeout",
        "monitors",
        type_="check",
    )
    op.drop_constraint(
        "check_monitor_method",
        "monitors",
        type_="check",
    )
    op.drop_constraint(
        "check_monitor_status",
        "monitors",
        type_="check",
    )

    op.drop_column("monitors", "request_body")
    op.drop_column("monitors", "request_headers_json")
    op.drop_column("monitors", "expected_status_code")
    op.drop_column("monitors", "timeout_seconds")
    op.drop_column("monitors", "method")
