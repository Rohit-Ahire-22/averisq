import uuid
from datetime import datetime

from sqlalchemy import (
    String,
    Boolean,
    DateTime,
    Column,
    Table,
    ForeignKey,
    CheckConstraint,
    Index,
    UniqueConstraint,
    PrimaryKeyConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class StatusPage(Base):
    __tablename__ = "status_pages"

    __table_args__ = (
        CheckConstraint(
            "length(name) >= 3 AND length(name) <= 120",
            name="check_status_pages_name",
        ),
        CheckConstraint(
            "length(slug) >= 3 AND length(slug) <= 63 "
            "AND slug = lower(slug) "
            "AND slug ~ '^[a-z0-9][a-z0-9-]*[a-z0-9]$'",
            name="check_status_pages_slug",
        ),
        UniqueConstraint("slug", name="uq_status_pages_slug"),
        Index("idx_status_pages_user_id", "user_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE", name="fk_status_page_user"),
        nullable=False,
    )

    name: Mapped[str] = mapped_column(
        String(120),
        nullable=False,
    )

    description: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        default="",
        server_default=text("''"),
    )

    slug: Mapped[str] = mapped_column(
        String(63),
        nullable=False,
    )

    is_published: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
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


status_page_monitors = Table(
    "status_page_monitors",
    Base.metadata,
    Column(
        "status_page_id",
        UUID(as_uuid=True),
        ForeignKey(
            "status_pages.id",
            ondelete="CASCADE",
            name="fk_status_page_monitor_page",
        ),
        nullable=False,
    ),
    Column(
        "monitor_id",
        UUID(as_uuid=True),
        ForeignKey(
            "monitors.id",
            ondelete="CASCADE",
            name="fk_status_page_monitor_monitor",
        ),
        nullable=False,
    ),
    PrimaryKeyConstraint(
        "status_page_id",
        "monitor_id",
        name="pk_status_page_monitors",
    ),
    Index("idx_status_page_monitors_monitor_id", "monitor_id"),
)
