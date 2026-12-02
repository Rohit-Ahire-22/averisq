from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class RealtimeEventBase(BaseModel):
    event_id: UUID
    occurred_at: datetime
    schema_version: int = 1


class MonitorConfigEvent(RealtimeEventBase):
    type: Literal["monitor.created", "monitor.updated", "monitor.deleted"]
    monitor_id: UUID
    monitor_name: str
    status: str
    interval: int
    failure_threshold: int
    recovery_threshold: int


class MonitorHealthChangedEvent(RealtimeEventBase):
    type: Literal["monitor.health.changed"] = "monitor.health.changed"
    monitor_id: UUID
    monitor_name: str
    health: Literal["healthy", "degraded", "unhealthy", "no_data", "paused"]
    reason: Literal["check", "incident", "configuration", "deleted"]
    check_id: UUID | None = None
    incident_id: UUID | None = None
    open_incidents: int = 0


class IncidentChangedEvent(RealtimeEventBase):
    type: Literal["incident.opened", "incident.resolved", "incident.updated"]
    incident_id: UUID
    monitor_id: UUID
    monitor_name: str
    status: Literal["OPEN", "RESOLVED"]
    opened_at: datetime
    resolved_at: datetime | None
    failure_reason: str | None = None
    check_id: UUID | None = None


class NotificationUpdatedEvent(RealtimeEventBase):
    type: Literal["notification.updated"] = "notification.updated"
    notification_id: UUID
    delivery_id: UUID
    status: str
    attempt_count: int
    max_attempts: int
    delivered_at: datetime | None = None
    next_retry_at: datetime | None = None


class RealtimeMessage(BaseModel):
    type: str
    data: dict[str, object] = Field(default_factory=dict)
