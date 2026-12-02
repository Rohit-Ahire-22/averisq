from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


IncidentStatus = Literal["OPEN", "RESOLVED"]


class IncidentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    monitor_id: UUID
    status: IncidentStatus
    opened_at: datetime
    resolved_at: datetime | None
    failure_reason: str | None


class IncidentTimelineEvent(BaseModel):
    kind: str
    source: Literal["persisted", "derived"]
    occurred_at: datetime
    title: str
    description: str | None
    result_id: UUID | None = None
    status_code: int | None = None
    is_success: bool | None = None


class IncidentTimelineResponse(BaseModel):
    incident_id: UUID
    events: list[IncidentTimelineEvent]
    result_count: int
    truncated: bool


class IncidentListResponse(BaseModel):
    items: list[IncidentResponse]
    total: int
    limit: int
    offset: int
