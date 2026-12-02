from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


ResultStatusClass = Literal["2xx", "3xx", "4xx", "5xx", "network"]


class MonitorResultResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    monitor_id: UUID
    status_code: int | None
    response_time_ms: int
    is_success: bool
    error_message: str | None
    checked_at: datetime


class MonitorResultDetailResponse(MonitorResultResponse):
    monitor_name: str
    monitor_url: str
    error_category: str | None


class MonitorResultListResponse(BaseModel):
    items: list[MonitorResultResponse]
    total: int
    limit: int
    offset: int


class MonitorStatisticsResponse(BaseModel):
    total_checks: int
    successful_checks: int
    failed_checks: int
    success_rate_percentage: float
    average_response_time_ms: float | None
