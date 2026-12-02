from uuid import uuid4

from app.core.security import create_access_token
from app.models.user import User


PREFERENCES_URL = "/api/v1/account/email/preferences"
EMAIL_URL = "/api/v1/account/email"


def test_preferences_require_authentication(client):
    response = client.get(PREFERENCES_URL)
    assert response.status_code == 401


def test_preferences_load_and_persist(authenticated_client, db_session):
    response = authenticated_client.get(PREFERENCES_URL)
    assert response.status_code == 200
    assert response.json() == {
        "master_enabled": False,
        "incident_opened_enabled": False,
        "incident_resolved_enabled": False,
    }

    response = authenticated_client.patch(
        PREFERENCES_URL,
        json={
            "master_enabled": True,
            "incident_opened_enabled": True,
            "incident_resolved_enabled": False,
        },
    )
    assert response.status_code == 200
    assert response.json() == {
        "master_enabled": True,
        "incident_opened_enabled": True,
        "incident_resolved_enabled": False,
    }

    response = authenticated_client.get(PREFERENCES_URL)
    assert response.json()["incident_opened_enabled"] is True
    assert response.json()["incident_resolved_enabled"] is False


def test_master_disable_normalizes_child_toggles(authenticated_client):
    authenticated_client.patch(
        PREFERENCES_URL,
        json={
            "master_enabled": True,
            "incident_opened_enabled": True,
            "incident_resolved_enabled": True,
        },
    )
    response = authenticated_client.patch(
        PREFERENCES_URL,
        json={
            "master_enabled": False,
            "incident_opened_enabled": True,
            "incident_resolved_enabled": True,
        },
    )
    assert response.json() == {
        "master_enabled": False,
        "incident_opened_enabled": False,
        "incident_resolved_enabled": False,
    }


def test_email_status_is_owner_scoped(authenticated_client, db_session):
    other = User(
        id=uuid4(),
        email=f"other-{uuid4()}@example.com",
        password_hash="test_hash",
        email_verified=True,
    )
    db_session.add(other)
    db_session.commit()

    response = authenticated_client.get(EMAIL_URL)
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "auth_test@example.com"
    assert body["email_verified"] is False
    assert body["pending_email"] is None

    token = create_access_token(other.id)
    response = authenticated_client.get(
        EMAIL_URL,
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.json()["email"] == other.email


def test_verification_request_and_resend_are_generic_and_owner_scoped(authenticated_client):
    first = authenticated_client.post(f"{EMAIL_URL}/verification/request")
    second = authenticated_client.post(f"{EMAIL_URL}/verification/resend")
    third = authenticated_client.post(f"{EMAIL_URL}/verification/resend")
    for response in (first, second, third):
        assert response.status_code == 202
        assert response.json()["message"].startswith("If the request is valid")


def test_change_email_stays_pending_until_verified(authenticated_client):
    new_email = f"changed-{uuid4()}@example.com"
    response = authenticated_client.post(
        f"{EMAIL_URL}/change",
        json={"new_email": new_email},
    )
    assert response.status_code == 202

    status = authenticated_client.get(EMAIL_URL).json()
    assert status["email"] == "auth_test@example.com"
    assert status["pending_email"] == new_email
    assert status["email_verified"] is False


def test_invalid_verification_token_returns_400(authenticated_client):
    response = authenticated_client.post(
        f"{EMAIL_URL}/verification/confirm",
        json={"token": "invalid-token"},
    )
    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid or expired verification token"
