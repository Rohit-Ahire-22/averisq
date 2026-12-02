"""add read_at to notification events

Revision ID: e9b1c4d7f2a3
Revises: c8d1e2f3a4b5
Create Date: 2026-11-24 20:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "e9b1c4d7f2a3"
down_revision: Union[str, Sequence[str], None] = "c8d1e2f3a4b5"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "notification_events",
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "idx_notification_events_user_unread",
        "notification_events",
        ["user_id", "read_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "idx_notification_events_user_unread",
        table_name="notification_events",
    )
    op.drop_column("notification_events", "read_at")
