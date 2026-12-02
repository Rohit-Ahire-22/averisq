from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from app.core.config import settings


MonitorMethod = Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"]
MonitorStatus = Literal["active", "paused"]

MAX_REQUEST_HEADERS = settings.monitor_max_request_headers
MAX_HEADER_NAME_LENGTH = settings.monitor_header_name_max_length
MAX_HEADER_VALUE_LENGTH = settings.monitor_header_value_max_length
MAX_REQUEST_BODY_LENGTH = settings.monitor_max_request_body_bytes

FORBIDDEN_HEADER_NAMES = {
    "authorization",
    "connection",
    "content-length",
    "cookie",
    "host",
    "proxy-authorization",
    "set-cookie",
    "transfer-encoding",
}

SENSITIVE_HEADER_MARKERS = (
    "api-key",
    "apikey",
    "authorization",
    "cookie",
    "password",
    "secret",
    "token",
)


def normalize_request_headers(value: object) -> dict[str, str]:
    if value is None:
        return {}

    if not isinstance(value, dict):
        raise ValueError("Request headers must be a JSON object.")

    if len(value) > MAX_REQUEST_HEADERS:
        raise ValueError(
            f"Request headers cannot exceed {MAX_REQUEST_HEADERS} entries."
        )

    normalized: dict[str, str] = {}

    for raw_name, raw_value in value.items():
        name = str(raw_name).strip()
        lowered = name.lower()

        if not name or len(name) > MAX_HEADER_NAME_LENGTH:
            raise ValueError(
                f"Request header names must be 1 to {MAX_HEADER_NAME_LENGTH} characters."
            )

        if lowered in FORBIDDEN_HEADER_NAMES:
            raise ValueError(f"Request header '{name}' is not allowed.")

        if any(marker in lowered for marker in SENSITIVE_HEADER_MARKERS):
            raise ValueError(f"Request header '{name}' cannot contain secrets.")

        text_value = str(raw_value)

        if len(text_value) > MAX_HEADER_VALUE_LENGTH:
            raise ValueError(
                f"Request header '{name}' cannot exceed "
                f"{MAX_HEADER_VALUE_LENGTH} characters."
            )

        if "\r" in text_value or "\n" in text_value:
            raise ValueError(
                f"Request header '{name}' cannot contain line breaks."
            )

        normalized[name] = text_value

    return normalized


def _validate_request_body(value: str | None) -> str | None:
    if value is None:
        return None
    if "\x00" in value:
        raise ValueError("Request body cannot contain null bytes.")
    if len(value.encode("utf-8")) > MAX_REQUEST_BODY_LENGTH:
        raise ValueError(
            f"Request body cannot exceed {MAX_REQUEST_BODY_LENGTH} bytes."
        )
    return value


class MonitorCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: HttpUrl
    interval: int = Field(
        default_factory=lambda: settings.monitor_default_interval_seconds,
        ge=settings.monitor_min_interval_seconds,
        le=settings.monitor_max_interval_seconds,
    )
    failure_threshold: int = Field(default=3, ge=1, le=100)
    recovery_threshold: int = Field(default=2, ge=1, le=100)
    method: MonitorMethod = "GET"
    timeout_seconds: int = Field(
        default=min(10, settings.monitor_max_timeout_seconds),
        ge=1,
        le=settings.monitor_max_timeout_seconds,
    )
    expected_status_code: int | None = Field(default=None, ge=100, le=599)
    request_headers: dict[str, str] = Field(default_factory=dict)
    request_body: str | None = Field(default=None)

    @field_validator("method", mode="before")
    @classmethod
    def uppercase_method(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("request_headers", mode="before")
    @classmethod
    def validate_headers(cls, value: object) -> dict[str, str]:
        return normalize_request_headers(value)

    @field_validator("request_body")
    @classmethod
    def validate_body(cls, value: str | None) -> str | None:
        return _validate_request_body(value)


class MonitorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    url: HttpUrl
    interval: int
    status: str
    failure_threshold: int
    recovery_threshold: int
    method: MonitorMethod
    timeout_seconds: int
    expected_status_code: int | None
    request_headers: dict[str, str]
    has_request_body: bool


class MonitorUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    url: HttpUrl | None = None
    interval: int | None = Field(
        default=None,
        ge=settings.monitor_min_interval_seconds,
        le=settings.monitor_max_interval_seconds,
    )
    failure_threshold: int | None = Field(default=None, ge=1, le=100)
    recovery_threshold: int | None = Field(default=None, ge=1, le=100)
    status: MonitorStatus | None = None
    method: MonitorMethod | None = None
    timeout_seconds: int | None = Field(
        default=None, ge=1, le=settings.monitor_max_timeout_seconds
    )
    expected_status_code: int | None = Field(default=None, ge=100, le=599)
    request_headers: dict[str, str] | None = None
    request_body: str | None = Field(default=None)

    @field_validator("method", mode="before")
    @classmethod
    def uppercase_method(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("request_headers", mode="before")
    @classmethod
    def validate_headers(cls, value: object) -> dict[str, str] | None:
        if value is None:
            return None
        return normalize_request_headers(value)

    @field_validator("request_body")
    @classmethod
    def validate_body(cls, value: str | None) -> str | None:
        return _validate_request_body(value)


class MonitorListResponse(BaseModel):
    items: list[MonitorResponse]
    total: int
    limit: int
    offset: int
