import re
from datetime import timedelta
from urllib.parse import unquote
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.email import EmailVerificationToken
from app.models.user import User
from app.services.email_providers import EmailDeliveryResult
from app.services.email_verification import (
    VerificationError,
    VerificationRateLimit,
    hash_verification_token,
    request_verification,
    utcnow,
    verify_token,
)


class RecordingEmailProvider:
    identifier = "test-recording"

    def __init__(self, *, accepted=True):
        self.messages = []
        self.accepted = accepted

    def send(self, message):
        self.messages.append(message)
        return EmailDeliveryResult(
            accepted=self.accepted,
            retryable=False,
            provider_reference=f"test:{message.id}",
        )


def make_user(db, *, verified=False):
    user = User(
        id=uuid4(),
        email=f"verify-{uuid4()}@example.com",
        password_hash="test_hash",
        email_verified=verified,
    )
    db.add(user)
    db.flush()
    return user


def token_from_messages(provider):
    html = provider.messages[-1].html_body
    match = re.search(r"verification_token=([^\"&\s]+)", html)
    assert match is not None
    return unquote(match.group(1))


def test_valid_token_verifies_user(db_session):
    user = make_user(db_session)
    provider = RecordingEmailProvider()
    request_verification(db_session, user, email_provider=provider)
    token = token_from_messages(provider)

    verified = verify_token(db_session, token, user_id=user.id)
    assert verified.id == user.id
    assert verified.email_verified is True
    assert verified.email_verified_at is not None


def test_invalid_token_is_rejected(db_session):
    user = make_user(db_session)
    provider = RecordingEmailProvider()
    request_verification(db_session, user, email_provider=provider)

    with pytest.raises(VerificationError):
        verify_token(db_session, "not-a-real-token", user_id=user.id)


def test_expired_token_is_rejected(db_session):
    user = make_user(db_session)
    provider = RecordingEmailProvider()
    request_verification(db_session, user, email_provider=provider)
    token = token_from_messages(provider)

    record = db_session.scalar(select(EmailVerificationToken))
    record.expires_at = utcnow() - timedelta(seconds=1)
    db_session.commit()

    with pytest.raises(VerificationError):
        verify_token(db_session, token, user_id=user.id)


def test_reused_token_cannot_be_replayed(db_session):
    user = make_user(db_session)
    provider = RecordingEmailProvider()
    request_verification(db_session, user, email_provider=provider)
    token = token_from_messages(provider)

    verify_token(db_session, token, user_id=user.id)
    with pytest.raises(VerificationError):
        verify_token(db_session, token, user_id=user.id)


def test_token_is_hashed_before_persistence(db_session):
    user = make_user(db_session)
    provider = RecordingEmailProvider()
    request_verification(db_session, user, email_provider=provider)
    token = token_from_messages(provider)

    record = db_session.scalar(select(EmailVerificationToken))
    assert record.token_hash == hash_verification_token(token)
    assert token not in record.token_hash
    assert len(record.token_hash) == 64


def test_email_change_keeps_old_email_active_until_verified(db_session):
    user = make_user(db_session, verified=True)
    old_email = user.email
    new_email = f"new-{uuid4()}@example.com"
    provider = RecordingEmailProvider()
    request_verification(
        db_session,
        user,
        new_email=new_email,
        email_provider=provider,
    )

    db_session.refresh(user)
    assert user.email == old_email
    assert user.pending_email == new_email
    assert provider.messages[-1].recipient == new_email

    token = token_from_messages(provider)
    verified = verify_token(db_session, token, user_id=user.id)
    assert verified.email == new_email
    assert verified.pending_email is None


def test_change_to_email_owned_by_another_user_is_silent(db_session):
    user = make_user(db_session)
    other = make_user(db_session)
    provider = RecordingEmailProvider()
    request_verification(
        db_session,
        user,
        new_email=other.email,
        email_provider=provider,
    )
    assert provider.messages == []


def test_rate_limit_prevents_rapid_resend(db_session):
    user = make_user(db_session)
    provider = RecordingEmailProvider()
    request_verification(db_session, user, email_provider=provider)
    with pytest.raises(VerificationRateLimit):
        request_verification(db_session, user, email_provider=provider)
    assert len(provider.messages) == 1


def test_token_cannot_be_used_by_another_user(db_session):
    user = make_user(db_session)
    other = make_user(db_session)
    provider = RecordingEmailProvider()
    request_verification(db_session, user, email_provider=provider)
    token = token_from_messages(provider)

    with pytest.raises(VerificationError):
        verify_token(db_session, token, user_id=other.id)


def test_oauth_verified_email_marks_user_verified(db_session):
    from app.services.oauth import _resolve_user_for_identity

    email = f"oauth-{uuid4()}@example.com"
    user = _resolve_user_for_identity(
        db_session,
        provider="google",
        provider_subject=f"subject-{uuid4()}",
        email=email,
    )
    assert user.email_verified is True
    assert user.email_verified_at is not None
    assert user.email == email
