"""add monitors user_id index

Revision ID: d3f8b2a6c914
Revises: b6362a0c6d9f
Create Date: 2026-11-18 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


# revision identifiers, used by Alembic.
revision: str = 'd3f8b2a6c914'
down_revision: Union[str, Sequence[str], None] = 'b6362a0c6d9f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add the ownership lookup index on monitors.user_id."""
    op.create_index(
        "idx_monitors_user_id",
        "monitors",
        ["user_id"],
        unique=False,
    )


def downgrade() -> None:
    """Remove the ownership lookup index on monitors.user_id."""
    op.drop_index(
        "idx_monitors_user_id",
        table_name="monitors",
    )
