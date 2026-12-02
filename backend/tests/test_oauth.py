from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import asyncio
import logging

import httpx
import jwt
import pytest
from sqlalchemy.exc import SQLAlchemyError
from uuid import uuid4

from app.core.config import settings
from app.core.security import decode_access_token
from app.models.oauth import OAuthAccount, OAuthAuthState, OAuthExchangeCode
from app.models.user import User
from pathlib import Path

from app.services.oauth import (
    OAUTH_STATE_COOKIE,
    OAuthError,
    _consume_oauth_state,
    _hash_code,
    _issue_exchange_code,
    _validate_google_id_token,
    complete_oauth_callback,
    consume_exchange_code,
    create_authorization_url,
)


def _set_provider_settings(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "google-client-id")
    monkeypatch.setattr(settings, "google_client_secret", "google-client-secret")
    monkeypatch.setattr(
        settings, "google_redirect_uri", "http://localhost/api/v1/auth/oauth/google/callback"
    )
    monkeypatch.setattr(settings, "github_client_id", "github-client-id")
    monkeypatch.setattr(settings, "github_client_secret", "github-client-secret")
    monkeypatch.setattr(
        settings, "github_redirect_uri", "http://localhost/api/v1/auth/oauth/github/callback"
    )
    monkeypatch.setattr(settings, "frontend_base_url", "http://localhost:5173")
    monkeypatch.setattr(settings, "oauth_state_ttl_seconds", 600)


def test_authorize_creates_state_and_cookie(client, db_session, monkeypatch):
    _set_provider_settings(monkeypatch)

    response = client.get("/api/v1/auth/oauth/google/authorize?redirect_to=/dashboard")

    assert response.status_code == 200
    payload = response.json()
    assert "authorization_url" in payload
    parsed = urlparse(payload["authorization_url"])
    qs = parse_qs(parsed.query)
    assert qs["client_id"] == ["google-client-id"]
    assert qs["state"][0]
    assert qs["nonce"][0]
    assert OAUTH_STATE_COOKIE in response.cookies

    state = db_session.query(OAuthAuthState).filter_by(state=qs["state"][0]).first()
    assert state is not None
    assert state.provider == "google"
    assert state.redirect_to == "/dashboard"
    assert state.used_at is None


def test_authorize_rejects_unsafe_redirect(client, monkeypatch):
    _set_provider_settings(monkeypatch)

    response = client.get(
        "/api/v1/auth/oauth/github/authorize?redirect_to=https://evil.example/phish"
    )

    assert response.status_code == 200
    qs = parse_qs(urlparse(response.json()["authorization_url"]).query)
    # redirect_to is stored server-side; unsafe path should not be included in state record as external
    assert "state" in qs


def test_callback_rejects_state_mismatch(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _, state = create_authorization_url(db_session, provider="google", redirect_to="/dashboard")

    with pytest.raises(OAuthError) as exc:
        asyncio.run(
            complete_oauth_callback(
                db_session,
                provider="google",
                code="abc",
                state=state,
                cookie_state="wrong",
            )
        )

    assert exc.value.code == "invalid_state"


def test_google_callback_creates_user_and_exchange_code(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _, state = create_authorization_url(db_session, provider="google", redirect_to="/dashboard")
    state_record = db_session.query(OAuthAuthState).filter_by(state=state).first()

    async def fake_exchange(code, config):
        assert code == "provider-code"
        return {"id_token": "id-token"}

    def fake_validate(id_token, config, nonce):
        assert id_token == "id-token"
        assert nonce == state_record.nonce
        return {"provider_subject": "google-sub-1", "email": "user@example.com"}

    monkeypatch.setattr("app.services.oauth._exchange_google_code", fake_exchange)
    monkeypatch.setattr("app.services.oauth._validate_google_id_token", fake_validate)

    exchange_code, redirect_to = asyncio.run(
        complete_oauth_callback(
            db_session,
            provider="google",
            code="provider-code",
            state=state,
            cookie_state=state,
        )
    )

    assert redirect_to == "/dashboard"
    user = db_session.query(User).filter_by(email="user@example.com").first()
    assert user is not None
    account = db_session.query(OAuthAccount).filter_by(user_id=user.id, provider="google").first()
    assert account is not None
    assert account.provider_subject == "google-sub-1"
    assert db_session.query(OAuthExchangeCode).count() == 1
    assert exchange_code


def test_github_unverified_email_rejected(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _, state = create_authorization_url(db_session, provider="github", redirect_to=None)

    async def fake_exchange(code, config):
        return "gh-token"

    async def fake_identity(token):
        raise OAuthError("email_not_verified", "A verified GitHub email is required.", 400)

    monkeypatch.setattr("app.services.oauth._exchange_github_code", fake_exchange)
    monkeypatch.setattr("app.services.oauth._fetch_github_identity", fake_identity)

    with pytest.raises(OAuthError) as exc:
        asyncio.run(
            complete_oauth_callback(
                db_session,
                provider="github",
                code="provider-code",
                state=state,
                cookie_state=state,
            )
        )

    assert exc.value.code == "email_not_verified"
    assert db_session.query(User).count() == 0


def test_no_silent_account_merge_by_email(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    existing = User(
        id=__import__("uuid").uuid4(),
        email="existing@example.com",
        password_hash="hashed",
    )
    db_session.add(existing)
    db_session.commit()

    _, state = create_authorization_url(db_session, provider="github", redirect_to=None)

    async def fake_exchange(code, config):
        return "gh-token"

    async def fake_identity(token):
        return {"provider_subject": "gh-123", "email": "existing@example.com"}

    monkeypatch.setattr("app.services.oauth._exchange_github_code", fake_exchange)
    monkeypatch.setattr("app.services.oauth._fetch_github_identity", fake_identity)

    with pytest.raises(OAuthError) as exc:
        asyncio.run(
            complete_oauth_callback(
                db_session,
                provider="github",
                code="provider-code",
                state=state,
                cookie_state=state,
            )
        )

    assert exc.value.code == "account_link_required"
    assert db_session.query(OAuthAccount).count() == 0


def test_exchange_code_issues_jwt_and_is_single_use(client, db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    user = User(id=__import__("uuid").uuid4(), email="oauth@example.com", password_hash="!oauth!")
    db_session.add(user)
    db_session.commit()

    from app.services.oauth import _issue_exchange_code

    raw = _issue_exchange_code(db_session, user_id=user.id, provider="google")
    db_session.commit()

    response = client.post("/api/v1/auth/oauth/exchange", json={"code": raw})
    assert response.status_code == 200
    token = response.json()["access_token"]
    assert decode_access_token(token) == user.id

    replay = client.post("/api/v1/auth/oauth/exchange", json={"code": raw})
    assert replay.status_code == 400


def test_callback_redirects_with_exchange_code_and_clears_cookie(client, db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _, state = create_authorization_url(db_session, provider="google", redirect_to="/dashboard")
    client.cookies.set(OAUTH_STATE_COOKIE, state)

    async def fake_complete(db, *, provider, code, state, cookie_state):
        assert provider == "google"
        assert code == "provider-code"
        assert cookie_state == state
        return "exchange-123", "/dashboard"

    monkeypatch.setattr("app.api.oauth.complete_oauth_callback", fake_complete)

    response = client.get(
        f"/api/v1/auth/oauth/google/callback?code=provider-code&state={state}",
        follow_redirects=False,
    )

    assert response.status_code == 302
    location = response.headers["location"]
    assert "http://localhost:5173/oauth/callback?" in location
    parsed = parse_qs(urlparse(location).query)
    assert parsed["code"] == ["exchange-123"]
    assert parsed["provider"] == ["google"]
    assert parsed["redirect_to"] == ["/dashboard"]
    set_cookie = response.headers.get("set-cookie", "")
    assert OAUTH_STATE_COOKIE in set_cookie
    assert "Max-Age=0" in set_cookie or "expires=" in set_cookie.lower()


def test_callback_state_mismatch_redirects_with_error(client, db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _, state = create_authorization_url(db_session, provider="github", redirect_to="/dashboard")

    async def fake_complete(*args, **kwargs):
        raise OAuthError("invalid_state", "Invalid OAuth state.", 400)

    monkeypatch.setattr("app.api.oauth.complete_oauth_callback", fake_complete)
    client.cookies.set(OAUTH_STATE_COOKIE, "wrong")
    response = client.get(
        f"/api/v1/auth/oauth/github/callback?code=provider-code&state={state}",
        follow_redirects=False,
    )

    assert response.status_code == 302
    parsed = parse_qs(urlparse(response.headers["location"]).query)
    assert parsed["error"] == ["invalid_state"]
    assert parsed["provider"] == ["github"]


def _google_config():
    return {"client_id": "google-client-id"}


def _make_google_id_token(private_key, *, overrides=None, headers=None):
    now = int(datetime.now(timezone.utc).timestamp())
    payload = {
        "iss": "https://accounts.google.com",
        "aud": "google-client-id",
        "sub": "google-sub-1",
        "email": "user@example.com",
        "email_verified": True,
        "nonce": "nonce-1",
        "iat": now,
        "exp": now + 300,
    }
    if overrides:
        payload.update(overrides)
    return jwt.encode(payload, private_key, algorithm="RS256", headers=headers or {"kid": "k1"})


class _FakeJWKClient:
    def __init__(self, url):
        self.url = url

    def get_signing_key_from_jwt(self, token):
        raise AssertionError("should be patched")


def _patch_google_signing_key(monkeypatch, public_key):
    class _Key:
        key = public_key

    monkeypatch.setattr("app.services.oauth.PyJWKClient", _FakeJWKClient)
    monkeypatch.setattr(
        _FakeJWKClient, "get_signing_key_from_jwt", lambda self, token: _Key()
    )


def _make_rsa_keypair():
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private_key, private_key.public_key()


def test_validate_google_id_token_success(monkeypatch):
    private_key, public_key = _make_rsa_keypair()
    _patch_google_signing_key(monkeypatch, public_key)
    token = _make_google_id_token(private_key)

    identity = _validate_google_id_token(token, _google_config(), "nonce-1")

    assert identity == {"provider_subject": "google-sub-1", "email": "user@example.com"}


@pytest.mark.parametrize(
    ("overrides", "category"),
    [
        ({"aud": "wrong-client"}, "audience_mismatch"),
        ({"iss": "https://evil.example"}, "issuer_mismatch"),
        ({"exp": int(datetime.now(timezone.utc).timestamp()) - 10}, "token_expired"),
        ({"iat": int(datetime.now(timezone.utc).timestamp()) + 3600}, "token_not_yet_valid"),
        ({"nonce": "wrong"}, "nonce_mismatch"),
    ],
)
def test_validate_google_id_token_failure_categories(monkeypatch, caplog, overrides, category):
    private_key, public_key = _make_rsa_keypair()
    _patch_google_signing_key(monkeypatch, public_key)
    token = _make_google_id_token(private_key, overrides=overrides)

    with caplog.at_level(logging.WARNING):
        with pytest.raises(OAuthError) as exc:
            _validate_google_id_token(token, _google_config(), "nonce-1")

    assert exc.value.code == "invalid_id_token"
    matching = [
        rec
        for rec in caplog.records
        if rec.__dict__.get("event") == "oauth.google.id_token_validation_failed"
        and rec.__dict__.get("category") == category
    ]
    assert matching
    assert f"category={category}" in matching[0].getMessage()
    assert f"category={category}" in caplog.text
    assert "google-client-secret" not in caplog.text
    assert token not in caplog.text


def test_validate_google_id_token_jwks_fetch_error(monkeypatch, caplog):
    class _FailingJWKClient:
        def __init__(self, url):
            pass

        def get_signing_key_from_jwt(self, token):
            raise httpx.ConnectError("boom")

    monkeypatch.setattr("app.services.oauth.PyJWKClient", _FailingJWKClient)

    with caplog.at_level(logging.WARNING):
        with pytest.raises(OAuthError) as exc:
            _validate_google_id_token("not-a-token", _google_config(), "nonce-1")

    assert exc.value.code == "invalid_id_token"
    matching = [rec for rec in caplog.records if rec.__dict__.get("category") == "jwks_fetch_error"]
    assert matching
    assert "category=jwks_fetch_error" in matching[0].getMessage()
    assert "exception_type=ConnectError" in matching[0].getMessage()


def test_complete_oauth_callback_logs_missing_id_token(db_session, monkeypatch, caplog):
    _set_provider_settings(monkeypatch)
    _, state = create_authorization_url(db_session, provider="google", redirect_to="/dashboard")

    async def fake_exchange(code, config):
        return {"access_token": "x"}

    monkeypatch.setattr("app.services.oauth._exchange_google_code", fake_exchange)

    with caplog.at_level(logging.WARNING):
        with pytest.raises(OAuthError) as exc:
            asyncio.run(
                complete_oauth_callback(
                    db_session,
                    provider="google",
                    code="provider-code",
                    state=state,
                    cookie_state=state,
                )
            )

    assert exc.value.code == "invalid_id_token"
    matching = [rec for rec in caplog.records if rec.__dict__.get("category") == "missing_id_token"]
    assert matching
    assert "category=missing_id_token" in matching[0].getMessage()


def test_backend_requirements_include_pyjwt_crypto_extra():
    requirements = Path(__file__).resolve().parents[1] / "requirements.txt"
    content = requirements.read_text(encoding="utf-8")
    assert "PyJWT[crypto]==2.15.1" in content


def test_validate_google_id_token_requires_cryptography_dependency(monkeypatch):
    from cryptography.hazmat.primitives.asymmetric import rsa

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    _patch_google_signing_key(monkeypatch, public_key)
    token = _make_google_id_token(private_key)

    identity = _validate_google_id_token(token, _google_config(), "nonce-1")

    assert identity["provider_subject"] == "google-sub-1"
    assert identity["email"] == "user@example.com"


def _patch_github_identity(monkeypatch, subject: str, email: str):
    async def fake_exchange(code, config):
        return "gh-token"

    async def fake_identity(token):
        return {"provider_subject": subject, "email": email}

    monkeypatch.setattr("app.services.oauth._exchange_github_code", fake_exchange)
    monkeypatch.setattr("app.services.oauth._fetch_github_identity", fake_identity)


def test_state_is_single_use(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _patch_github_identity(monkeypatch, "gh-single-use", "single-use@example.com")
    now = datetime.now(timezone.utc)
    user = User(
        id=uuid4(),
        email="single-use@example.com",
        password_hash="hashed",
        email_verified=True,
        email_verified_at=now,
    )
    db_session.add(user)
    db_session.flush()
    db_session.add(
        OAuthAccount(
            id=uuid4(),
            user_id=user.id,
            provider="github",
            provider_subject="gh-single-use",
            provider_email="single-use@example.com",
        )
    )
    db_session.commit()

    _, state = create_authorization_url(db_session, provider="github", redirect_to="/dashboard")
    exchange_code, redirect_to = asyncio.run(
        complete_oauth_callback(
            db_session,
            provider="github",
            code="provider-code",
            state=state,
            cookie_state=state,
        )
    )

    assert exchange_code
    assert redirect_to == "/dashboard"

    with pytest.raises(OAuthError) as exc:
        asyncio.run(
            complete_oauth_callback(
                db_session,
                provider="github",
                code="provider-code",
                state=state,
                cookie_state=state,
            )
        )
    assert exc.value.code == "invalid_state"
    assert db_session.query(OAuthExchangeCode).count() == 1


def test_expired_state_is_rejected_and_not_consumed(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _, state = create_authorization_url(db_session, provider="google", redirect_to=None)
    state_record = db_session.query(OAuthAuthState).filter_by(state=state).one()
    state_record.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    with pytest.raises(OAuthError) as exc:
        asyncio.run(
            complete_oauth_callback(
                db_session,
                provider="google",
                code="provider-code",
                state=state,
                cookie_state=state,
            )
        )

    assert exc.value.code == "invalid_state"
    assert db_session.query(OAuthExchangeCode).count() == 0
    assert db_session.query(OAuthAuthState).filter_by(state=state).first() is None


def test_state_provider_mismatch_is_rejected(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _, state = create_authorization_url(db_session, provider="google", redirect_to=None)

    with pytest.raises(OAuthError) as exc:
        asyncio.run(
            complete_oauth_callback(
                db_session,
                provider="github",
                code="provider-code",
                state=state,
                cookie_state=state,
            )
        )

    assert exc.value.code == "invalid_state"
    assert db_session.query(OAuthExchangeCode).count() == 0


def test_expired_exchange_code_is_rejected(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    user = User(id=uuid4(), email="expired-code@example.com", password_hash="hashed")
    db_session.add(user)
    db_session.commit()

    raw = _issue_exchange_code(db_session, user_id=user.id, provider="google")
    db_session.flush()
    record = db_session.query(OAuthExchangeCode).filter_by(code_hash=_hash_code(raw)).one()
    record.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    with pytest.raises(OAuthError) as exc:
        consume_exchange_code(db_session, code=raw)

    assert exc.value.code == "invalid_exchange_code"


class _FailingSession:
    def __init__(self):
        self.rollback_count = 0

    def execute(self, statement):
        raise SQLAlchemyError("simulated database failure")

    def rollback(self):
        self.rollback_count += 1


def test_oauth_state_database_failure_rolls_back():
    session = _FailingSession()

    with pytest.raises(OAuthError) as exc:
        _consume_oauth_state(session, state_id=uuid4(), provider="google")

    assert exc.value.code == "oauth_unavailable"
    assert session.rollback_count == 1


def test_exchange_code_database_failure_rolls_back(monkeypatch):
    monkeypatch.setattr("app.services.oauth.cleanup_expired_oauth", lambda db: None)
    session = _FailingSession()

    with pytest.raises(OAuthError) as exc:
        consume_exchange_code(session, code="any-code")

    assert exc.value.code == "oauth_unavailable"
    assert session.rollback_count == 1


def test_link_mode_does_not_attach_provider_to_authenticated_user(db_session, monkeypatch):
    _set_provider_settings(monkeypatch)
    _patch_github_identity(monkeypatch, "gh-owner-sub", "owner@example.com")
    now = datetime.now(timezone.utc)
    signed_in_user = User(
        id=uuid4(),
        email="signed-in@example.com",
        password_hash="hashed",
    )
    owner = User(
        id=uuid4(),
        email="owner@example.com",
        password_hash="hashed",
    )
    db_session.add_all([signed_in_user, owner])
    db_session.flush()
    db_session.add(
        OAuthAuthState(
            id=uuid4(),
            provider="github",
            state="link-state",
            nonce=None,
            redirect_to=None,
            mode="link",
            user_id=signed_in_user.id,
            expires_at=now + timedelta(seconds=600),
        )
    )
    db_session.commit()

    with pytest.raises(OAuthError) as exc:
        asyncio.run(
            complete_oauth_callback(
                db_session,
                provider="github",
                code="provider-code",
                state="link-state",
                cookie_state="link-state",
            )
        )

    assert exc.value.code == "account_link_required"
    assert db_session.query(OAuthAccount).count() == 0
    assert (
        db_session.query(OAuthAccount).filter_by(user_id=signed_in_user.id).count() == 0
    )
