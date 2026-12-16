from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import create_access_token
from app.db.database import get_db
from app.schemas.oauth import OAuthAuthorizeResponse, OAuthExchangeRequest, OAuthExchangeResponse
from app.schemas.user import TokenResponse
from app.services.rate_limit import OAUTH_POLICY, enforce_ip_rate_limit
from app.services.oauth import (
    OAUTH_STATE_COOKIE,
    OAuthError,
    complete_oauth_callback,
    consume_exchange_code,
    create_authorization_url,
)

router = APIRouter(prefix="/api/v1/auth/oauth", tags=["OAuth"])


def _frontend_redirect_url(params: dict[str, str]) -> str:
    base = settings.frontend_base_url.rstrip("/")
    return f"{base}/oauth/callback?{urlencode(params)}"


def _error_redirect(provider: str, exc: OAuthError, redirect_to: str | None = None) -> RedirectResponse:
    params = {"provider": provider, "error": exc.code}
    if redirect_to and redirect_to.startswith("/"):
        params["redirect_to"] = redirect_to
    response = RedirectResponse(url=_frontend_redirect_url(params), status_code=302)
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/api/v1/auth/oauth")
    return response


@router.get("/{provider}/authorize", response_model=OAuthAuthorizeResponse)
def oauth_authorize(
    provider: str,
    redirect_to: str | None = None,
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(enforce_ip_rate_limit(OAUTH_POLICY)),
):
    try:
        url, state = create_authorization_url(db, provider=provider, redirect_to=redirect_to)
    except OAuthError as exc:
        from fastapi import HTTPException

        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    response_payload = OAuthAuthorizeResponse(authorization_url=url)
    from fastapi import Response

    response = Response(content=response_payload.model_dump_json(), media_type="application/json")
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        state,
        max_age=settings.oauth_state_ttl_seconds,
        httponly=True,
        secure=settings.oauth_cookie_secure,
        samesite=settings.oauth_cookie_samesite,
        path="/api/v1/auth/oauth",
    )
    return response


def _set_oauth_state_cookie(response: RedirectResponse, state: str) -> RedirectResponse:
    response.set_cookie(
        OAUTH_STATE_COOKIE,
        state,
        max_age=settings.oauth_state_ttl_seconds,
        httponly=True,
        secure=settings.oauth_cookie_secure,
        samesite=settings.oauth_cookie_samesite,
        path="/api/v1/auth/oauth",
    )
    return response


@router.get("/{provider}/start")
def oauth_start(
    provider: str,
    redirect_to: str | None = None,
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(enforce_ip_rate_limit(OAUTH_POLICY)),
):
    try:
        url, state = create_authorization_url(db, provider=provider, redirect_to=redirect_to)
    except OAuthError as exc:
        response = _error_redirect(provider, exc, redirect_to=redirect_to)
        return response

    response = RedirectResponse(url=url, status_code=302)
    response = _set_oauth_state_cookie(response, state)
    return response


@router.get("/{provider}/callback")
async def oauth_callback(
    provider: str,
    request: Request,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(enforce_ip_rate_limit(OAUTH_POLICY)),
):
    cookie_state = request.cookies.get(OAUTH_STATE_COOKIE)
    if error:
        response = RedirectResponse(
            url=_frontend_redirect_url({"provider": provider, "error": "provider_denied"}),
            status_code=302,
        )
        response.delete_cookie(OAUTH_STATE_COOKIE, path="/api/v1/auth/oauth")
        return response

    if not code or not state:
        return _error_redirect(provider, OAuthError("missing_params", "Missing OAuth callback parameters."))

    try:
        exchange_code, redirect_to = await complete_oauth_callback(
            db,
            provider=provider,
            code=code,
            state=state,
            cookie_state=cookie_state,
        )
    except OAuthError as exc:
        return _error_redirect(provider, exc)

    params = {"provider": provider, "code": exchange_code}
    if redirect_to:
        params["redirect_to"] = redirect_to
    response = RedirectResponse(url=_frontend_redirect_url(params), status_code=302)
    response.delete_cookie(OAUTH_STATE_COOKIE, path="/api/v1/auth/oauth")
    return response


@router.post("/exchange", response_model=OAuthExchangeResponse)
def oauth_exchange(
    payload: OAuthExchangeRequest,
    db: Session = Depends(get_db),
    _rate_limit: None = Depends(enforce_ip_rate_limit(OAUTH_POLICY)),
):
    try:
        user = consume_exchange_code(db, code=payload.code)
    except OAuthError as exc:
        from fastapi import HTTPException

        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    token = create_access_token(user.id)
    return TokenResponse(access_token=token)
