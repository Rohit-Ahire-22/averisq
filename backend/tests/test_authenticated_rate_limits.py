from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import settings
from app.core.security import create_access_token
from app.main import app
from app.models.phase4 import RateLimitCounter
from app.models.user import User
from app.services import rate_limit as rate_limit_module
from app.services.rate_limit import (
    AUTHENTICATED_POLICY,
    RateLimitPolicy,
    RateLimitStoreUnavailableError,
    consume_rate_limit,
    identity_hash,
)


AUTHENTICATED_PREFIXES = (
    "/api/v1/account",
    "/api/v1/monitors",
    "/api/v1/incidents",
    "/api/v1/notifications",
    "/api/v1/status-pages",
)


def _flatten_routes(routes):
    for route in routes:
        if type(route).__name__ == "_IncludedRouter":
            yield from _flatten_routes(route.original_router.routes)
        else:
            yield route


def _http_routes():
    for route in _flatten_routes(app.routes):
        if getattr(route, "methods", None) and hasattr(route, "dependant"):
            yield route


def _iter_dependencies(dependant):
    for dependency in dependant.dependencies:
        yield dependency.call
        yield from _iter_dependencies(dependency)


def _policy_names(route):
    names = set()
    for call in _iter_dependencies(route.dependant):
        if getattr(call, "__module__", None) != "app.services.rate_limit":
            continue
        for cell in call.__closure__ or ():
            value = cell.cell_contents
            if isinstance(value, RateLimitPolicy):
                names.add(value.name)
    return names


def _window_bounds():
    window_seconds = AUTHENTICATED_POLICY.window_seconds
    now = datetime.now(timezone.utc)
    window_start_ts = int(now.timestamp() // window_seconds) * window_seconds
    return (
        datetime.fromtimestamp(window_start_ts, tz=timezone.utc),
        datetime.fromtimestamp(window_start_ts + window_seconds, tz=timezone.utc),
    )


def _seed_exhausted_user_counter(db_session, user_id):
    window_start, expires_at = _window_bounds()
    db_session.add(
        RateLimitCounter(
            bucket_key=f"authenticated:user:{identity_hash(str(user_id))}",
            window_start=window_start,
            count=AUTHENTICATED_POLICY.limit,
            expires_at=expires_at,
        )
    )
    db_session.flush()


def test_authenticated_http_routes_use_authenticated_policy():
    covered_paths = []

    for route in _http_routes():
        path = route.path
        if path.startswith("/api/v1/status-pages/public/"):
            continue
        if not any(
            path == prefix or path.startswith(f"{prefix}/")
            for prefix in AUTHENTICATED_PREFIXES
        ):
            continue

        names = _policy_names(route)
        assert "authenticated" in names, path
        assert "analytics" not in names, path
        assert "oauth" not in names, path
        assert "login" not in names, path
        assert "register" not in names, path
        covered_paths.append(path)

    for prefix in AUTHENTICATED_PREFIXES:
        assert any(path.startswith(prefix) for path in covered_paths), prefix


def test_specialized_policies_are_not_double_limited():
    for route in _http_routes():
        path = route.path
        names = _policy_names(route)

        if path.startswith("/api/v1/analytics/"):
            assert "analytics" in names, path
            assert "authenticated" not in names, path
        elif path.startswith("/api/v1/auth/oauth/"):
            assert "oauth" in names, path
            assert "authenticated" not in names, path
        elif path.startswith("/api/v1/auth/"):
            assert names & {"login", "register"}, path
            assert "authenticated" not in names, path
        elif path.startswith("/api/v1/status-pages/public/"):
            assert "public_status_page" in names, path
            assert "authenticated" not in names, path


def test_authenticated_rate_limit_returns_429_with_headers(
    authenticated_client,
    db_session,
):
    user = db_session.query(User).filter(User.email == "auth_test@example.com").one()
    _seed_exhausted_user_counter(db_session, user.id)

    response = authenticated_client.get("/api/v1/monitors/")

    assert response.status_code == 429
    assert response.json()["detail"] == (
        f"Rate limit exceeded for authenticated: "
        f"{AUTHENTICATED_POLICY.limit} requests per "
        f"{AUTHENTICATED_POLICY.window_seconds} seconds."
    )
    assert int(response.headers["retry-after"]) >= 1
    assert response.headers["x-ratelimit-limit"] == str(AUTHENTICATED_POLICY.limit)
    assert response.headers["x-ratelimit-remaining"] == "0"
    assert int(response.headers["x-ratelimit-reset"]) > 0


def test_authenticated_rate_limit_is_isolated_per_user(client, db_session):
    first_user = User(
        id=uuid4(),
        email="rate-limit-first@example.com",
        password_hash="test_hash",
    )
    second_user = User(
        id=uuid4(),
        email="rate-limit-second@example.com",
        password_hash="test_hash",
    )
    db_session.add_all([first_user, second_user])
    db_session.flush()
    _seed_exhausted_user_counter(db_session, first_user.id)

    client.headers.update(
        {"Authorization": f"Bearer {create_access_token(first_user.id)}"}
    )
    blocked = client.get("/api/v1/account/email")

    client.headers.update(
        {"Authorization": f"Bearer {create_access_token(second_user.id)}"}
    )
    allowed = client.get("/api/v1/account/email")

    assert blocked.status_code == 429
    assert allowed.status_code == 200


def test_authenticated_rate_limit_runs_after_authentication(client, monkeypatch):
    def unexpected_consume(*args, **kwargs):
        raise AssertionError("Rate limiter ran for an unauthenticated request")

    monkeypatch.setattr(rate_limit_module, "consume_rate_limit", unexpected_consume)

    response = client.get("/api/v1/monitors/")

    assert response.status_code == 401


def test_authenticated_rate_limit_store_failure_returns_503(
    authenticated_client,
    monkeypatch,
):
    def unavailable(*args, **kwargs):
        raise RateLimitStoreUnavailableError()

    monkeypatch.setattr(rate_limit_module, "consume_rate_limit", unavailable)

    response = authenticated_client.get("/api/v1/incidents/")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "Rate limit service unavailable",
        "retry_after": settings.rate_limit_store_unavailable_retry_seconds,
    }
    assert response.headers["retry-after"] == str(
        settings.rate_limit_store_unavailable_retry_seconds
    )


def test_consume_rate_limit_converts_database_errors():
    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise SQLAlchemyError("store unavailable")

        def rollback(self):
            return None

    with pytest.raises(RateLimitStoreUnavailableError):
        consume_rate_limit(
            BrokenSession(),
            bucket_key="authenticated:user:test",
            policy=AUTHENTICATED_POLICY,
        )
