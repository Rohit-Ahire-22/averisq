from datetime import datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AnalyticsRange(str, Enum):
    DAY = "24h"
    WEEK = "7d"
    MONTH = "30d"


class DashboardKpis(BaseModel):
    total_monitors: int
    enabled_monitors: int
    healthy_monitors: int
    degraded_monitors: int
    unhealthy_monitors: int
    monitors_without_data: int
    paused_monitors: int
    unknown_health_monitors: int
    total_checks: int
    successful_checks: int
    failed_checks: int
    success_rate_percentage: float | None
    failure_rate_percentage: float | None
    uptime_percentage: float | None
    coverage_percentage: float
    average_response_time_ms: float | None
    p50_response_time_ms: float | None
    p95_response_time_ms: float | None
    last_check_at: datetime | None
    insufficient_history: bool


class MonitorHealth(BaseModel):
    monitor_id: UUID
    name: str
    enabled: bool
    health: str
    open_incidents: int
    total_checks: int
    successful_checks: int
    failed_checks: int
    success_rate_percentage: float | None
    uptime_percentage: float | None
    average_response_time_ms: float | None
    p50_response_time_ms: float | None
    p95_response_time_ms: float | None
    last_check_at: datetime | None
    insufficient_history: bool


class AnalyticsBucket(BaseModel):
    bucket_start: datetime
    bucket_end: datetime
    total_checks: int
    successful_checks: int
    failed_checks: int
    success_rate_percentage: float | None
    average_response_time_ms: float | None
    min_response_time_ms: float | None
    max_response_time_ms: float | None
    p95_response_time_ms: float | None
    uptime_percentage: float | None
    insufficient_observations: bool


class DashboardAnalyticsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    range: AnalyticsRange
    range_start: datetime = Field(alias="from")
    range_end: datetime = Field(alias="to")
    bucket_minutes: int
    generated_at: datetime
    definitions: dict[str, str]
    data_complete: bool
    kpis: DashboardKpis
    monitors: list[MonitorHealth]
    series: list[AnalyticsBucket]
    recent_activity: "RecentActivity"


class RecentCheck(BaseModel):
    check_id: UUID
    monitor_id: UUID
    monitor_name: str
    endpoint: str | None
    checked_at: datetime
    response_time_ms: int
    is_success: bool
    status_code: int | None
    error_message: str | None


class RecentChecksResponse(BaseModel):
    generated_at: datetime
    checks: list[RecentCheck]


class ActivityEvent(BaseModel):
    event_id: str
    occurred_at: datetime
    kind: Literal["check", "failure", "recovery", "incident"]
    title: str
    detail: str | None
    status: str | None


class RecentActivity(BaseModel):
    latest_check: ActivityEvent | None
    latest_failure: ActivityEvent | None
    latest_recovery: ActivityEvent | None
    events: list[ActivityEvent]


class MonitorAnalyticsKpis(DashboardKpis):
    latest_response_time_ms: float | None
    last_successful_check_at: datetime | None
    last_failed_check_at: datetime | None
    consecutive_failures: int
    consecutive_successes: int
    recovery_progress_percentage: float | None
    failure_threshold: int
    recovery_threshold: int
    open_incidents: int


class MonitorAnalyticsResponse(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    range: AnalyticsRange
    range_start: datetime = Field(alias="from")
    range_end: datetime = Field(alias="to")
    bucket_minutes: int
    generated_at: datetime
    definitions: dict[str, str]
    data_complete: bool
    monitor: MonitorHealth
    kpis: MonitorAnalyticsKpis
    series: list[AnalyticsBucket]
    recent_checks: list[RecentCheck]
    recent_activity: RecentActivity


class MonitorCheckEvent(BaseModel):
    schema_version: int = 1
    event_id: UUID
    monitor_id: UUID
    monitor_name: str
    checked_at: datetime
    is_success: bool
    status_code: int | None
    response_time_ms: int
    error_message: str | None


class MonitorCheckMessage(BaseModel):
    type: Literal["monitor.check.created"] = "monitor.check.created"
    data: MonitorCheckEvent


DashboardAnalyticsResponse.model_rebuild()
MonitorAnalyticsResponse.model_rebuild()
