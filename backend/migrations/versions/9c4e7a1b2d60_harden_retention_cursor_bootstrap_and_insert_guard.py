"""Harden retention cursor bootstrap and monitor result inserts.

Revision ID: 9c4e7a1b2d60
Revises: 7a9d2c4e6f81
Create Date: 2026-11-29
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "9c4e7a1b2d60"
down_revision: Union[str, Sequence[str], None] = "7a9d2c4e6f81"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


CURSOR_STATE_NAME = "raw_results_rollup"
SAFE_EPOCH_CURSOR = "1970-01-01T00:00:00+00:00"
SAFE_BASELINE_PROVENANCE = "safe_epoch_baseline"
TRIGGER_NAME = "trg_monitor_results_retention_cursor"
FUNCTION_NAME = "reject_monitor_results_before_retention_cursor"


CREATE_GUARD_FUNCTION = f"""
CREATE OR REPLACE FUNCTION public.{FUNCTION_NAME}()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = pg_catalog, public
AS $$
DECLARE
    cursor_ts timestamptz;
BEGIN
    BEGIN
        SELECT retention_state.last_cursor_value::timestamptz
        INTO cursor_ts
        FROM public.retention_state
        WHERE retention_state.name = '{CURSOR_STATE_NAME}'
        FOR SHARE;
    EXCEPTION
        WHEN invalid_datetime_format OR datetime_field_overflow THEN
            RAISE EXCEPTION
                'Retention rollup cursor is invalid; refusing monitor_results insert'
                USING ERRCODE = '23514';
    END;

    IF NOT FOUND THEN
        RAISE EXCEPTION
            'Retention rollup cursor is missing; refusing monitor_results insert'
            USING ERRCODE = '23514';
    END IF;

    IF cursor_ts IS NULL THEN
        RAISE EXCEPTION
            'Retention rollup cursor is null; refusing monitor_results insert'
            USING ERRCODE = '23514';
    END IF;

    IF NEW.checked_at < cursor_ts THEN
        RAISE EXCEPTION
            'MonitorResult checked_at (%) precedes committed retention cursor (%)',
            NEW.checked_at,
            cursor_ts
            USING ERRCODE = '23514';
    END IF;

    RETURN NEW;
END;
$$;
"""


CREATE_GUARD_TRIGGER = f"""
DROP TRIGGER IF EXISTS {TRIGGER_NAME} ON public.monitor_results;
CREATE TRIGGER {TRIGGER_NAME}
BEFORE INSERT ON public.monitor_results
FOR EACH ROW
EXECUTE FUNCTION public.{FUNCTION_NAME}();
"""


DELETE_UNUSED_BASELINE = f"""
DELETE FROM public.retention_state
WHERE name = '{CURSOR_STATE_NAME}'
  AND cursor_provenance = '{SAFE_BASELINE_PROVENANCE}'
  AND last_cursor_value = '{SAFE_EPOCH_CURSOR}'
"""


def upgrade() -> None:
    op.add_column(
        "retention_state",
        sa.Column("cursor_provenance", sa.Text(), nullable=True),
    )
    op.execute(
        f"""
        INSERT INTO public.retention_state (
            name, last_cursor_value, cursor_provenance, updated_at
        )
        VALUES (
            '{CURSOR_STATE_NAME}',
            '{SAFE_EPOCH_CURSOR}',
            '{SAFE_BASELINE_PROVENANCE}',
            CURRENT_TIMESTAMP
        )
        ON CONFLICT (name) DO NOTHING
        """
    )
    op.execute(CREATE_GUARD_FUNCTION)
    op.execute(CREATE_GUARD_TRIGGER)


def downgrade() -> None:
    op.execute(
        f"DROP TRIGGER IF EXISTS {TRIGGER_NAME} ON public.monitor_results"
    )
    op.execute(f"DROP FUNCTION IF EXISTS public.{FUNCTION_NAME}()")
    op.execute(DELETE_UNUSED_BASELINE)
    op.drop_column("retention_state", "cursor_provenance")
