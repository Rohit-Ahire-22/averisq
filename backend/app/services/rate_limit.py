from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.database import get_db


logger = logging.getLogger(__name__)


class RateLimitStoreUnavailableError(Exception):
    pass


@dataclass(frozen=True)
class RateLimitPolicy:
    name: str
    limit: int
    window_seconds: int = 60


LOGIN_POLICY = RateLimitPolicy("login", settings.rate_limit_login_per_minute)
REGISTER_POLICY = RateLimitPolicy("register", settings.rate_limit_register_per_minute)
OAUTH_POLICY = RateLimitPolicy("oauth", settings.rate_limit_oauth_per_minute)
AUTHENTICATED_POLICY = RateLimitPolicy(
    "authenticated", settings.rate_limit_authenticated_per_minute
)
ANALYTICS_POLICY = RateLimitPolicy(
    "analytics", settings.rate_limit_analytics_per_minute
)
PUBLIC_STATUS_PAGE_POLICY = RateLimitPolicy(
    "public_status_page", settings.rate_limit_public_status_page_per_minute
)


def _client_ip(request: Request) -> str:
    remote = request.client.host if request.client else "unknown"
    if not settings.trust_proxy_headers:
        return remote

    trusted = settings.comma_list(settings.trusted_proxy_ips)
    if remote not in trusted:
        return remote

    forwarded = request.headers.get("x-forwarded-for")
    if not forwarded:
        return remote

    first = forwarded.split(",", 1)[0].strip()
    return first or remote


def identity_hash(identifier: str) -> str:
    return hashlib.sha256(identifier.encode("utf-8")).hexdigest()


def consume_rate_limit(
    db: Session,
    *,
    bucket_key: str,
    policy: RateLimitPolicy,
) -> None:
    if not settings.rate_limit_enabled:
        return

    now = datetime.now(timezone.utc)
    window_start_ts = int(now.timestamp() // policy.window_seconds) * policy.window_seconds
    window_start = datetime.fromtimestamp(window_start_ts, tz=timezone.utc)
    expires_at = datetime.fromtimestamp(
        window_start_ts + policy.window_seconds, tz=timezone.utc
    )

    try:
        row = db.execute(
            text(
                """
                INSERT INTO rate_limit_counters
                    (bucket_key, window_start, count, expires_at)
                VALUES
                    (:bucket_key, :window_start, 1, :expires_at)
                ON CONFLICT (bucket_key) DO UPDATE
                SET
                    count = CASE
                        WHEN rate_limit_counters.expires_at <= :now THEN 1
                        ELSE rate_limit_counters.count + 1
                    END,
                    window_start = CASE
                        WHEN rate_limit_counters.expires_at <= :now THEN :window_start
                        ELSE rate_limit_counters.window_start
                    END,
                    expires_at = CASE
                        WHEN rate_limit_counters.expires_at <= :now THEN :expires_at
                        ELSE rate_limit_counters.expires_at
                    END
                RETURNING count, expires_at
                """
            ),
            {
                "bucket_key": bucket_key,
                "window_start": window_start,
                "expires_at": expires_at,
                "now": now,
            },
        ).one()
        db.commit()
    except SQLAlchemyError as exc:
        db.rollback()
        logger.exception("Rate limit store unavailable")
        raise RateLimitStoreUnavailableError() from exc

    current_count = int(row.count)
    window_expires_at = row.expires_at
    if window_expires_at.tzinfo is None:
        window_expires_at = window_expires_at.replace(tzinfo=timezone.utc)

    if current_count <= policy.limit:
        return

    retry_after = max(1, int((window_expires_at - now).total_seconds()) + 1)
    raise HTTPException(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        detail=(
            f"Rate limit exceeded for {policy.name}: "
            f"{policy.limit} requests per {policy.window_seconds} seconds."
        ),
        headers={
            "Retry-After": str(retry_after),
            "X-RateLimit-Limit": str(policy.limit),
            "X-RateLimit-Remaining": "0",
            "X-RateLimit-Reset": str(int(window_expires_at.timestamp())),
        },
    )


def enforce_ip_rate_limit(policy: RateLimitPolicy):
    def dependency(request: Request, db: Session = Depends(get_db)) -> None:
        key = f"{policy.name}:ip:{identity_hash(_client_ip(request))}"
        consume_rate_limit(db, bucket_key=key, policy=policy)

    return dependency


def enforce_current_user_rate_limit(policy: RateLimitPolicy):
    from app.api.deps import get_current_user
    from app.models.user import User

    def dependency(
        request: Request,
        db: Session = Depends(get_db),
        current_user: User = Depends(get_current_user),
    ) -> None:
        key = f"{policy.name}:user:{identity_hash(str(current_user.id))}"
        consume_rate_limit(db, bucket_key=key, policy=policy)

    return dependency
