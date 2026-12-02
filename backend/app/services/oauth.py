import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode, urlparse

import httpx
import jwt
from jwt import PyJWKClient
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.oauth import OAuthAccount, OAuthAuthState, OAuthExchangeCode
from app.models.user import User
from app.services.email_preferences import get_or_create_preferences

logger = logging.getLogger(__name__)


class OAuthError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 400):
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(message)


GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = {"https://accounts.google.com", "accounts.google.com"}

GITHUB_AUTH_URL = "https://github.com/login/oauth/authorize"
GITHUB_TOKEN_URL = "https://github.com/login/oauth/access_token"
GITHUB_USER_URL = "https://api.github.com/user"
GITHUB_EMAILS_URL = "https://api.github.com/user/emails"

SUPPORTED_PROVIDERS = {"google", "github"}
OAUTH_STATE_COOKIE = "averisq_oauth_state"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash_code(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def _oauth_conflict_error() -> OAuthError:
    return OAuthError(
        "oauth_conflict",
        "Unable to complete OAuth sign-in. Please try again.",
        409,
    )


def _oauth_unavailable_error() -> OAuthError:
    return OAuthError(
        "oauth_unavailable",
        "OAuth service is temporarily unavailable.",
        503,
    )


def _normalize_email(email: str | None) -> str | None:
    if email is None:

        return None
    normalized = email.strip().lower()
    return normalized or None


def _is_safe_redirect_path(path: str | None) -> str | None:
    if not path:
        return None
    if not path.startswith("/") or path.startswith("//"):
        return None
    parsed = urlparse(path)
    if parsed.scheme or parsed.netloc:
        return None
    return path


def get_provider_config(provider: str) -> dict:
    if provider not in SUPPORTED_PROVIDERS:
        raise OAuthError("unsupported_provider", "Unsupported OAuth provider.", 404)

    if provider == "google":
        client_id = settings.google_client_id
        client_secret = settings.google_client_secret
        redirect_uri = settings.google_redirect_uri
    else:
        client_id = settings.github_client_id
        client_secret = settings.github_client_secret
        redirect_uri = settings.github_redirect_uri

    if not client_id or not client_secret or not redirect_uri:
        raise OAuthError(
            "provider_not_configured",
            f"{provider.title()} OAuth is not configured.",
            503,
        )

    return {
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
    }


def cleanup_expired_oauth(db: Session, now: datetime | None = None) -> None:
    current = now or _utcnow()
    db.query(OAuthAuthState).filter(OAuthAuthState.expires_at < current).delete(
        synchronize_session=False
    )
    db.query(OAuthExchangeCode).filter(OAuthExchangeCode.expires_at < current).delete(
        synchronize_session=False
    )


def create_authorization_url(
    db: Session,
    *,
    provider: str,
    redirect_to: str | None,
    mode: str = "login",
    user_id=None,
) -> tuple[str, str]:
    config = get_provider_config(provider)
    cleanup_expired_oauth(db)
    safe_redirect = _is_safe_redirect_path(redirect_to)
    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32) if provider == "google" else None
    expires_at = _utcnow() + timedelta(seconds=settings.oauth_state_ttl_seconds)

    db.add(
        OAuthAuthState(
            id=__import__("uuid").uuid4(),
            provider=provider,
            state=state,
            nonce=nonce,
            redirect_to=safe_redirect,
            mode=mode,
            user_id=user_id,
            expires_at=expires_at,
        )
    )
    db.commit()

    if provider == "google":
        params = {
            "client_id": config["client_id"],
            "redirect_uri": config["redirect_uri"],
            "response_type": "code",
            "scope": "openid email profile",
            "state": state,
            "nonce": nonce,
            "prompt": "select_account",
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}", state

    params = {
        "client_id": config["client_id"],
        "redirect_uri": config["redirect_uri"],
        "scope": "read:user user:email",
        "state": state,
        "allow_signup": "true",
    }
    return f"{GITHUB_AUTH_URL}?{urlencode(params)}", state


def _get_valid_state(db: Session, *, provider: str, state: str, cookie_state: str | None) -> OAuthAuthState:

    if not state or not cookie_state or state != cookie_state:
        raise OAuthError("invalid_state", "Invalid OAuth state.", 400)

    record = db.scalar(
        select(OAuthAuthState).where(
            OAuthAuthState.provider == provider,
            OAuthAuthState.state == state,
        )
    )
    now = _utcnow()
    if record is None or record.used_at is not None or record.expires_at <= now:
        raise OAuthError("invalid_state", "Invalid or expired OAuth state.", 400)
    return record


def _consume_oauth_state(db: Session, *, state_id, provider: str) -> str | None:
    now = _utcnow()
    statement = (
        update(OAuthAuthState)
        .where(
            OAuthAuthState.id == state_id,
            OAuthAuthState.provider == provider,
            OAuthAuthState.used_at.is_(None),
            OAuthAuthState.expires_at > now,
        )
        .values(used_at=now)
        .returning(OAuthAuthState.redirect_to)
    )
    try:
        record = db.execute(statement).one_or_none()
    except SQLAlchemyError as exc:
        db.rollback()
        raise _oauth_unavailable_error() from exc
    if record is None:
        db.rollback()
        raise OAuthError("invalid_state", "Invalid or expired OAuth state.", 400)
    return record.redirect_to


async def _exchange_google_code(code: str, config: dict) -> dict:

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            GOOGLE_TOKEN_URL,
            data={
                "client_id": config["client_id"],
                "client_secret": config["client_secret"],
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": config["redirect_uri"],
            },
            headers={"Accept": "application/json"},
        )
    if response.status_code >= 400:
        raise OAuthError("provider_token_error", "Google token exchange failed.", 400)
    return response.json()


def _log_google_id_token_failure(category: str, exc: Exception | None = None) -> None:
    extra = {
        "event": "oauth.google.id_token_validation_failed",
        "provider": "google",
        "category": category,
    }
    message = f"Google ID token validation failed category={category}"
    if exc is not None:
        exception_type = type(exc).__name__
        extra["exception_type"] = exception_type
        message = f"{message} exception_type={exception_type}"
    logger.warning(message, extra=extra)


def _classify_google_jwt_exception(exc: Exception) -> str:
    if isinstance(exc, jwt.exceptions.ExpiredSignatureError):
        return "token_expired"
    if isinstance(exc, jwt.exceptions.ImmatureSignatureError):
        return "token_not_yet_valid"
    if isinstance(exc, jwt.exceptions.InvalidAudienceError):
        return "audience_mismatch"
    if isinstance(exc, jwt.exceptions.InvalidIssuerError):
        return "issuer_mismatch"
    if isinstance(exc, jwt.exceptions.InvalidSignatureError):
        return "signature_verification_error"
    if isinstance(exc, (jwt.exceptions.DecodeError, jwt.exceptions.InvalidTokenError)):
        return "invalid_claims"
    if isinstance(exc, (jwt.exceptions.PyJWKClientError, httpx.HTTPError)):
        return "jwks_fetch_error"
    return "unexpected_validation_error"


def _validate_google_id_token(id_token: str, config: dict, nonce: str | None) -> dict:
    try:
        jwk_client = PyJWKClient(GOOGLE_JWKS_URL)
        signing_key = jwk_client.get_signing_key_from_jwt(id_token)
        claims = jwt.decode(
            id_token,
            signing_key.key,
            algorithms=["RS256"],
            audience=config["client_id"],
            issuer=list(GOOGLE_ISSUERS),
            options={
                "require": ["exp", "iat", "iss", "aud", "sub", "email", "email_verified"],
            },
        )
    except Exception as exc:
        category = _classify_google_jwt_exception(exc)
        _log_google_id_token_failure(category, exc)
        raise OAuthError("invalid_id_token", "Invalid Google identity token.", 400) from exc

    if claims.get("iss") not in GOOGLE_ISSUERS:
        _log_google_id_token_failure("issuer_mismatch")
        raise OAuthError("invalid_id_token", "Invalid Google token issuer.", 400)
    if nonce and claims.get("nonce") != nonce:
        _log_google_id_token_failure("nonce_mismatch")
        raise OAuthError("invalid_id_token", "Invalid Google nonce.", 400)
    if not claims.get("email_verified"):
        raise OAuthError("email_not_verified", "Google email is not verified.", 400)
    subject = str(claims.get("sub", "")).strip()
    email = _normalize_email(claims.get("email"))
    if not subject or not email:
        raise OAuthError("invalid_profile", "Google profile is incomplete.", 400)
    return {"provider_subject": subject, "email": email}


async def _exchange_github_code(code: str, config: dict) -> str:
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            GITHUB_TOKEN_URL,
            data={
                "client_id": config["client_id"],
                "client_secret": config["client_secret"],
                "code": code,
                "redirect_uri": config["redirect_uri"],
            },
            headers={"Accept": "application/json"},
        )
    if response.status_code >= 400:
        raise OAuthError("provider_token_error", "GitHub token exchange failed.", 400)
    payload = response.json()
    token = payload.get("access_token")
    if not token:
        raise OAuthError("provider_token_error", "GitHub token exchange failed.", 400)
    return token


async def _fetch_github_identity(access_token: str) -> dict:
    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {access_token}",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        user_resp = await client.get(GITHUB_USER_URL, headers=headers)
        emails_resp = await client.get(GITHUB_EMAILS_URL, headers=headers)
    if user_resp.status_code >= 400 or emails_resp.status_code >= 400:
        raise OAuthError("provider_profile_error", "Failed to fetch GitHub profile.", 400)

    user_data = user_resp.json()
    emails = emails_resp.json() if isinstance(emails_resp.json(), list) else []
    subject = str(user_data.get("id", "")).strip()
    if not subject:
        raise OAuthError("invalid_profile", "GitHub profile is incomplete.", 400)

    verified_email = None
    for entry in emails:
        if entry.get("verified") and entry.get("primary") and entry.get("email"):
            verified_email = _normalize_email(entry.get("email"))
            break
    if not verified_email:
        for entry in emails:
            if entry.get("verified") and entry.get("email"):
                verified_email = _normalize_email(entry.get("email"))
                break
    if not verified_email:
        raise OAuthError("email_not_verified", "A verified GitHub email is required.", 400)

    return {"provider_subject": subject, "email": verified_email}


def _resolve_user_for_identity(
    db: Session, *, provider: str, provider_subject: str, email: str
) -> User:
    account_filter = (
        OAuthAccount.provider == provider,
        OAuthAccount.provider_subject == provider_subject,
    )
    existing_account = db.scalar(select(OAuthAccount).where(*account_filter))
    if existing_account is not None:
        user = db.get(User, existing_account.user_id)
        if user is None:
            raise OAuthError("invalid_account", "OAuth account is invalid.", 400)
        existing_account.provider_email = email
        existing_account.updated_at = _utcnow()
        if not user.email_verified:
            user.email_verified = True
            user.email_verified_at = _utcnow()
        db.add(existing_account)
        return user

    email_owner = db.scalar(select(User).where(User.email == email))
    if email_owner is not None:
        raise OAuthError(
            "account_link_required",
            "An account with this email already exists. Sign in with your password and link the provider from settings.",
            409,
        )

    try:
        user = User(
            id=__import__("uuid").uuid4(),
            email=email,
            password_hash=f"!oauth!{provider}!{secrets.token_hex(16)}",
            email_verified=True,
            email_verified_at=_utcnow(),
        )
        db.add(user)
        db.flush()
        get_or_create_preferences(db, user.id)
        db.add(
            OAuthAccount(
                id=__import__("uuid").uuid4(),
                user_id=user.id,
                provider=provider,
                provider_subject=provider_subject,
                provider_email=email,
            )
        )
        db.flush()
        return user
    except IntegrityError as exc:
        db.rollback()
        raced_account = db.scalar(select(OAuthAccount).where(*account_filter))
        if raced_account is not None:
            user = db.get(User, raced_account.user_id)
            if user is None:
                raise OAuthError("invalid_account", "OAuth account is invalid.", 400) from exc
            return user
        raced_email_owner = db.scalar(select(User).where(User.email == email))
        if raced_email_owner is not None:
            raise OAuthError(
                "account_link_required",
                "An account with this email already exists. Sign in with your password and link the provider from settings.",
                409,
            ) from exc
        raise _oauth_conflict_error() from exc


def _issue_exchange_code(db: Session, *, user_id, provider: str) -> str:

    raw_code = secrets.token_urlsafe(32)
    record = OAuthExchangeCode(
        id=__import__("uuid").uuid4(),
        code_hash=_hash_code(raw_code),
        user_id=user_id,
        provider=provider,
        expires_at=_utcnow() + timedelta(seconds=settings.oauth_state_ttl_seconds),
    )
    db.add(record)
    return raw_code


async def complete_oauth_callback(
    db: Session,
    *,
    provider: str,
    code: str,
    state: str,
    cookie_state: str | None,
) -> tuple[str, str | None]:
    config = get_provider_config(provider)
    cleanup_expired_oauth(db)
    state_record = _get_valid_state(db, provider=provider, state=state, cookie_state=cookie_state)

    if provider == "google":
        token_payload = await _exchange_google_code(code, config)
        id_token = token_payload.get("id_token")
        if not id_token:
            _log_google_id_token_failure("missing_id_token")
            raise OAuthError("invalid_id_token", "Missing Google identity token.", 400)
        identity = _validate_google_id_token(id_token, config, state_record.nonce)
    else:
        access_token = await _exchange_github_code(code, config)
        identity = await _fetch_github_identity(access_token)

    user = _resolve_user_for_identity(
        db,
        provider=provider,
        provider_subject=identity["provider_subject"],
        email=identity["email"],
    )
    exchange_code = _issue_exchange_code(db, user_id=user.id, provider=provider)
    redirect_to = _consume_oauth_state(db, state_id=state_record.id, provider=provider)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _oauth_conflict_error() from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise _oauth_unavailable_error() from exc
    return exchange_code, redirect_to


def consume_exchange_code(db: Session, *, code: str) -> User:
    cleanup_expired_oauth(db)
    now = _utcnow()
    statement = (
        update(OAuthExchangeCode)
        .where(
            OAuthExchangeCode.code_hash == _hash_code(code),
            OAuthExchangeCode.used_at.is_(None),
            OAuthExchangeCode.expires_at > now,
        )
        .values(used_at=now)
        .returning(OAuthExchangeCode.user_id)
    )
    try:
        user_id = db.execute(statement).scalar_one_or_none()
    except SQLAlchemyError as exc:
        db.rollback()
        raise _oauth_unavailable_error() from exc
    if user_id is None:
        db.rollback()
        raise OAuthError("invalid_exchange_code", "Invalid or expired OAuth code.", 400)

    user = db.get(User, user_id)
    if user is None:
        db.rollback()
        raise OAuthError("invalid_account", "OAuth account is invalid.", 400)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _oauth_conflict_error() from exc
    except SQLAlchemyError as exc:
        db.rollback()
        raise _oauth_unavailable_error() from exc
    db.refresh(user)
    return user

