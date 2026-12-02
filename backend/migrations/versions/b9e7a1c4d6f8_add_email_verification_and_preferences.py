"""add email verification, preferences and incident email context

Revision ID: b9e7a1c4d6f8
Revises: e9b1c4d7f2a3
Create Date: 2026-11-25 12:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "b9e7a1c4d6f8"
down_revision: Union[str, Sequence[str], None] = "e9b1c4d7f2a3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "email_verified",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )
    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("pending_email", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "email_verification_requested_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
    )

    op.create_table(
        "user_email_preferences",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column(
            "master_enabled",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column(
            "incident_opened_enabled",
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
        sa.Column(
            "incident_resolved_enabled",
            sa.Boolean(),
            server_default=sa.false(),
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
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_user_email_preference_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", name="uq_user_email_preferences_user"),
    )

    op.execute(
        """
        INSERT INTO user_email_preferences
            (id, user_id, master_enabled, incident_opened_enabled,
             incident_resolved_enabled, created_at, updated_at)
        SELECT gen_random_uuid(), id, false, false, false,
               CURRENT_TIMESTAMP, CURRENT_TIMESTAMP
        FROM users
        """
    )

    op.create_table(
        "email_verification_tokens",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("new_email", sa.String(length=255), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_email_verification_token_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="uq_email_verification_tokens_hash"),
    )
    op.create_index(
        "idx_email_verification_tokens_user",
        "email_verification_tokens",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "idx_email_verification_tokens_expires_at",
        "email_verification_tokens",
        ["expires_at"],
        unique=False,
    )

    op.add_column(
        "notification_events",
        sa.Column("failure_threshold", sa.Integer(), nullable=True),
    )
    op.add_column(
        "notification_events",
        sa.Column("recovery_threshold", sa.Integer(), nullable=True),
    )
    op.add_column(
        "notification_events",
        sa.Column("consecutive_count", sa.Integer(), nullable=True),
    )

    op.drop_constraint(
        "check_notification_delivery_status",
        "notification_deliveries",
        type_="check",
    )
    op.create_check_constraint(
        "check_notification_delivery_status",
        "notification_deliveries",
        "status IN ('PENDING', 'PROCESSING', 'DELIVERED', 'FAILED', "
        "'PERMANENT_FAILED', 'SKIPPED')",
    )


def downgrade() -> None:
    op.drop_constraint(
        "check_notification_delivery_status",
        "notification_deliveries",
        type_="check",
    )
    op.create_check_constraint(
        "check_notification_delivery_status",
        "notification_deliveries",
        "status IN ('PENDING', 'PROCESSING', 'DELIVERED', 'FAILED', "
        "'PERMANENT_FAILED')",
    )

    op.drop_column("notification_events", "consecutive_count")
    op.drop_column("notification_events", "recovery_threshold")
    op.drop_column("notification_events", "failure_threshold")

    op.drop_index(
        "idx_email_verification_tokens_expires_at",
        table_name="email_verification_tokens",
    )
    op.drop_index(
        "idx_email_verification_tokens_user",
        table_name="email_verification_tokens",
    )
    op.drop_table("email_verification_tokens")
    op.drop_table("user_email_preferences")

    op.drop_column("users", "email_verification_requested_at")
    op.drop_column("users", "pending_email")
    op.drop_column("users", "email_verified_at")
    op.drop_column("users", "email_verified")
