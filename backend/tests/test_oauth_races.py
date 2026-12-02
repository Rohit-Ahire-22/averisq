import asyncio
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

import app.db.database as database_module
from app.core.config import settings
from app.models.oauth import OAuthAccount, OAuthAuthState, OAuthExchangeCode
from app.models.user import User
from app.services.oauth import (
    OAuthError,
    _issue_exchange_code,
    complete_oauth_callback,
    consume_exchange_code,
)
from tests.test_database import TEST_DATABASE_URL


BACKEND_DIR = Path(__file__).resolve().parents[1]
SCRATCH_DATABASE_NAME = "averisq_oauth_scratch_db"


class ScratchUrl:
    def __init__(self, url) -> None:
        self.url = url

    def __repr__(self) -> str:
        return "<redacted scratch database URL>"


def _admin_engine():
    url = make_url(TEST_DATABASE_URL)
    if url.database != "averisq_test_db":
        raise RuntimeError("Refusing to use a scratch database from an unsafe test URL")
    return create_engine(
        url.set(database="postgres"),
        isolation_level="AUTOCOMMIT",
        poolclass=NullPool,
    )


def _drop_scratch_database(engine) -> None:
    with engine.connect() as connection:
        connection.execute(
            text(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = :name AND pid <> pg_backend_pid()"
            ),
            {"name": SCRATCH_DATABASE_NAME},
        )
        connection.execute(text(f'DROP DATABASE IF EXISTS "{SCRATCH_DATABASE_NAME}"'))


@pytest.fixture(scope="module")
def scratch_url():
    admin_engine = _admin_engine()
    _drop_scratch_database(admin_engine)
    with admin_engine.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{SCRATCH_DATABASE_NAME}"'))
    admin_engine.dispose()

    yield ScratchUrl(
        make_url(TEST_DATABASE_URL).set(database=SCRATCH_DATABASE_NAME)
    )

    admin_engine = _admin_engine()
    _drop_scratch_database(admin_engine)
    admin_engine.dispose()


@pytest.fixture(scope="module")
def alembic_config(scratch_url):
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))

    original_database_url = database_module.DATABASE_URL
    database_module.DATABASE_URL = scratch_url.url.render_as_string(
        hide_password=False
    )
    sys.modules.pop("migrations.env", None)

    try:
        command.upgrade(config, "head")
        yield config
    finally:
        database_module.DATABASE_URL = original_database_url
        sys.modules.pop("migrations.env", None)


@pytest.fixture
def scratch_engine(alembic_config, scratch_url):
    engine = create_engine(scratch_url.url, poolclass=NullPool)
    with engine.begin() as connection:
        connection.execute(text("TRUNCATE TABLE users RESTART IDENTITY CASCADE"))
    yield engine
    engine.dispose()


def _set_provider_settings(monkeypatch):
    monkeypatch.setattr(settings, "google_client_id", "google-client-id")
    monkeypatch.setattr(settings, "google_client_secret", "google-client-secret")
    monkeypatch.setattr(
        settings, "google_redirect_uri", "http://localhost/api/v1/auth/oauth/google/callback"
    )
    monkeypatch.setattr(settings, "oauth_state_ttl_seconds", 600)


def _patch_google_identity(monkeypatch, subject: str, email: str, barrier=None):
    async def fake_exchange(code, config):
        if barrier is not None:
            barrier.wait(timeout=5)
        return {"id_token": "id-token"}

    def fake_validate(id_token, config, nonce):
        return {"provider_subject": subject, "email": email}

    monkeypatch.setattr("app.services.oauth._exchange_google_code", fake_exchange)
    monkeypatch.setattr("app.services.oauth._validate_google_id_token", fake_validate)


def _create_user(session, email: str, *, verified: bool = True) -> User:
    now = datetime.now(timezone.utc)
    user = User(
        id=uuid4(),
        email=email,
        password_hash="hashed",
        email_verified=verified,
        email_verified_at=now if verified else None,
    )
    session.add(user)
    session.flush()
    return user


def _create_account(session, user: User, provider: str, subject: str, email: str) -> OAuthAccount:
    account = OAuthAccount(
        id=uuid4(),
        user_id=user.id,
        provider=provider,
        provider_subject=subject,
        provider_email=email,
    )
    session.add(account)
    session.flush()
    return account


def _create_state(
    session,
    provider: str,
    *,
    redirect_to: str | None = None,
    mode: str = "login",
    user_id=None,
) -> str:
    state = uuid4().hex
    session.add(
        OAuthAuthState(
            id=uuid4(),
            provider=provider,
            state=state,
            nonce="nonce" if provider == "google" else None,
            redirect_to=redirect_to,
            mode=mode,
            user_id=user_id,
            expires_at=datetime.now(timezone.utc) + timedelta(seconds=600),
        )
    )
    session.commit()
    return state


def _run_concurrently(engine, work, count: int = 2):
    start_barrier = threading.Barrier(count)

    def runner(index):
        session = Session(engine)
        try:
            start_barrier.wait(timeout=5)
            return "ok", work(session, index)
        except Exception as exc:
            return "error", exc
        finally:
            session.close()

    with ThreadPoolExecutor(max_workers=count) as executor:
        return list(executor.map(runner, range(count)))


def _complete_google(session, state: str):
    return asyncio.run(
        complete_oauth_callback(
            session,
            provider="google",
            code="provider-code",
            state=state,
            cookie_state=state,
        )
    )


def test_concurrent_state_consumption_allows_one_success(scratch_engine, monkeypatch):
    _set_provider_settings(monkeypatch)
    with Session(scratch_engine) as session:
        user = _create_user(session, "race-state@example.com")
        _create_account(session, user, "google", "race-state-sub", "race-state@example.com")
        state = _create_state(session, "google", redirect_to="/dashboard")
    provider_barrier = threading.Barrier(2)
    _patch_google_identity(
        monkeypatch, "race-state-sub", "race-state@example.com", provider_barrier
    )

    results = _run_concurrently(
        scratch_engine, lambda session, _: _complete_google(session, state)
    )
    successes = [result for status, result in results if status == "ok"]
    errors = [result for status, result in results if status == "error"]

    assert len(successes) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], OAuthError)
    assert errors[0].code == "invalid_state"

    with Session(scratch_engine) as verify:
        assert verify.query(OAuthExchangeCode).count() == 1
        assert verify.query(OAuthAuthState).filter_by(state=state).one().used_at is not None


def test_concurrent_exchange_code_consumption_allows_one_success(scratch_engine):
    with Session(scratch_engine) as session:
        user = _create_user(session, "race-code@example.com")
        user_id = user.id
        raw_code = _issue_exchange_code(session, user_id=user_id, provider="google")
        session.commit()

    results = _run_concurrently(
        scratch_engine,
        lambda session, _: consume_exchange_code(session, code=raw_code).id,
    )
    successes = [result for status, result in results if status == "ok"]
    errors = [result for status, result in results if status == "error"]

    assert len(successes) == 1
    assert successes[0] == user_id
    assert len(errors) == 1
    assert isinstance(errors[0], OAuthError)
    assert errors[0].code == "invalid_exchange_code"

    with Session(scratch_engine) as verify:
        record = verify.query(OAuthExchangeCode).one()
        assert record.used_at is not None


def test_provider_identity_uniqueness_race_creates_single_account(scratch_engine, monkeypatch):
    _set_provider_settings(monkeypatch)
    provider_barrier = threading.Barrier(2)
    _patch_google_identity(
        monkeypatch, "shared-subject", "shared@example.com", provider_barrier
    )
    with Session(scratch_engine) as session:
        first_state = _create_state(session, "google", redirect_to="/one")
        second_state = _create_state(session, "google", redirect_to="/two")
    states = (first_state, second_state)

    results = _run_concurrently(
        scratch_engine,
        lambda worker_session, index: _complete_google(worker_session, states[index]),
    )
    successes = [result for status, result in results if status == "ok"]
    errors = [result for status, result in results if status == "error"]

    assert not errors
    assert len(successes) == 2
    assert len({exchange_code for exchange_code, _ in successes}) == 2

    with Session(scratch_engine) as verify:
        assert verify.query(User).filter_by(email="shared@example.com").count() == 1
        assert (
            verify.query(OAuthAccount)
            .filter_by(provider="google", provider_subject="shared-subject")
            .count()
            == 1
        )
        assert verify.query(OAuthExchangeCode).count() == 2


def test_concurrent_link_mode_states_do_not_attach_provider(scratch_engine, monkeypatch):
    _set_provider_settings(monkeypatch)
    with Session(scratch_engine) as session:
        signed_in_user = _create_user(session, "signed-in-race@example.com", verified=False)
        _create_user(session, "owner-race@example.com")
        first_state = _create_state(
            session, "google", mode="link", user_id=signed_in_user.id
        )
        second_state = _create_state(
            session, "google", mode="link", user_id=signed_in_user.id
        )
    states = (first_state, second_state)
    provider_barrier = threading.Barrier(2)
    _patch_google_identity(
        monkeypatch, "owner-race-sub", "owner-race@example.com", provider_barrier
    )

    results = _run_concurrently(
        scratch_engine,
        lambda session, index: _complete_google(session, states[index]),
    )
    errors = [result for status, result in results if status == "error"]

    assert len(errors) == 2
    assert all(isinstance(error, OAuthError) for error in errors)
    assert all(error.code == "account_link_required" for error in errors)

    with Session(scratch_engine) as verify:
        assert verify.query(OAuthAccount).count() == 0
        assert verify.query(OAuthExchangeCode).count() == 0
