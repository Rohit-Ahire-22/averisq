"""add oauth accounts and transient oauth state

Revision ID: c8d1e2f3a4b5
Revises: f4b7c2e9d5a1
Create Date: 2026-11-24 18:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = 'c8d1e2f3a4b5'
down_revision: Union[str, Sequence[str], None] = 'f4b7c2e9d5a1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "oauth_accounts",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_subject", sa.String(length=255), nullable=False),
        sa.Column("provider_email", sa.String(length=255), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_oauth_account_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "provider",
            "provider_subject",
            name="uq_oauth_accounts_provider_subject",
        ),
        sa.UniqueConstraint(
            "user_id",
            "provider",
            name="uq_oauth_accounts_user_provider",
        ),
    )
    op.create_index(
        "idx_oauth_accounts_user_id",
        "oauth_accounts",
        ["user_id"],
        unique=False,
    )

    op.create_table(
        "oauth_auth_states",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("state", sa.String(length=128), nullable=False),
        sa.Column("nonce", sa.String(length=128), nullable=True),
        sa.Column("code_verifier", sa.String(length=128), nullable=True),
        sa.Column("redirect_to", sa.String(length=512), nullable=True),
        sa.Column(
            "mode",
            sa.String(length=16),
            nullable=False,
            server_default=sa.text("'login'"),
        ),
        sa.Column("user_id", sa.UUID(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_oauth_auth_state_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("state", name="uq_oauth_auth_states_state"),
    )
    op.create_index(
        "idx_oauth_auth_states_state",
        "oauth_auth_states",
        ["state"],
        unique=False,
    )
    op.create_index(
        "idx_oauth_auth_states_expires_at",
        "oauth_auth_states",
        ["expires_at"],
        unique=False,
    )

    op.create_table(
        "oauth_exchange_codes",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("code_hash", sa.String(length=128), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_oauth_exchange_code_user",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code_hash", name="uq_oauth_exchange_codes_code_hash"),
    )
    op.create_index(
        "idx_oauth_exchange_codes_code_hash",
        "oauth_exchange_codes",
        ["code_hash"],
        unique=False,
    )
    op.create_index(
        "idx_oauth_exchange_codes_expires_at",
        "oauth_exchange_codes",
        ["expires_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("idx_oauth_exchange_codes_expires_at", table_name="oauth_exchange_codes")
    op.drop_index("idx_oauth_exchange_codes_code_hash", table_name="oauth_exchange_codes")
    op.drop_table("oauth_exchange_codes")
    op.drop_index("idx_oauth_auth_states_expires_at", table_name="oauth_auth_states")
    op.drop_index("idx_oauth_auth_states_state", table_name="oauth_auth_states")
    op.drop_table("oauth_auth_states")
    op.drop_index("idx_oauth_accounts_user_id", table_name="oauth_accounts")
    op.drop_table("oauth_accounts")
