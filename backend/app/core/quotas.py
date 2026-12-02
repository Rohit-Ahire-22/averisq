from __future__ import annotations

from uuid import UUID

from sqlalchemy import text
from sqlalchemy.orm import Session


class QuotaExceededError(Exception):
    def __init__(
        self,
        *,
        resource: str,
        limit: int,
        used: int,
        message: str,
    ) -> None:
        super().__init__(message)
        self.resource = resource
        self.limit = limit
        self.used = used
        self.message = message

    def as_detail(self) -> dict[str, object]:
        return {
            "code": "quota_exceeded",
            "message": self.message,
            "resource": self.resource,
            "limit": self.limit,
            "used": self.used,
        }


def lock_user_quota(db: Session, user_id: UUID, resource: str) -> None:
    """Serialize quota read/check/write for one user and resource.

    PostgreSQL advisory locks are transaction scoped, so the lock is released
    automatically on commit or rollback. This makes concurrent quota checks
    safe without adding a separate distributed service.
    """
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lock_key)::bigint)"),
        {"lock_key": f"averisq:quota:{resource}:{user_id}"},
    )


def raise_if_over_quota(
    *,
    resource: str,
    used: int,
    limit: int,
    message: str,
) -> None:
    if used >= limit:
        raise QuotaExceededError(
            resource=resource,
            limit=limit,
            used=used,
            message=message,
        )
