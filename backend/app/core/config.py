from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    database_url: str

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30

    # Tests disable this so creating a TestClient cannot start real checks.
    monitor_scheduler_enabled: bool = True

    monitor_http_timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        allow_inf_nan=False,
        description=(
            "Default timeout for one monitoring HTTP request, in seconds."
        ),
    )
    monitor_http_connect_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        allow_inf_nan=False,
        description="Monitoring HTTP connection timeout, in seconds.",
    )
    monitor_http_read_timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        allow_inf_nan=False,
        description="Monitoring HTTP read timeout, in seconds.",
    )
    monitor_http_write_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        allow_inf_nan=False,
        description="Monitoring HTTP write timeout, in seconds.",
    )
    monitor_http_pool_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        allow_inf_nan=False,
        description="Monitoring HTTP connection-pool timeout, in seconds.",
    )
    monitor_max_response_bytes: int = Field(
        default=64 * 1024,
        gt=0,
        description=(
            "Maximum response-body bytes read from a monitored endpoint."
        ),
    )
    monitor_redirect_policy: Literal["disabled"] = Field(
        default="disabled",
        description=(
            "Redirect policy. Only 'disabled' is supported because every "
            "redirect destination must be SSRF-validated before following."
        ),
    )
    monitor_private_target_policy: Literal["block"] = Field(
        default="block",
        description=(
            "Non-public destination policy. Only 'block' is supported."
        ),
    )

    # Phase 4 resource limits. These bounds are deliberately enforced by the
    # API schemas and services, not only by the frontend.
    max_monitors_per_user: int = Field(default=5, gt=0)
    max_active_monitors_per_user: int = Field(default=2, gt=0)
    monitor_default_interval_seconds: int = Field(default=300, gt=0)
    monitor_min_interval_seconds: int = Field(default=60, gt=0)
    monitor_max_interval_seconds: int = Field(default=3600, gt=0)
    monitor_max_timeout_seconds: int = Field(default=15, gt=0)
    monitor_max_request_headers: int = Field(default=10, gt=0)
    monitor_header_name_max_length: int = Field(default=64, gt=0)
    monitor_header_value_max_length: int = Field(default=512, gt=0)
    monitor_max_request_body_bytes: int = Field(default=4 * 1024, gt=0)
    max_status_pages_per_user: int = Field(default=2, gt=0)
    max_monitors_per_status_page: int = Field(default=5, gt=0)
    history_default_limit: int = Field(default=20, ge=1)
    history_max_limit: int = Field(default=50, ge=1)
    max_request_body_bytes: int = Field(default=16 * 1024, gt=0)

    # Scheduler capacity and end-to-end deadline.
    monitor_scheduler_poll_interval_seconds: float = Field(
        default=5.0, gt=0, allow_inf_nan=False
    )
    monitor_scheduler_max_concurrent_checks: int = Field(default=4, gt=0)
    monitor_scheduler_max_queued_checks: int = Field(default=8, gt=0)
    monitor_scheduler_check_deadline_seconds: float = Field(
        default=30.0, gt=0, allow_inf_nan=False
    )
    monitor_scheduler_claim_lease_seconds: float = Field(
        default=90.0, gt=0, allow_inf_nan=False
    )
    monitor_post_check_worker_enabled: bool = Field(
        default=True,
        description=(
            "Start the durable post-check processing worker. Set to false for "
            "tests or manual processing."
        ),
    )
    monitor_post_check_poll_interval_seconds: float = Field(
        default=5.0, gt=0, allow_inf_nan=False
    )
    monitor_post_check_batch_size: int = Field(default=10, gt=0)
    monitor_post_check_max_attempts: int = Field(default=5, gt=0)
    monitor_post_check_retry_base_seconds: float = Field(
        default=2.0, gt=0, allow_inf_nan=False
    )
    monitor_post_check_retry_max_seconds: float = Field(
        default=300.0, gt=0, allow_inf_nan=False
    )
    monitor_post_check_processing_timeout_seconds: float = Field(
        default=120.0, gt=0, allow_inf_nan=False
    )
    monitor_scheduler_heartbeat_statement_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        allow_inf_nan=False,
        description=(
            "PostgreSQL statement timeout for each scheduler claim renewal, "
            "in seconds."
        ),
    )
    monitor_scheduler_heartbeat_lock_timeout_seconds: float = Field(
        default=1.0,
        gt=0,
        allow_inf_nan=False,
        description=(
            "PostgreSQL lock timeout for each scheduler claim renewal, "
            "in seconds."
        ),
    )
    monitor_scheduler_heartbeat_pool_timeout_seconds: float = Field(
        default=2.0,
        gt=0,
        allow_inf_nan=False,
        description=(
            "Connection-pool checkout timeout for each scheduler claim "
            "renewal, in seconds."
        ),
    )
    monitor_dns_timeout_seconds: float = Field(
        default=5.0, gt=0, allow_inf_nan=False
    )
    status_page_cache_ttl_seconds: int = Field(default=15, ge=0)

    # PostgreSQL-backed shared rate limiting.
    rate_limit_enabled: bool = True
    rate_limit_login_per_minute: int = Field(default=5, gt=0)
    rate_limit_register_per_minute: int = Field(default=3, gt=0)
    rate_limit_oauth_per_minute: int = Field(default=10, gt=0)
    rate_limit_authenticated_per_minute: int = Field(default=120, gt=0)
    rate_limit_analytics_per_minute: int = Field(default=20, gt=0)
    rate_limit_public_status_page_per_minute: int = Field(default=30, gt=0)
    rate_limit_store_unavailable_retry_seconds: int = Field(default=5, gt=0)
    trust_proxy_headers: bool = False
    trusted_proxy_ips: str = "127.0.0.1,::1"

    # Application security. Values are comma-separated strings so that a
    # single environment variable is enough to configure each list.
    allowed_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    allowed_hosts: str = "localhost,127.0.0.1,testserver"
    security_headers_enabled: bool = True
    hsts_enabled: bool = False

    # Retention and storage monitoring.
    retention_enabled: bool = True
    retention_raw_results_days: int = Field(default=7, gt=0)
    retention_daily_stats_days: int = Field(default=30, gt=0)
    retention_resolved_incidents_days: int = Field(default=30, gt=0)
    retention_notifications_days: int = Field(default=14, gt=0)
    retention_batch_size: int = Field(default=1000, gt=0)
    retention_poll_interval_seconds: float = Field(
        default=3600.0, gt=0, allow_inf_nan=False
    )
    retention_storage_warning_percent: float = Field(default=60.0, gt=0, le=100)
    retention_storage_high_percent: float = Field(default=70.0, gt=0, le=100)
    retention_storage_critical_percent: float = Field(default=85.0, gt=0, le=100)

    notification_worker_enabled: bool = Field(
        default=True,
        description=(
            "Start the process-local notification delivery worker. Set to false "
            "for tests or manual delivery processing."
        ),
    )
    notification_provider: Literal["dry-run", "email"] = Field(
        default="dry-run",
        description=(
            "Incident notification pipeline. 'dry-run' is the original "
            "non-network provider; 'email' renders and sends real email through "
            "the configured email provider."
        ),
    )
    notification_poll_interval_seconds: float = Field(
        default=5.0,
        gt=0,
        allow_inf_nan=False,
        description="Delay between notification delivery polling iterations.",
    )
    notification_batch_size: int = Field(
        default=10,
        gt=0,
        description="Maximum deliveries claimed in one polling iteration.",
    )
    notification_max_attempts: int = Field(
        default=5,
        gt=0,
        description="Maximum provider attempts before a delivery is terminal.",
    )
    notification_retry_base_seconds: float = Field(
        default=2.0,
        gt=0,
        allow_inf_nan=False,
        description="Base delay for bounded exponential delivery retries.",
    )
    notification_retry_max_seconds: float = Field(
        default=300.0,
        gt=0,
        allow_inf_nan=False,
        description="Maximum delay between delivery retries.",
    )
    notification_processing_timeout_seconds: float = Field(
        default=120.0,
        gt=0,
        allow_inf_nan=False,
        description=(
            "Age after which a stale PROCESSING delivery is reclaimable."
        ),
    )

    email_provider: Literal["gmail_smtp", "dry-run"] = Field(
        default="gmail_smtp",
        description=(
            "Transactional email transport used by the email notification "
            "pipeline and account email verification."
        ),
    )
    email_enabled: bool = Field(
        default=True,
        description=(
            "Global email gate. When false, email delivery records a "
            "configuration failure instead of simulating delivery."
        ),
    )
    smtp_host: str = Field(default="smtp.gmail.com")
    smtp_port: int = Field(default=587, gt=0, le=65535)
    smtp_username: str | None = Field(default=None)
    smtp_password: SecretStr | None = Field(
        default=None,
        description="Gmail App Password. Never exposed through APIs or logs.",
    )
    smtp_timeout_seconds: float = Field(
        default=10.0,
        gt=0,
        allow_inf_nan=False,
        description="SMTP connection and operation timeout in seconds.",
    )
    email_from_name: str = Field(default="Averisq Alerts")
    email_from_address: str | None = Field(default=None)
    email_verification_ttl_seconds: int = Field(
        default=900,
        gt=0,
        description="Account email verification token lifetime in seconds.",
    )
    email_verification_resend_cooldown_seconds: int = Field(
        default=60,
        gt=0,
        description="Minimum delay between verification email requests per user.",
    )

    notification_ws_auth_timeout_seconds: float = Field(
        default=5.0,
        gt=0,
        le=30.0,
        allow_inf_nan=False,
        description=(
            "Maximum time allowed for the first WebSocket authentication message."
        ),
    )
    notification_ws_max_connections_per_user: int = Field(
        default=10,
        gt=0,
        le=100,
        description="Maximum simultaneous notification WebSockets per user.",
    )
    notification_ws_global_max_connections: int = Field(
        default=200,
        gt=0,
        description="Maximum simultaneous notification WebSockets in one process.",
    )
    notification_ws_queue_size: int = Field(
        default=32,
        gt=0,
        le=1000,
        description="Buffered pushes per connection before the connection is closed with 1013.",
    )
    notification_ws_max_message_bytes: int = Field(
        default=4096,
        gt=0,
        description="Maximum accepted size of one inbound WebSocket message.",
    )
    notification_ws_ping_interval_seconds: float = Field(
        default=25.0,
        gt=0,
        allow_inf_nan=False,
        description="Interval for WebSocket heartbeat pings and stale detection.",
    )

    google_client_id: str | None = Field(
        default=None,
        description="Google OAuth/OIDC client ID.",
    )
    google_client_secret: str | None = Field(
        default=None,
        description="Google OAuth/OIDC client secret; never exposed to frontend.",
    )
    google_redirect_uri: str | None = Field(
        default=None,
        description="Google OAuth callback URL registered in Google Cloud Console.",
    )

    github_client_id: str | None = Field(
        default=None,
        description="GitHub OAuth App client ID.",
    )
    github_client_secret: str | None = Field(
        default=None,
        description="GitHub OAuth App client secret; never exposed to frontend.",
    )
    github_redirect_uri: str | None = Field(
        default=None,
        description="GitHub OAuth callback URL registered in GitHub OAuth App.",
    )

    frontend_base_url: str = Field(
        default="http://127.0.0.1:5173",
        description="Approved frontend base URL for post-OAuth redirects.",
    )
    oauth_state_ttl_seconds: int = Field(
        default=600,
        gt=0,
        description="OAuth state/exchange code lifetime in seconds.",
    )
    oauth_cookie_secure: bool = Field(
        default=False,
        description="Set Secure on OAuth state cookies; enable in HTTPS production.",
    )
    oauth_cookie_samesite: Literal["lax", "strict", "none"] = Field(
        default="lax",
        description="SameSite policy for OAuth state cookie.",
    )

    @model_validator(mode="after")
    def validate_phase4_settings(self):
        if self.monitor_min_interval_seconds > self.monitor_default_interval_seconds:
            raise ValueError(
                "MONITOR_MIN_INTERVAL_SECONDS cannot exceed MONITOR_DEFAULT_INTERVAL_SECONDS"
            )
        if self.monitor_default_interval_seconds > self.monitor_max_interval_seconds:
            raise ValueError(
                "MONITOR_DEFAULT_INTERVAL_SECONDS cannot exceed MONITOR_MAX_INTERVAL_SECONDS"
            )
        if self.max_active_monitors_per_user > self.max_monitors_per_user:
            raise ValueError(
                "MAX_ACTIVE_MONITORS_PER_USER cannot exceed MAX_MONITORS_PER_USER"
            )
        if self.max_monitors_per_status_page > self.max_monitors_per_user:
            raise ValueError(
                "MAX_MONITORS_PER_STATUS_PAGE cannot exceed MAX_MONITORS_PER_USER"
            )
        if self.history_default_limit > self.history_max_limit:
            raise ValueError("HISTORY_DEFAULT_LIMIT cannot exceed HISTORY_MAX_LIMIT")
        if (
            self.monitor_scheduler_claim_lease_seconds
            <= self.monitor_scheduler_check_deadline_seconds
        ):
            raise ValueError(
                "MONITOR_SCHEDULER_CLAIM_LEASE_SECONDS must exceed "
                "MONITOR_SCHEDULER_CHECK_DEADLINE_SECONDS"
            )
        if not (
            self.retention_storage_warning_percent
            < self.retention_storage_high_percent
            < self.retention_storage_critical_percent
        ):
            raise ValueError(
                "Storage warning thresholds must be increasing: warning < high < critical"
            )
        return self

    def comma_list(self, value: str) -> tuple[str, ...]:
        return tuple(item.strip() for item in value.split(",") if item.strip())


settings = Settings()
