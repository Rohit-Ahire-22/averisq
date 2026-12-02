import logging
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime, timezone
from email.message import EmailMessage as StdlibEmailMessage
from email.utils import format_datetime, formataddr, make_msgid
from typing import Callable, Protocol

from pydantic import SecretStr
from uuid import UUID

from app.core.config import settings
from app.services.notification_delivery import sanitize_error_message

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    id: UUID
    recipient: str
    subject: str
    html_body: str
    text_body: str


@dataclass(frozen=True)
class EmailDeliveryResult:
    accepted: bool
    retryable: bool = False
    provider_reference: str | None = None
    error: str | None = None

    @property
    def success(self) -> bool:
        return self.accepted


class EmailProvider(Protocol):
    identifier: str

    def send(self, message: EmailMessage) -> EmailDeliveryResult: ...


class EmailConfigurationError(Exception):
    pass


def build_stdlib_message(
    message: EmailMessage,
    *,
    from_name: str,
    from_address: str,
) -> StdlibEmailMessage:
    email = StdlibEmailMessage()
    email["From"] = formataddr((from_name, from_address))
    email["To"] = message.recipient
    email["Subject"] = message.subject
    email["Date"] = format_datetime(datetime.now(timezone.utc))
    email["Message-ID"] = make_msgid(domain="averisq.local")
    email["Auto-Submitted"] = "auto-generated"
    email["X-Auto-Response-Suppress"] = "All"
    email.set_content(message.text_body, subtype="plain", charset="utf-8")
    email.add_alternative(message.html_body, subtype="html", charset="utf-8")
    return email


def _describe_smtp_error(exc: BaseException) -> tuple[bool, str]:
    code = getattr(exc, "smtp_code", None)
    name = type(exc).__name__

    if isinstance(
        exc,
        (
            smtplib.SMTPAuthenticationError,
            smtplib.SMTPRecipientsRefused,
            smtplib.SMTPSenderRefused,
            smtplib.SMTPNotSupportedError,
        ),
    ):
        suffix = f" (SMTP code {code})" if isinstance(code, int) else ""
        return False, f"{name}{suffix}"

    if isinstance(code, int) and 400 <= code < 500:
        return True, f"{name} (temporary SMTP code {code})"
    if isinstance(code, int) and 500 <= code < 600:
        return False, f"{name} (SMTP code {code})"

    if isinstance(exc, smtplib.SMTPResponseException):
        return True, name

    return True, name


class GmailSmtpEmailProvider:
    """Gmail SMTP transport using STARTTLS and a Google App Password.

    This is the only production email transport. It sends real messages; tests
    inject a fake SMTP factory so no network connection is ever made.
    """

    identifier = "gmail_smtp"

    def __init__(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        username: str | None = None,
        password: str | None = None,
        from_name: str | None = None,
        from_address: str | None = None,
        timeout_seconds: float | None = None,
        enabled: bool | None = None,
        smtp_factory: Callable[..., object] | None = None,
        ssl_context_factory: Callable[[], ssl.SSLContext] | None = None,
    ) -> None:
        self._host = host if host is not None else settings.smtp_host
        self._port = port if port is not None else settings.smtp_port
        self._username = username if username is not None else settings.smtp_username
        secret = password if password is not None else settings.smtp_password
        self._password = (
            secret.get_secret_value() if isinstance(secret, SecretStr) else secret
        )
        self._from_name = from_name if from_name is not None else settings.email_from_name
        self._from_address = (
            from_address if from_address is not None else settings.email_from_address
        )
        self._timeout = (
            timeout_seconds
            if timeout_seconds is not None
            else settings.smtp_timeout_seconds
        )
        self._enabled = enabled if enabled is not None else settings.email_enabled
        self._smtp_factory: Callable[..., object] = smtp_factory or smtplib.SMTP
        self._ssl_context_factory = ssl_context_factory or ssl.create_default_context

    def validate_configuration(self) -> None:
        missing: list[str] = []
        if not self._enabled:
            missing.append("EMAIL_ENABLED")
        if not self._host:
            missing.append("SMTP_HOST")
        if not self._port:
            missing.append("SMTP_PORT")
        if not self._username:
            missing.append("SMTP_USERNAME")
        if not self._password:
            missing.append("SMTP_PASSWORD")
        if not self._from_address:
            missing.append("EMAIL_FROM_ADDRESS")
        if missing:
            raise EmailConfigurationError(
                "Email is not configured: " + ", ".join(sorted(missing))
            )

    def send(self, message: EmailMessage) -> EmailDeliveryResult:
        try:
            self.validate_configuration()
        except EmailConfigurationError as exc:
            return EmailDeliveryResult(
                accepted=False,
                retryable=False,
                error=sanitize_error_message(str(exc)),
            )

        payload = build_stdlib_message(
            message,
            from_name=self._from_name,
            from_address=str(self._from_address),
        )

        try:
            context = self._ssl_context_factory()
            with self._smtp_factory(
                self._host, self._port, timeout=self._timeout
            ) as smtp:
                smtp.ehlo()
                smtp.starttls(context=context)
                smtp.ehlo()
                smtp.login(self._username, self._password)
                smtp.send_message(payload)

        except Exception as exc:
            retryable, description = _describe_smtp_error(exc)
            return EmailDeliveryResult(
                accepted=False,
                retryable=retryable,
                error=sanitize_error_message(description),
            )

        reference = f"smtp-accepted:{message.id}"
        logger.info("SMTP server accepted email message %s", message.id)
        return EmailDeliveryResult(
            accepted=True,
            retryable=False,
            provider_reference=reference,
            error=None,
        )


class DryRunEmailProvider:
    """Development-only transport. It never sends a message.

    It is intentionally explicit in its status text so simulated delivery can
    never be mistaken for a real SMTP transmission.
    """

    identifier = "dry-run"

    def send(self, message: EmailMessage) -> EmailDeliveryResult:
        return EmailDeliveryResult(
            accepted=True,
            retryable=False,
            provider_reference=f"dry-run-not-sent:{message.id}",
            error=None,
        )


def create_email_provider() -> EmailProvider:
    if settings.email_provider == "gmail_smtp":
        return GmailSmtpEmailProvider()
    return DryRunEmailProvider()
