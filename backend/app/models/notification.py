import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Text,
    DateTime,
    Integer,
    ForeignKey,
    CheckConstraint,
    Index,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class NotificationEvent(Base):
    __tablename__ = "notification_events"

    __table_args__ = (
        CheckConstraint(
            "event_type IN ('INCIDENT_OPENED', 'INCIDENT_RESOLVED')",
            name="check_notification_event_type",
        ),
        Index(
            "idx_notification_events_user_created",
            "user_id",
            text("created_at DESC"),
            text("id DESC"),
        ),
        Index("idx_notification_events_user_unread", "user_id", "read_at"),
        Index("idx_notification_events_monitor", "monitor_id"),
        Index("idx_notification_events_incident", "incident_id"),
        Index(
            "uq_notification_events_idempotency",
            "idempotency_key",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_notification_event_user"),
        nullable=False,
    )

    monitor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("monitors.id", ondelete="CASCADE", name="fk_notification_event_monitor"),
        nullable=False,
    )

    incident_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("incidents.id", ondelete="CASCADE", name="fk_notification_event_incident"),
        nullable=False,
    )

    event_type: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
    )

    monitor_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )

    failure_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    idempotency_key: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    failure_threshold: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    recovery_threshold: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )

    consecutive_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
    )


class NotificationDelivery(Base):
    __tablename__ = "notification_deliveries"

    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'PROCESSING', 'DELIVERED', 'FAILED', 'PERMANENT_FAILED', 'SKIPPED')",
            name="check_notification_delivery_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="check_notification_attempt_count",
        ),
        CheckConstraint(
            "max_attempts > 0",
            name="check_notification_max_attempts",
        ),
        Index("idx_notification_deliveries_event", "event_id"),
        Index(
            "idx_notification_deliveries_queue",
            "status",
            "next_retry_at",
        ),
        Index(
            "uq_notification_deliveries_event_provider",
            "event_id",
            "provider",
            unique=True,
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
    )

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey(
            "notification_events.id",
            ondelete="CASCADE",
            name="fk_notification_delivery_event",
        ),
        nullable=False,
    )

    provider: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        server_default=text("'PENDING'"),
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("0"),
    )

    max_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=text("5"),
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )

    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    next_retry_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_error: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    provider_reference: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
    )
