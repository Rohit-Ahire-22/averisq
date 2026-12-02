import re
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings


SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*[a-z0-9]$")
MAX_MONITOR_IDS = settings.max_monitors_per_status_page

PublicOverallStatus = Literal[
    "operational",
    "degraded",
    "outage",
    "paused",
    "no_data",
    "no_monitors",
]
PublicIncidentStatus = Literal["OPEN", "RESOLVED"]
PublicIncidentEventKind = Literal["opened", "resolved"]


def normalize_slug(value: str) -> str:
    return value.strip().lower()


def _validate_slug(value: str) -> str:
    if len(value) < 3 or len(value) > 63 or not SLUG_PATTERN.fullmatch(value):
        raise ValueError(
            "Slug must be 3 to 63 lowercase alphanumeric characters or hyphens, "
            "and must start and end with an alphanumeric character."
        )
    return value


def _dedupe_monitor_ids(value: object) -> object:
    if value is None or not isinstance(value, list):
        return value

    deduped: list[object] = []
    for item in value:
        if item in deduped:
            continue
        deduped.append(item)

    if len(deduped) > MAX_MONITOR_IDS:
        raise ValueError(f"At most {MAX_MONITOR_IDS} monitors can be selected.")
    return deduped


class StatusPageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=3, max_length=120)
    description: str = Field(default="", max_length=500)
    slug: str = Field(min_length=3, max_length=63)
    monitor_ids: list[UUID] = Field(default_factory=list)
    is_published: bool = False

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("description", mode="before")
    @classmethod
    def strip_description(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("slug", mode="before")
    @classmethod
    def validate_slug(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        return _validate_slug(normalize_slug(value))

    @field_validator("monitor_ids", mode="before")
    @classmethod
    def dedupe_monitor_ids(cls, value: object) -> object:
        return _dedupe_monitor_ids(value)


class StatusPageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=3, max_length=120)
    description: str | None = Field(default=None, max_length=500)
    slug: str | None = Field(default=None, min_length=3, max_length=63)
    monitor_ids: list[UUID] | None = None
    is_published: bool | None = None

    @field_validator("name", mode="before")
    @classmethod
    def strip_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("description", mode="before")
    @classmethod
    def strip_description(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    @field_validator("slug", mode="before")
    @classmethod
    def validate_slug(cls, value: object) -> object:
        if value is None or not isinstance(value, str):
            return value
        return _validate_slug(normalize_slug(value))

    @field_validator("monitor_ids", mode="before")
    @classmethod
    def dedupe_monitor_ids(cls, value: object) -> object:
        return _dedupe_monitor_ids(value)


class StatusPageMonitorSummary(BaseModel):
    monitor_id: UUID
    name: str
    health: str
    last_check_at: datetime | None
    uptime_percentage: float | None


class StatusPageResponse(BaseModel):
    id: UUID
    name: str
    description: str
    slug: str
    is_published: bool
    public_path: str
    selected_monitors: list[StatusPageMonitorSummary]
    created_at: datetime
    updated_at: datetime


class StatusPageListResponse(BaseModel):
    items: list[StatusPageResponse]
    total: int
    limit: int
    offset: int


class PublicStatusMonitor(BaseModel):
    name: str
    health: str
    last_check_at: datetime | None
    last_successful_check_at: datetime | None
    uptime_percentage: float | None
    insufficient_history: bool


class PublicIncidentTimelineEvent(BaseModel):
    kind: PublicIncidentEventKind
    occurred_at: datetime
    title: str


class PublicStatusIncident(BaseModel):
    monitor_name: str
    status: PublicIncidentStatus
    opened_at: datetime
    resolved_at: datetime | None
    timeline: list[PublicIncidentTimelineEvent]


class PublicStatusPageResponse(BaseModel):
    name: str
    description: str
    slug: str
    is_published: bool
    overall_status: PublicOverallStatus
    last_updated_at: datetime
    generated_at: datetime
    last_check_at: datetime | None
    is_stale: bool
    monitors: list[PublicStatusMonitor]
    incidents: list[PublicStatusIncident]
    incident_total: int
    incident_limit: int
    incident_offset: int
