from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.email import UserEmailPreference
from app.models.user import User
from app.schemas.notification import NotificationEventType


def get_or_create_preferences(
    db: Session,
    user_id: UUID,
) -> UserEmailPreference:
    preferences = db.scalar(
        select_preferences_statement(user_id)
    )
    if preferences is not None:
        return preferences

    preferences = UserEmailPreference(
        id=uuid4(),
        user_id=user_id,
        master_enabled=False,
        incident_opened_enabled=False,
        incident_resolved_enabled=False,
    )
    db.add(preferences)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        preferences = db.scalar(select_preferences_statement(user_id))
        if preferences is None:
            raise
    return preferences


def select_preferences_statement(user_id: UUID):
    return select(UserEmailPreference).where(
        UserEmailPreference.user_id == user_id
    )


def update_preferences(
    db: Session,
    user_id: UUID,
    *,
    master_enabled: bool,
    incident_opened_enabled: bool,
    incident_resolved_enabled: bool,
) -> UserEmailPreference:
    preferences = get_or_create_preferences(db, user_id)
    preferences.master_enabled = master_enabled
    preferences.incident_opened_enabled = (
        incident_opened_enabled if master_enabled else False
    )
    preferences.incident_resolved_enabled = (
        incident_resolved_enabled if master_enabled else False
    )
    db.add(preferences)
    db.commit()
    db.refresh(preferences)
    return preferences


def is_email_eligible(
    db: Session,
    user: User,
    event_type: NotificationEventType,
) -> bool:
    if not user.email_verified or not user.email:
        return False

    preferences = db.scalar(select_preferences_statement(user.id))
    if preferences is None or not preferences.master_enabled:
        return False

    if event_type == "INCIDENT_OPENED":
        return bool(preferences.incident_opened_enabled)
    if event_type == "INCIDENT_RESOLVED":
        return bool(preferences.incident_resolved_enabled)
    return False
