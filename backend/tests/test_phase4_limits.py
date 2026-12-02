from starlette.requests import Request

from app.core.config import settings
from app.services.rate_limit import _client_ip


def _create_monitor(client, name: str):
    return client.post(
        "/api/v1/monitors/",
        json={
            "name": name,
            "url": "https://example.com",
            "interval": 60,
        },
    )


def _create_status_page(client, slug: str):
    return client.post(
        "/api/v1/status-pages/",
        json={
            "name": f"Status {slug}",
            "slug": slug,
        },
    )


def test_monitor_total_quota_returns_structured_409(
    authenticated_client,
    monkeypatch,
):
    monkeypatch.setattr(settings, "max_active_monitors_per_user", 10)

    for index in range(settings.max_monitors_per_user):
        response = _create_monitor(authenticated_client, f"Monitor {index}")
        assert response.status_code == 201

    response = _create_monitor(authenticated_client, "One too many")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "quota_exceeded"
    assert detail["resource"] == "monitors"
    assert detail["used"] == settings.max_monitors_per_user
    assert detail["limit"] == settings.max_monitors_per_user


def test_active_monitor_quota_returns_structured_409(authenticated_client):
    for index in range(settings.max_active_monitors_per_user):
        response = _create_monitor(authenticated_client, f"Active {index}")
        assert response.status_code == 201

    response = _create_monitor(authenticated_client, "Active overflow")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "quota_exceeded"
    assert detail["resource"] == "active_monitors"
    assert detail["used"] == settings.max_active_monitors_per_user


def test_status_page_quota_returns_structured_409(authenticated_client):
    for index in range(settings.max_status_pages_per_user):
        response = _create_status_page(authenticated_client, f"status-{index}")
        assert response.status_code == 201

    response = _create_status_page(authenticated_client, "status-overflow")

    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "quota_exceeded"
    assert detail["resource"] == "status_pages"
    assert detail["used"] == settings.max_status_pages_per_user


def test_login_rate_limit_returns_429_with_retry_after(client):
    payload = {
        "email": "nobody@example.com",
        "password": "not-the-password",
    }

    for _ in range(settings.rate_limit_login_per_minute):
        response = client.post("/api/v1/auth/login", json=payload)
        assert response.status_code == 401

    response = client.post("/api/v1/auth/login", json=payload)

    assert response.status_code == 429
    assert int(response.headers["retry-after"]) >= 1
    assert response.headers["x-ratelimit-remaining"] == "0"


def test_trusted_proxy_list_uses_comma_separated_ips(monkeypatch):
    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    monkeypatch.setattr(settings, "trusted_proxy_ips", "127.0.0.1,::1")
    request = Request(
        {
            "type": "http",
            "client": ("127.0.0.1", 1234),
            "headers": [
                (b"x-forwarded-for", b"203.0.113.7, 10.0.0.1"),
            ],
        }
    )

    assert _client_ip(request) == "203.0.113.7"


def test_oversized_request_body_is_rejected(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/monitors/",
        content="x" * (settings.max_request_body_bytes + 1),
        headers={"Content-Type": "application/json"},
    )

    assert response.status_code == 413


def test_security_headers_are_applied(client):
    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "content-security-policy" in response.headers
