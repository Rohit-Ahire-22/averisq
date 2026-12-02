from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, computed_field


NotificationEventType = Literal["INCIDENT_OPENED", "INCIDENT_RESOLVED"]
NotificationDeliveryStatus = Literal[
    "PENDING",
    "PROCESSING",
    "DELIVERED",
    "FAILED",
    "PERMANENT_FAILED",
    "SKIPPED",
]


class NotificationDeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider: str
    status: NotificationDeliveryStatus
    attempt_count: int
    created_at: datetime
    updated_at: datetime
    delivered_at: datetime | None
    next_retry_at: datetime | None
    last_error: str | None
    provider_reference: str | None


class NotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    monitor_id: UUID
    incident_id: UUID
    event_type: NotificationEventType
    created_at: datetime
    monitor_name: str
    failure_reason: str | None
    read_at: datetime | None = None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def is_read(self) -> bool:
        return self.read_at is not None


class NotificationDetailResponse(NotificationResponse):
    deliveries: list[NotificationDeliveryResponse]


class NotificationListResponse(BaseModel):
    items: list[NotificationResponse]
    total: int
    limit: int
    offset: int


class NotificationUnreadCountResponse(BaseModel):
    unread_count: int


class NotificationReadAllResponse(BaseModel):
    updated_count: int


class NotificationCreatedPayload(BaseModel):
    id: UUID
    event_type: NotificationEventType
    incident_id: UUID
    monitor_id: UUID
    created_at: datetime
    monitor_name: str
    failure_reason: str | None = None
    failure_threshold: int | None = None
    consecutive_failures: int | None = None
    recovery_threshold: int | None = None
    consecutive_successes: int | None = None


class NotificationWebSocketMessage(BaseModel):
    type: Literal["notification.created"] = "notification.created"
    notification: NotificationCreatedPayload


class NotificationReadPayload(BaseModel):
    id: UUID
    read_at: datetime
    unread_count: int


class NotificationReadMessage(BaseModel):
    type: Literal["notification.read"] = "notification.read"
    notification: NotificationReadPayload


class NotificationsReadAllMessage(BaseModel):
    type: Literal["notifications.read_all"] = "notifications.read_all"
    notification_ids: list[UUID]
    read_at: datetime
    unread_count: int


class NotificationWebSocketAuthAck(BaseModel):
    type: Literal["auth_ok"] = "auth_ok"
