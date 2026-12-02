from __future__ import annotations

import ipaddress

import pytest
from pydantic import ValidationError

from app.core.config import BACKEND_DIR, Settings
from app.core.url_safety import is_public_ip


BASE_SETTINGS = {
    "database_url": "postgresql+psycopg://user:password@localhost/test_db",
    "jwt_secret_key": "test-secret",
}

TIMEOUT_SETTING_NAMES = (
    "MONITOR_HTTP_TIMEOUT_SECONDS",
    "MONITOR_HTTP_CONNECT_TIMEOUT_SECONDS",
    "MONITOR_HTTP_READ_TIMEOUT_SECONDS",
    "MONITOR_HTTP_WRITE_TIMEOUT_SECONDS",
    "MONITOR_HTTP_POOL_TIMEOUT_SECONDS",
    "MONITOR_SCHEDULER_HEARTBEAT_STATEMENT_TIMEOUT_SECONDS",
    "MONITOR_SCHEDULER_HEARTBEAT_LOCK_TIMEOUT_SECONDS",
    "MONITOR_SCHEDULER_HEARTBEAT_POOL_TIMEOUT_SECONDS",
)

MONITOR_SETTING_NAMES = (
    *TIMEOUT_SETTING_NAMES,
    "MONITOR_MAX_RESPONSE_BYTES",
    "MONITOR_REDIRECT_POLICY",
    "MONITOR_PRIVATE_TARGET_POLICY",
    "MONITOR_SCHEDULER_ENABLED",
    "MONITOR_POST_CHECK_WORKER_ENABLED",
    "MONITOR_SCHEDULER_CHECK_DEADLINE_SECONDS",
    "MONITOR_SCHEDULER_CLAIM_LEASE_SECONDS",
    "MONITOR_SCHEDULER_HEARTBEAT_STATEMENT_TIMEOUT_SECONDS",
    "MONITOR_SCHEDULER_HEARTBEAT_LOCK_TIMEOUT_SECONDS",
    "MONITOR_SCHEDULER_HEARTBEAT_POOL_TIMEOUT_SECONDS",
)


@pytest.fixture
def clean_monitor_env(monkeypatch):
    for name in MONITOR_SETTING_NAMES:
        monkeypatch.delenv(name, raising=False)

    return monkeypatch


def make_settings(**overrides) -> Settings:
    values = {**BASE_SETTINGS, **overrides}
    return Settings(_env_file=None, **values)


def test_monitoring_settings_defaults(clean_monitor_env):
    settings = make_settings()

    assert settings.monitor_http_timeout_seconds == 10.0
    assert settings.monitor_http_connect_timeout_seconds == 5.0
    assert settings.monitor_http_read_timeout_seconds == 10.0
    assert settings.monitor_http_write_timeout_seconds == 5.0
    assert settings.monitor_http_pool_timeout_seconds == 5.0
    assert settings.monitor_max_response_bytes == 64 * 1024
    assert settings.monitor_redirect_policy == "disabled"
    assert settings.monitor_private_target_policy == "block"
    assert settings.monitor_scheduler_enabled is True
    assert settings.monitor_post_check_worker_enabled is True
    assert settings.monitor_scheduler_check_deadline_seconds == 30.0
    assert settings.monitor_scheduler_claim_lease_seconds == 90.0
    assert settings.monitor_scheduler_heartbeat_statement_timeout_seconds == 5.0
    assert settings.monitor_scheduler_heartbeat_lock_timeout_seconds == 1.0
    assert settings.monitor_scheduler_heartbeat_pool_timeout_seconds == 2.0


def test_monitoring_settings_read_environment_overrides(clean_monitor_env):
    clean_monitor_env.setenv("MONITOR_HTTP_TIMEOUT_SECONDS", "12.5")
    clean_monitor_env.setenv("MONITOR_HTTP_CONNECT_TIMEOUT_SECONDS", "6.5")
    clean_monitor_env.setenv("MONITOR_HTTP_READ_TIMEOUT_SECONDS", "11.5")
    clean_monitor_env.setenv("MONITOR_HTTP_WRITE_TIMEOUT_SECONDS", "4.5")
    clean_monitor_env.setenv("MONITOR_HTTP_POOL_TIMEOUT_SECONDS", "3.5")
    clean_monitor_env.setenv("MONITOR_MAX_RESPONSE_BYTES", "4096")
    clean_monitor_env.setenv("MONITOR_REDIRECT_POLICY", "disabled")
    clean_monitor_env.setenv("MONITOR_PRIVATE_TARGET_POLICY", "block")
    clean_monitor_env.setenv("MONITOR_SCHEDULER_ENABLED", "false")
    clean_monitor_env.setenv("MONITOR_POST_CHECK_WORKER_ENABLED", "false")
    clean_monitor_env.setenv(
        "MONITOR_SCHEDULER_HEARTBEAT_STATEMENT_TIMEOUT_SECONDS", "6.5"
    )
    clean_monitor_env.setenv(
        "MONITOR_SCHEDULER_HEARTBEAT_LOCK_TIMEOUT_SECONDS", "1.5"
    )
    clean_monitor_env.setenv(
        "MONITOR_SCHEDULER_HEARTBEAT_POOL_TIMEOUT_SECONDS", "3.5"
    )

    settings = make_settings()

    assert settings.monitor_http_timeout_seconds == 12.5
    assert settings.monitor_http_connect_timeout_seconds == 6.5
    assert settings.monitor_http_read_timeout_seconds == 11.5
    assert settings.monitor_http_write_timeout_seconds == 4.5
    assert settings.monitor_http_pool_timeout_seconds == 3.5
    assert settings.monitor_max_response_bytes == 4096
    assert settings.monitor_redirect_policy == "disabled"
    assert settings.monitor_private_target_policy == "block"
    assert settings.monitor_scheduler_enabled is False
    assert settings.monitor_scheduler_heartbeat_statement_timeout_seconds == 6.5
    assert settings.monitor_scheduler_heartbeat_lock_timeout_seconds == 1.5
    assert settings.monitor_scheduler_heartbeat_pool_timeout_seconds == 3.5


@pytest.mark.parametrize("name", TIMEOUT_SETTING_NAMES)
@pytest.mark.parametrize("value", ["0", "-1", "nan", "inf", "not-a-number"])
def test_invalid_timeout_values_fail_validation(
    clean_monitor_env,
    name,
    value,
):
    clean_monitor_env.setenv(name, value)

    with pytest.raises(ValidationError):
        make_settings()


@pytest.mark.parametrize("value", ["0", "-1", "1.5", "not-a-number"])
def test_invalid_response_size_values_fail_validation(
    clean_monitor_env,
    value,
):
    clean_monitor_env.setenv("MONITOR_MAX_RESPONSE_BYTES", value)

    with pytest.raises(ValidationError):
        make_settings()


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("MONITOR_REDIRECT_POLICY", "follow"),
        ("MONITOR_PRIVATE_TARGET_POLICY", "allow"),
    ],
)
def test_unsafe_policy_values_fail_validation(
    clean_monitor_env,
    name,
    value,
):
    clean_monitor_env.setenv(name, value)

    with pytest.raises(ValidationError):
        make_settings()


def test_scheduler_claim_lease_must_exceed_check_deadline(clean_monitor_env):
    with pytest.raises(
        ValidationError,
        match="MONITOR_SCHEDULER_CLAIM_LEASE_SECONDS must exceed",
    ):
        make_settings(
            monitor_scheduler_check_deadline_seconds=30.0,
            monitor_scheduler_claim_lease_seconds=30.0,
        )


def test_env_example_is_readable_by_settings(clean_monitor_env):
    example_path = BACKEND_DIR / ".env.example"

    settings = Settings(_env_file=example_path)

    assert settings.monitor_http_timeout_seconds == 10.0
    assert settings.monitor_max_response_bytes == 64 * 1024
    assert settings.monitor_redirect_policy == "disabled"
    assert settings.monitor_private_target_policy == "block"
    assert settings.monitor_scheduler_enabled is True


@pytest.mark.parametrize(
    "value",
    [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.1.1",
        "0.0.0.0",
        "100.100.100.200",
        "240.0.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:127.0.0.1",
    ],
)
def test_private_target_policy_blocks_non_public_addresses(value):
    assert is_public_ip(ipaddress.ip_address(value)) is False


def test_public_address_remains_allowed():
    assert is_public_ip(ipaddress.ip_address("93.184.216.34")) is True
