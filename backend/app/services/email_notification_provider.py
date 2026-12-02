import logging
from typing import Callable
from uuid import uuid4

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user import User
from app.services.email_preferences import is_email_eligible
from app.services.email_providers import EmailMessage, EmailProvider
from app.services.email_templates import (
    render_incident_opened_email,
    render_incident_resolved_email,
)
from app.services.notification_providers import (
    DeliveryResult,
    NotificationMessage,
)

logger = logging.getLogger(__name__)


def incident_url(incident_id) -> str:
    base = settings.frontend_base_url.rstrip("/")
    return f"{base}/incidents/{incident_id}"


class EmailNotificationProvider:
    """Adapter from incident notification messages to a generic email provider.

    Incident detection and the delivery worker never depend on SMTP details:
    this class evaluates preferences, renders the message, and delegates the
    actual transport to the configured EmailProvider.
    """

    identifier = "email"

    def __init__(
        self,
        *,
        email_provider: EmailProvider,
        session_factory: Callable[[], Session],
    ) -> None:
        self._email_provider = email_provider
        self._session_factory = session_factory

    def deliver(self, message: NotificationMessage) -> DeliveryResult:
        db = self._session_factory()
        try:
            user = db.get(User, message.user_id) if message.user_id else None
            if user is None:
                return DeliveryResult(
                    success=False,
                    retryable=False,
                    error="Recipient account is unavailable",
                    skip=True,
                )
            if not is_email_eligible(db, user, message.event_type):
                return DeliveryResult(
                    success=False,
                    retryable=False,
                    error="Recipient is not verified or has disabled this email type",
                    skip=True,
                )
        finally:
            db.close()

        if message.incident_id is None or message.created_at is None or not message.recipient_email:
            return DeliveryResult(
                success=False,
                retryable=False,
                error="Notification message is missing email context",
                skip=True,
            )

        if message.event_type == "INCIDENT_OPENED":
            rendered = render_incident_opened_email(
                monitor_name=message.monitor_name,
                incident_id=message.incident_id,
                failure_reason=message.failure_reason,
                consecutive_failures=message.consecutive_count,
                failure_threshold=message.failure_threshold,
                opened_at=message.created_at,
                incident_url=incident_url(message.incident_id),
            )
        else:
            rendered = render_incident_resolved_email(
                monitor_name=message.monitor_name,
                incident_id=message.incident_id,
                recovery_threshold=message.recovery_threshold,
                consecutive_successes=message.consecutive_count,
                resolved_at=message.created_at,
                incident_url=incident_url(message.incident_id),
            )

        result = self._email_provider.send(
            EmailMessage(
                id=message.event_id or uuid4(),
                recipient=message.recipient_email,
                subject=rendered.subject,
                html_body=rendered.html_body,
                text_body=rendered.text_body,
            )
        )
        return DeliveryResult(
            success=result.accepted,
            retryable=result.retryable,
            provider_reference=result.provider_reference,
            error=result.error,
        )
