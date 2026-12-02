import json
import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Text,
    Integer,
    DateTime,
    ForeignKey,
    CheckConstraint,
    Index,
    text
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.config import settings
from app.db.base import Base


class Monitor(Base):
    __tablename__ = "monitors"

    __table_args__ = (
        CheckConstraint(
            "interval_seconds >= 10 AND interval_seconds <= 3600",
            name="check_interval"
        ),
        CheckConstraint(
            "failure_threshold >= 1 AND failure_threshold <= 100",
            name="check_failure_threshold"
        ),
        CheckConstraint(
            "recovery_threshold >= 1 AND recovery_threshold <= 100",
            name="check_recovery_threshold"
        ),
        CheckConstraint(
            "status IN ('active', 'paused')",
            name="check_monitor_status"
        ),
        CheckConstraint(
            "method IN ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD')",
            name="check_monitor_method"
        ),
        CheckConstraint(
            "timeout_seconds >= 1 AND timeout_seconds <= 60",
            name="check_monitor_timeout"
        ),
        CheckConstraint(
            "expected_status_code IS NULL OR "
            "(expected_status_code >= 100 AND expected_status_code <= 599)",
            name="check_monitor_expected_status"
        ),
        # Phase 4 limits are added as NOT VALID constraints so existing rows
        # with previously allowed values are preserved untouched. PostgreSQL
        # still enforces them for every new or updated row.
        CheckConstraint(
            f"interval_seconds >= {settings.monitor_min_interval_seconds} "
            f"AND interval_seconds <= {settings.monitor_max_interval_seconds}",
            name="ck_monitors_interval_phase4",
            postgresql_not_valid=True,
        ),
        CheckConstraint(
            f"timeout_seconds <= {settings.monitor_max_timeout_seconds}",
            name="ck_monitors_timeout_phase4",
            postgresql_not_valid=True,
        ),
        CheckConstraint(
            f"char_length(request_body) <= {settings.monitor_max_request_body_bytes}",
            name="ck_monitors_request_body_phase4",
            postgresql_not_valid=True,
        ),
        CheckConstraint(
            "char_length(request_headers_json) <= "
            f"{settings.monitor_max_request_headers * (settings.monitor_header_name_max_length + settings.monitor_header_value_max_length)}",
            name="ck_monitors_request_headers_phase4",
            postgresql_not_valid=True,
        ),
        Index("idx_monitors_user_id", "user_id"),
        Index(
            "idx_monitors_due_schedule",
            "next_check_at",
            "id",
            postgresql_where=text("status = 'active'"),
        ),
        Index(
            "idx_monitors_due_user_schedule",
            "user_id",
            "next_check_at",
            "id",
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_monitor_user"),
        nullable=False
    )

    name: Mapped[str] = mapped_column(
        String(100),
        nullable=False
    )

    url: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    method: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
        default="GET",
        server_default=text("'GET'")
    )

    timeout_seconds: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10,
        server_default=text("10")
    )

    expected_status_code: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True
    )

    request_headers_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    request_body: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    interval: Mapped[int] = mapped_column(
        "interval_seconds",
        Integer,
        nullable=False,
        server_default=text("60")
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        server_default=text("'active'")
    )

    failure_threshold: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=3,
        server_default=text("3")
    )

    recovery_threshold: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=2,
        server_default=text("2")
    )

    last_evaluated_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    last_evaluated_result_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True
    )

    next_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    check_claimed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    claim_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP")
    )

    @property
    def request_headers(self) -> dict[str, str]:
        if not self.request_headers_json:
            return {}

        parsed = json.loads(self.request_headers_json)
        return parsed if isinstance(parsed, dict) else {}

    @property
    def has_request_body(self) -> bool:
        return bool(self.request_body)
