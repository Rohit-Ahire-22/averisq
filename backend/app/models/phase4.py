from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Date,
    Index,
    Integer,
    String,
    Text,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class RateLimitCounter(Base):
    __tablename__ = "rate_limit_counters"

    bucket_key: Mapped[str] = mapped_column(String(255), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    count: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        Index("idx_rate_limit_counters_expires_at", "expires_at"),
    )


class DailyMonitorStat(Base):
    __tablename__ = "daily_monitor_stats"

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    monitor_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("monitors.id", ondelete="CASCADE"),
    )
    day: Mapped[date] = mapped_column(Date)
    total_checks: Mapped[int] = mapped_column(Integer)
    successful_checks: Mapped[int] = mapped_column(Integer)
    failed_checks: Mapped[int] = mapped_column(Integer)
    avg_response_time_ms: Mapped[int] = mapped_column(Integer)
    min_response_time_ms: Mapped[int] = mapped_column(Integer)
    max_response_time_ms: Mapped[int] = mapped_column(Integer)
    p95_response_time_ms: Mapped[int] = mapped_column(Integer)
    last_checked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    response_time_samples: Mapped[list[int] | None] = mapped_column(
        JSONB, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )

    __table_args__ = (
        UniqueConstraint(
            "monitor_id", "day", name="uq_daily_monitor_stats_monitor_day"
        ),
        Index("idx_daily_monitor_stats_monitor_day", "monitor_id", "day"),
        Index("idx_daily_monitor_stats_day", "day"),
    )


class RetentionState(Base):
    __tablename__ = "retention_state"

    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    last_completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_cursor_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    cursor_provenance: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("CURRENT_TIMESTAMP")
    )
