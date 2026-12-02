"""add public status pages

Revision ID: d4e6f8a9b0c2
Revises: c1d2e3f4a5b6
Create Date: 2026-11-27 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "d4e6f8a9b0c2"
down_revision: Union[str, Sequence[str], None] = "c1d2e3f4a5b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "status_pages",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column(
            "description",
            sa.String(length=500),
            server_default=sa.text("''"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=63), nullable=False),
        sa.Column(
            "is_published",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "length(name) >= 3 AND length(name) <= 120",
            name="check_status_pages_name",
        ),
        sa.CheckConstraint(
            "length(slug) >= 3 AND length(slug) <= 63 "
            "AND slug = lower(slug) "
            "AND slug ~ '^[a-z0-9][a-z0-9-]*[a-z0-9]$'",
            name="check_status_pages_slug",
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_status_page_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("slug", name="uq_status_pages_slug"),
    )
    op.create_index(
        "idx_status_pages_user_id",
        "status_pages",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "status_page_monitors",
        sa.Column("status_page_id", sa.UUID(), nullable=False),
        sa.Column("monitor_id", sa.UUID(), nullable=False),
        sa.ForeignKeyConstraint(
            ["status_page_id"],
            ["status_pages.id"],
            name="fk_status_page_monitor_page",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["monitor_id"],
            ["monitors.id"],
            name="fk_status_page_monitor_monitor",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint(
            "status_page_id",
            "monitor_id",
            name="pk_status_page_monitors",
        ),
    )
    op.create_index(
        "idx_status_page_monitors_monitor_id",
        "status_page_monitors",
        ["monitor_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "idx_status_page_monitors_monitor_id",
        table_name="status_page_monitors",
    )
    op.drop_table("status_page_monitors")
    op.drop_index("idx_status_pages_user_id", table_name="status_pages")
    op.drop_table("status_pages")
