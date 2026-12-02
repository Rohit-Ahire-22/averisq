from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from app.schemas.notification import NotificationEventType


@dataclass(frozen=True)
class NotificationMessage:
    event_id: UUID
    event_type: NotificationEventType
    monitor_id: UUID
    monitor_name: str
    failure_reason: str | None
    user_id: UUID | None = None
    incident_id: UUID | None = None
    recipient_email: str | None = None
    created_at: datetime | None = None
    failure_threshold: int | None = None
    recovery_threshold: int | None = None
    consecutive_count: int | None = None


@dataclass(frozen=True)
class DeliveryResult:
    success: bool
    retryable: bool = False
    provider_reference: str | None = None
    error: str | None = None
    skip: bool = False


class NotificationProvider(Protocol):
    identifier: str

    def deliver(self, message: NotificationMessage) -> DeliveryResult: ...


class DryRunNotificationProvider:
    """Simulated provider. It never sends real notifications or makes requests."""

    identifier = "dry-run"

    def deliver(self, message: NotificationMessage) -> DeliveryResult:
        return DeliveryResult(
            success=True,
            retryable=False,
            provider_reference=f"dry-run:{message.event_id}",
            error=None,
        )
