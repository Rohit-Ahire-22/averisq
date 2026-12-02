from uuid import uuid4

from app.models.user import User
from app.services.email_preferences import (
    get_or_create_preferences,
    is_email_eligible,
    update_preferences,
)


def make_user(db, *, verified=True):
    user = User(
        id=uuid4(),
        email=f"email-prefs-{uuid4()}@example.com",
        password_hash="test_hash",
        email_verified=verified,
    )
    db.add(user)
    db.flush()
    return user


def test_defaults_are_disabled(db_session):
    user = make_user(db_session)
    preferences = get_or_create_preferences(db_session, user.id)
    assert preferences.master_enabled is False
    assert preferences.incident_opened_enabled is False
    assert preferences.incident_resolved_enabled is False
    assert is_email_eligible(db_session, user, "INCIDENT_OPENED") is False
    assert is_email_eligible(db_session, user, "INCIDENT_RESOLVED") is False


def test_master_toggle_disabled_blocks_both_types(db_session):
    user = make_user(db_session)
    update_preferences(
        db_session,
        user.id,
        master_enabled=False,
        incident_opened_enabled=True,
        incident_resolved_enabled=True,
    )
    preferences = get_or_create_preferences(db_session, user.id)
    assert preferences.incident_opened_enabled is False
    assert preferences.incident_resolved_enabled is False
    assert is_email_eligible(db_session, user, "INCIDENT_OPENED") is False
    assert is_email_eligible(db_session, user, "INCIDENT_RESOLVED") is False


def test_opened_only_preference(db_session):
    user = make_user(db_session)
    update_preferences(
        db_session,
        user.id,
        master_enabled=True,
        incident_opened_enabled=True,
        incident_resolved_enabled=False,
    )
    assert is_email_eligible(db_session, user, "INCIDENT_OPENED") is True
    assert is_email_eligible(db_session, user, "INCIDENT_RESOLVED") is False


def test_resolved_only_preference(db_session):
    user = make_user(db_session)
    update_preferences(
        db_session,
        user.id,
        master_enabled=True,
        incident_opened_enabled=False,
        incident_resolved_enabled=True,
    )
    assert is_email_eligible(db_session, user, "INCIDENT_OPENED") is False
    assert is_email_eligible(db_session, user, "INCIDENT_RESOLVED") is True


def test_both_enabled(db_session):
    user = make_user(db_session)
    update_preferences(
        db_session,
        user.id,
        master_enabled=True,
        incident_opened_enabled=True,
        incident_resolved_enabled=True,
    )
    assert is_email_eligible(db_session, user, "INCIDENT_OPENED") is True
    assert is_email_eligible(db_session, user, "INCIDENT_RESOLVED") is True


def test_unverified_recipient_is_never_eligible(db_session):
    user = make_user(db_session, verified=False)
    update_preferences(
        db_session,
        user.id,
        master_enabled=True,
        incident_opened_enabled=True,
        incident_resolved_enabled=True,
    )
    assert is_email_eligible(db_session, user, "INCIDENT_OPENED") is False
    assert is_email_eligible(db_session, user, "INCIDENT_RESOLVED") is False


def test_cross_user_isolation(db_session):
    first = make_user(db_session)
    second = make_user(db_session)
    update_preferences(
        db_session,
        first.id,
        master_enabled=True,
        incident_opened_enabled=True,
        incident_resolved_enabled=False,
    )
    assert is_email_eligible(db_session, first, "INCIDENT_OPENED") is True
    assert is_email_eligible(db_session, second, "INCIDENT_OPENED") is False

    second_preferences = get_or_create_preferences(db_session, second.id)
    assert second_preferences.user_id == second.id
    assert second_preferences.master_enabled is False
