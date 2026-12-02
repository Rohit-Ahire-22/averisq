from dataclasses import dataclass
from datetime import datetime
from html import escape
from uuid import UUID


@dataclass(frozen=True)
class RenderedEmail:
    subject: str
    html_body: str
    text_body: str


_BRAND_COLOR = "#0284c7"
_BACKGROUND = "#f1f5f9"


def _layout(title: str, preheader: str, content_html: str, content_text: str) -> RenderedEmail:
    html_body = f"""<!doctype html>
<html lang="en">
  <body style="margin:0;padding:24px;background:{_BACKGROUND};font-family:Arial,Helvetica,sans-serif;color:#0f172a;">
    <div style="display:none;max-height:0;overflow:hidden;opacity:0;">{escape(preheader)}</div>
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:600px;margin:0 auto;background:#ffffff;border-radius:12px;border:1px solid #e2e8f0;">
      <tr>
        <td style="padding:24px;border-bottom:3px solid {_BRAND_COLOR};">
          <p style="margin:0;font-size:20px;font-weight:700;color:{_BRAND_COLOR};">Averisq</p>
          <p style="margin:4px 0 0;font-size:12px;color:#64748b;">API Reliability &amp; Observability</p>
        </td>
      </tr>
      <tr>
        <td style="padding:24px;">
          <h1 style="margin:0 0 16px;font-size:20px;line-height:1.3;">{escape(title)}</h1>
          {content_html}
        </td>
      </tr>
      <tr>
        <td style="padding:16px 24px;border-top:1px solid #e2e8f0;font-size:12px;color:#64748b;">
          You are receiving this because email notifications are enabled for your Averisq account. In-app notifications are managed separately.
        </td>
      </tr>
    </table>
  </body>
</html>"""

    text_body = (
        "Averisq | API Reliability & Observability\n\n"
        f"{title}\n\n"
        f"{content_text}\n\n"
        "You are receiving this because email notifications are enabled for your "
        "Averisq account. In-app notifications are managed separately.\n"
    )
    return RenderedEmail(subject=title, html_body=html_body, text_body=text_body)


def _row(label: str, value: str | int) -> str:
    return (
        '<tr><td style="padding:6px 12px 6px 0;font-size:14px;color:#475569;">'
        f"{escape(label)}</td>"
        '<td style="padding:6px 0;font-size:14px;font-weight:600;color:#0f172a;">'
        f"{escape(str(value))}</td></tr>"
    )


def render_incident_opened_email(
    *,
    monitor_name: str,
    incident_id: UUID,
    failure_reason: str | None,
    consecutive_failures: int | None,
    failure_threshold: int | None,
    opened_at: datetime,
    incident_url: str,
) -> RenderedEmail:
    title = f"Incident opened: {monitor_name}"
    reason = failure_reason or "No failure reason recorded"
    rows = "".join(
        [
            _row("Monitor", monitor_name),
            _row("Incident ID", str(incident_id)),
            _row("Failure reason", reason),
            _row("Consecutive failures", consecutive_failures if consecutive_failures is not None else "unknown"),
            _row("Failure threshold", failure_threshold if failure_threshold is not None else "unknown"),
            _row("Opened at", opened_at.isoformat()),
        ]
    )
    html_content = (
        '<table role="presentation" cellpadding="0" cellspacing="0">'
        f"{rows}</table>"
        '<p style="margin:18px 0 0;font-size:14px;">'
        f'<a href="{escape(incident_url, quote=True)}" style="color:{_BRAND_COLOR};">View incident in Averisq</a>'
        "</p>"
    )
    text_content = (
        f"Monitor: {monitor_name}\n"
        f"Incident ID: {incident_id}\n"
        f"Failure reason: {reason}\n"
        f"Consecutive failures: {consecutive_failures if consecutive_failures is not None else 'unknown'}\n"
        f"Failure threshold: {failure_threshold if failure_threshold is not None else 'unknown'}\n"
        f"Opened at: {opened_at.isoformat()}\n"
        f"View incident: {incident_url}"
    )
    return _layout(title, f"Incident opened for {monitor_name}", html_content, text_content)


def render_incident_resolved_email(
    *,
    monitor_name: str,
    incident_id: UUID,
    recovery_threshold: int | None,
    consecutive_successes: int | None,
    resolved_at: datetime,
    incident_url: str,
) -> RenderedEmail:
    title = f"Incident resolved: {monitor_name}"
    rows = "".join(
        [
            _row("Monitor", monitor_name),
            _row("Incident ID", str(incident_id)),
            _row("Recovery threshold", recovery_threshold if recovery_threshold is not None else "unknown"),
            _row("Consecutive successful checks", consecutive_successes if consecutive_successes is not None else "unknown"),
            _row("Resolved at", resolved_at.isoformat()),
        ]
    )
    html_content = (
        '<table role="presentation" cellpadding="0" cellspacing="0">'
        f"{rows}</table>"
        '<p style="margin:18px 0 0;font-size:14px;">'
        f'<a href="{escape(incident_url, quote=True)}" style="color:{_BRAND_COLOR};">View incident in Averisq</a>'
        "</p>"
    )
    text_content = (
        f"Monitor: {monitor_name}\n"
        f"Incident ID: {incident_id}\n"
        f"Recovery threshold: {recovery_threshold if recovery_threshold is not None else 'unknown'}\n"
        f"Consecutive successful checks: {consecutive_successes if consecutive_successes is not None else 'unknown'}\n"
        f"Resolved at: {resolved_at.isoformat()}\n"
        f"View incident: {incident_url}"
    )
    return _layout(title, f"Incident resolved for {monitor_name}", html_content, text_content)


def render_verification_email(*, verification_url: str, is_change: bool) -> RenderedEmail:
    title = "Verify your Averisq email address" if not is_change else "Verify your new Averisq email address"
    description = (
        "Confirm this address to enable incident email notifications."
        if not is_change
        else "Confirm this address to replace your current account email. Your current address stays active until you verify."
    )
    html_content = (
        f'<p style="margin:0 0 18px;font-size:14px;line-height:1.6;color:#334155;">{escape(description)}</p>'
        '<p style="margin:0 0 18px;font-size:14px;">'
        f'<a href="{escape(verification_url, quote=True)}" style="background:{_BRAND_COLOR};color:#ffffff;padding:10px 18px;border-radius:8px;text-decoration:none;font-weight:600;">Verify email address</a>'
        "</p>"
        '<p style="margin:0;font-size:12px;color:#64748b;">If you did not request this, you can ignore this message. The link expires soon and can only be used once.</p>'
    )
    text_content = (
        f"{description}\n\n"
        f"Open this link to verify: {verification_url}\n\n"
        "If you did not request this, you can ignore this message. "
        "The link expires soon and can only be used once."
    )
    return RenderedEmail(title, html_content, text_content)
