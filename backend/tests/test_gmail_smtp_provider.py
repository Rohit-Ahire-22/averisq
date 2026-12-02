import smtplib
import socket
from uuid import uuid4

import pytest

from app.services.email_providers import (
    GmailSmtpEmailProvider,
    build_stdlib_message,
)


class FakeSMTP:
    def __init__(self, host, port, timeout=None, failure=None):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.failure = failure
        self.calls = []
        self.sent = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def ehlo(self):
        self.calls.append("ehlo")
        if self.failure == "ehlo":
            raise self.failure_exception

    def starttls(self, context=None):
        self.calls.append(("starttls", context))
        if self.failure == "starttls":
            raise self.failure_exception

    def login(self, username, password):
        self.calls.append(("login", username, password))
        if self.failure == "login":
            raise self.failure_exception

    def send_message(self, message):
        self.calls.append("send_message")
        if self.failure == "send":
            raise self.failure_exception
        self.sent.append(message)

    @property
    def failure_exception(self):
        return self._exception

    def set_exception(self, exc):
        self._exception = exc


def make_provider(smtp_factory, **overrides):
    defaults = dict(
        host="smtp.gmail.com",
        port=587,
        username="alerts@example.com",
        password="app-password-value",
        from_name="Averisq Alerts",
        from_address="alerts@example.com",
        timeout_seconds=7.5,
        enabled=True,
        smtp_factory=smtp_factory,
        ssl_context_factory=lambda: object(),
    )
    defaults.update(overrides)
    return GmailSmtpEmailProvider(**defaults)


def make_email():
    from app.services.email_providers import EmailMessage

    return EmailMessage(
        id=uuid4(),
        recipient="user@example.com",
        subject="Incident opened: API",
        html_body="<p>Hello &amp; welcome</p>",
        text_body="Hello & welcome",
    )


def test_build_stdlib_message_has_alternative_parts_and_headers():
    message = make_email()
    payload = build_stdlib_message(
        message,
        from_name="Averisq Alerts",
        from_address="alerts@example.com",
    )
    assert payload["To"] == "user@example.com"
    assert payload["Subject"] == "Incident opened: API"
    assert payload["Auto-Submitted"] == "auto-generated"
    assert payload["X-Auto-Response-Suppress"] == "All"
    assert payload["Message-ID"]
    contents = payload.get_body(preferencelist=("html",)).get_content()
    assert "Hello &amp; welcome" in contents
    text = payload.get_body(preferencelist=("plain",)).get_content()
    assert "Hello & welcome" in text


def test_gmail_provider_uses_starttls_and_authenticates():
    instances = []

    def factory(host, port, timeout=None):
        client = FakeSMTP(host, port, timeout)
        instances.append(client)
        return client

    result = make_provider(factory).send(make_email())
    assert result.accepted is True
    assert result.provider_reference.startswith("smtp-accepted:")
    client = instances[0]
    assert client.host == "smtp.gmail.com"
    assert client.port == 587
    assert client.timeout == 7.5
    assert client.calls[0] == "ehlo"
    assert client.calls[1][0] == "starttls"
    assert client.calls[2] == "ehlo"
    assert client.calls[3] == ("login", "alerts@example.com", "app-password-value")
    assert client.calls[4] == "send_message"
    assert len(client.sent) == 1


def test_starttls_uses_certificate_verifying_context(monkeypatch):
    contexts = []

    def factory(host, port, timeout=None):
        return FakeSMTP(host, port, timeout)

    def context_factory():
        context = object()
        contexts.append(context)
        return context

    make_provider(factory, ssl_context_factory=context_factory).send(make_email())
    assert len(contexts) == 1


def test_authentication_failure_is_permanent_and_does_not_leak_password():
    def factory(host, port, timeout=None):
        client = FakeSMTP(host, port, timeout)
        client.failure = "login"
        client.set_exception(
            smtplib.SMTPAuthenticationError(535, "Bad credentials app-password-value")
        )
        return client

    result = make_provider(factory).send(make_email())
    assert result.accepted is False
    assert result.retryable is False
    assert "app-password-value" not in (result.error or "")
    assert "SMTPAuthenticationError" in result.error


def test_smtp_rejection_is_permanent():
    def factory(host, port, timeout=None):
        client = FakeSMTP(host, port, timeout)
        client.failure = "send"
        client.set_exception(smtplib.SMTPRecipientsRefused({"user@example.com": (550, "rejected")}))
        return client

    result = make_provider(factory).send(make_email())
    assert result.accepted is False
    assert result.retryable is False
    assert "SMTPRecipientsRefused" in result.error


def test_temporary_smtp_code_is_retryable():
    def factory(host, port, timeout=None):
        client = FakeSMTP(host, port, timeout)
        client.failure = "send"
        client.set_exception(smtplib.SMTPDataError(451, "temporary"))
        return client

    result = make_provider(factory).send(make_email())
    assert result.accepted is False
    assert result.retryable is True
    assert "451" in result.error


def test_connection_timeout_is_retryable():
    def factory(host, port, timeout=None):
        client = FakeSMTP(host, port, timeout)
        client.failure = "ehlo"
        client.set_exception(socket.timeout("timed out"))
        return client

    result = make_provider(factory).send(make_email())
    assert result.accepted is False
    assert result.retryable is True
    assert "TimeoutError" in result.error


def test_network_failure_is_retryable_and_sanitized():
    def factory(host, port, timeout=None):
        client = FakeSMTP(host, port, timeout)
        client.failure = "ehlo"
        client.set_exception(OSError("connection refused password=secret"))
        return client

    result = make_provider(factory).send(make_email())
    assert result.accepted is False
    assert result.retryable is True
    assert "secret" not in (result.error or "")


def test_missing_configuration_is_permanent_and_lists_only_names():
    provider = make_provider(
        lambda *a, **k: pytest.fail("SMTP must not be contacted"),
        username=None,
        password=None,
        from_address=None,
    )
    result = provider.send(make_email())
    assert result.accepted is False
    assert result.retryable is False
    for name in ("SMTP_PASSWORD", "SMTP_USERNAME", "EMAIL_FROM_ADDRESS"):
        assert name in result.error
    assert "app-password-value" not in result.error


def test_disabled_email_is_permanent_failure():
    provider = make_provider(
        lambda *a, **k: pytest.fail("SMTP must not be contacted"),
        enabled=False,
    )
    result = provider.send(make_email())
    assert result.accepted is False
    assert result.retryable is False
    assert "EMAIL_ENABLED" in result.error
