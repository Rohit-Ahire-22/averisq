import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.email import EmailVerificationToken
from app.models.user import User
from app.services.email_providers import EmailMessage, create_email_provider
from app.services.email_templates import render_verification_email
from app.services.notification_delivery import sanitize_error_message

logger = logging.getLogger(__name__)


class VerificationError(ValueError):
    pass


class VerificationRateLimit(VerificationError):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_verification_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def get_email_status(user: User) -> dict:
    return {
        "email": user.email,
        "email_verified": bool(user.email_verified),
        "email_verified_at": user.email_verified_at,
        "pending_email": user.pending_email,
    }


def _verification_url(raw_token: str) -> str:
    base = settings.frontend_base_url.rstrip("/")
    return f"{base}/settings?verification_token={quote(raw_token)}"


def request_verification(
    db: Session,
    user: User,
    *,
    new_email: str | None = None,
    email_provider=None,
) -> None:
    """Issue a single-use verification token and attempt to deliver its link.

    The raw token is only held in memory. Only its SHA-256 digest is persisted.
    Delivery failures never leak to the caller; the user can retry after the
    configured cooldown.
    """
    now = utcnow()

    if user.email_verification_requested_at is not None:
        elapsed = (now - user.email_verification_requested_at).total_seconds()
        if elapsed < settings.email_verification_resend_cooldown_seconds:
            raise VerificationRateLimit("Please wait before requesting another email")

    target = (new_email or user.email).strip().lower()
    is_change = bool(new_email) and target != user.email

    if is_change:
        owner = db.scalar(select(User).where(User.email == target))
        if owner is not None and owner.id != user.id:
            return

    raw_token = secrets.token_urlsafe(32)
    token = EmailVerificationToken(
        id=uuid4(),
        user_id=user.id,
        token_hash=hash_verification_token(raw_token),
        new_email=target if is_change else None,
        expires_at=now + timedelta(seconds=settings.email_verification_ttl_seconds),
        used_at=None,
    )
    user.email_verification_requested_at = now
    if is_change:
        user.pending_email = target

    db.add(token)
    db.commit()

    provider = email_provider or create_email_provider()
    rendered = render_verification_email(
        verification_url=_verification_url(raw_token),
        is_change=is_change,
    )
    try:
        result = provider.send(
            EmailMessage(
                id=uuid4(),
                recipient=target,
                subject=rendered.subject,
                html_body=rendered.html_body,
                text_body=rendered.text_body,
            )
        )
        if not result.accepted:
            logger.warning(
                "Verification email was not accepted by provider %s: %s",
                provider.identifier,
                sanitize_error_message(result.error) or "unknown error",
            )
    except Exception as exc:
        logger.warning(
            "Verification email provider %s failed: %s",
            provider.identifier,
            sanitize_error_message(type(exc).__name__),
        )


def verify_token(db: Session, raw_token: str, *, user_id=None) -> User:
    if not raw_token or len(raw_token) > 512:
        raise VerificationError("Invalid or expired verification token")

    now = utcnow()
    token_hash = hash_verification_token(raw_token)
    token = db.scalar(
        select(EmailVerificationToken)
        .where(
            EmailVerificationToken.token_hash == token_hash,
            EmailVerificationToken.used_at.is_(None),
            EmailVerificationToken.expires_at > now,
            *(
                [EmailVerificationToken.user_id == user_id]
                if user_id is not None
                else []
            ),
        )
        .with_for_update()
    )
    if token is None:
        raise VerificationError("Invalid or expired verification token")

    user = db.get(User, token.user_id)
    if user is None:
        raise VerificationError("Invalid or expired verification token")

    token.used_at = now
    db.add(token)

    if token.new_email:
        owner = db.scalar(
            select(User).where(
                User.email == token.new_email,
                User.id != user.id,
            )
        )
        if owner is not None:
            db.commit()
            raise VerificationError("Invalid or expired verification token")
        user.email = token.new_email
        user.pending_email = None

    user.email_verified = True
    user.email_verified_at = now
    db.commit()
    db.refresh(user)
    return user
