from __future__ import annotations

import html
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import Settings
from app.schemas.analysis import AnalyzeResponse

logger = logging.getLogger(__name__)


class EmailDeliveryError(RuntimeError):
    pass


def email_is_configured(settings: Settings) -> bool:
    configured_values = [
        settings.smtp_host,
        settings.smtp_sender,
        settings.smtp_username,
        settings.smtp_password,
    ]
    return all(
        value and not value.startswith("replace-with-")
        for value in configured_values
    )


def send_report_email(
    report: AnalyzeResponse,
    recipient: str,
    settings: Settings,
) -> None:
    if not email_is_configured(settings):
        raise EmailDeliveryError(
            "SMTP is not fully configured. Set SMTP_HOST, SMTP_USERNAME, "
            "SMTP_PASSWORD, and SMTP_SENDER with real values."
        )

    masked_username = (
        f"{settings.smtp_username[:5]}...{settings.smtp_username[-15:]}"
        if settings.smtp_username
        else "missing"
    )
    print(
        "Sending report email "
        f"to={recipient} "
        f"from={settings.smtp_sender} "
        f"host={settings.smtp_host}:{settings.smtp_port} "
        f"username={masked_username}"
    )
    logger.info(
        "Sending report email via SMTP",
        extra={"recipient": recipient, "sender": settings.smtp_sender, "topic": report.topic},
    )
    message = EmailMessage()
    message["Subject"] = f"Market Intelligence Report: {report.topic}"
    message["From"] = settings.smtp_sender
    message["To"] = recipient
    message.set_content(_render_report_text(report))
    message.add_alternative(_render_report_html(report), subtype="html")

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_username and settings.smtp_password:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)


def _render_report_html(report: AnalyzeResponse) -> str:
    sentiment_color = {
        "positive": "#047857",
        "neutral": "#4b5563",
        "negative": "#b91c1c",
        "mixed": "#7c3aed",
    }.get(report.sentiment, "#4b5563")
    domains = ", ".join(html.escape(domain) for domain in report.sourceComparison.source_domains[:6])
    return f"""
<!doctype html>
<html>
  <body style="margin:0;background:#f3f4f6;font-family:Arial,Helvetica,sans-serif;color:#111827;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3f4f6;padding:24px 0;">
      <tr>
        <td align="center">
          <table role="presentation" width="680" cellspacing="0" cellpadding="0" style="width:680px;max-width:94%;background:#ffffff;border:1px solid #e5e7eb;border-radius:12px;overflow:hidden;">
            <tr>
              <td style="background:#111827;padding:28px 32px;color:#ffffff;">
                <div style="font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:#a7f3d0;">Market Intelligence</div>
                <h1 style="margin:8px 0 10px;font-size:28px;line-height:1.2;font-weight:700;">{_e(report.topic)} Report</h1>
                <div style="font-size:14px;color:#d1d5db;">Balanced news analysis, scenario framing, and source comparison.</div>
              </td>
            </tr>
            <tr>
              <td style="padding:24px 32px 8px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                  <tr>
                    <td style="padding:0 0 14px;">
                      <span style="display:inline-block;background:{sentiment_color};color:#ffffff;border-radius:999px;padding:7px 12px;font-size:13px;font-weight:700;text-transform:capitalize;">{_e(report.sentiment)} sentiment</span>
                    </td>
                  </tr>
                </table>
                <div style="font-size:13px;font-weight:700;color:#374151;text-transform:uppercase;letter-spacing:.05em;margin-bottom:8px;">TL;DR</div>
                <p style="margin:0;font-size:17px;line-height:1.55;color:#111827;">{_e(report.tldr)}</p>
              </td>
            </tr>
            <tr>
              <td style="padding:20px 32px 4px;">
                <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                  <tr>
                    <td width="50%" valign="top" style="padding-right:8px;">
                      {_card('Bull Case', '#ecfdf5', '#047857', report.bullCase)}
                    </td>
                    <td width="50%" valign="top" style="padding-left:8px;">
                      {_card('Bear Case', '#fef2f2', '#b91c1c', report.bearCase)}
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
            <tr>
              <td style="padding:16px 32px 4px;">
                {_section('Risks To Watch', report.risks, '#fff7ed', '#c2410c')}
              </td>
            </tr>
            <tr>
              <td style="padding:16px 32px 4px;">
                <div style="font-size:18px;font-weight:700;margin-bottom:12px;">Scenario Outlook</div>
                {_scenario_table(report)}
              </td>
            </tr>
            <tr>
              <td style="padding:16px 32px 4px;">
                <div style="font-size:18px;font-weight:700;margin-bottom:10px;">Source Comparison</div>
                <div style="border:1px solid #e5e7eb;border-radius:10px;padding:16px;background:#f9fafb;">
                  <div style="font-size:13px;font-weight:700;color:#374151;margin-bottom:6px;">Consensus</div>
                  {_paragraphs(report.sourceComparison.consensus)}
                  <div style="font-size:13px;font-weight:700;color:#374151;margin:14px 0 6px;">Divergences</div>
                  {_paragraphs(report.sourceComparison.divergences)}
                  <div style="font-size:12px;color:#6b7280;margin-top:12px;">Sources: {domains or 'Not enough source domains available.'}</div>
                </div>
              </td>
            </tr>
            <tr>
              <td style="padding:16px 32px 24px;">
                <div style="font-size:18px;font-weight:700;margin-bottom:10px;">Citations</div>
                {_citations(report)}
              </td>
            </tr>
            <tr>
              <td style="background:#f9fafb;border-top:1px solid #e5e7eb;padding:18px 32px;color:#6b7280;font-size:12px;line-height:1.5;">
                {_e(report.disclaimer)}
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>
"""


def _render_report_text(report: AnalyzeResponse) -> str:
    return "\n".join(
        [
            f"Market Intelligence Report: {report.topic}",
            "",
            f"TL;DR: {report.tldr}",
            f"Sentiment: {report.sentiment}",
            "",
            "Bull case:",
            *_bullets(report.bullCase),
            "",
            "Bear case:",
            *_bullets(report.bearCase),
            "",
            "Risks:",
            *_bullets(report.risks),
            "",
            "Scenario outlook:",
            f"Upside: {' '.join(report.scenarioOutlook.upside)}",
            f"Base: {' '.join(report.scenarioOutlook.base)}",
            f"Downside: {' '.join(report.scenarioOutlook.downside)}",
            "",
            "Source comparison:",
            f"Consensus: {' '.join(report.sourceComparison.consensus)}",
            f"Divergences: {' '.join(report.sourceComparison.divergences)}",
            "",
            "Citations:",
            *[
                f"- {citation.title} ({citation.source_domain or 'source'}): {citation.url}"
                for citation in report.citations
            ],
            "",
            report.disclaimer,
        ]
    )


def _card(title: str, bg: str, color: str, values: list[str]) -> str:
    return (
        f'<div style="background:{bg};border:1px solid #e5e7eb;border-radius:10px;padding:16px;">'
        f'<div style="font-size:16px;font-weight:700;color:{color};margin-bottom:10px;">{_e(title)}</div>'
        f'{_list(values)}'
        '</div>'
    )


def _section(title: str, values: list[str], bg: str, color: str) -> str:
    return (
        f'<div style="background:{bg};border:1px solid #e5e7eb;border-radius:10px;padding:16px;">'
        f'<div style="font-size:18px;font-weight:700;color:{color};margin-bottom:10px;">{_e(title)}</div>'
        f'{_list(values)}'
        '</div>'
    )


def _scenario_table(report: AnalyzeResponse) -> str:
    rows = [
        ("Upside", "#ecfdf5", report.scenarioOutlook.upside),
        ("Base", "#eff6ff", report.scenarioOutlook.base),
        ("Downside", "#fef2f2", report.scenarioOutlook.downside),
    ]
    cells = "".join(
        f'<td valign="top" style="background:{bg};border:1px solid #e5e7eb;border-radius:10px;padding:14px;width:33%;">'
        f'<div style="font-size:14px;font-weight:700;margin-bottom:8px;">{label}</div>'
        f'{_list(values)}'
        '</td>'
        for label, bg, values in rows
    )
    return f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0"><tr>{cells}</tr></table>'


def _citations(report: AnalyzeResponse) -> str:
    if not report.citations:
        return '<div style="font-size:14px;color:#6b7280;">No citations available.</div>'
    items = []
    for citation in report.citations[:10]:
        items.append(
            '<tr>'
            '<td style="padding:10px 0;border-bottom:1px solid #e5e7eb;">'
            f'<a href="{_e(str(citation.url))}" style="color:#2563eb;text-decoration:none;font-weight:700;">{_e(citation.title)}</a>'
            f'<div style="font-size:12px;color:#6b7280;margin-top:4px;">{_e(citation.source_domain or "source")}</div>'
            '</td>'
            '</tr>'
        )
    return '<table role="presentation" width="100%" cellspacing="0" cellpadding="0">' + ''.join(items) + '</table>'


def _paragraphs(values: list[str]) -> str:
    if not values:
        return '<p style="margin:0;color:#6b7280;font-size:14px;">Not enough evidence.</p>'
    return ''.join(f'<p style="margin:0 0 8px;font-size:14px;line-height:1.5;">{_e(value)}</p>' for value in values)


def _list(values: list[str]) -> str:
    if not values:
        values = ["Not enough evidence."]
    return '<ul style="margin:0;padding-left:18px;">' + ''.join(
        f'<li style="margin:0 0 8px;font-size:14px;line-height:1.45;">{_e(value)}</li>'
        for value in values
    ) + '</ul>'


def _bullets(values: list[str]) -> list[str]:
    return [f"- {value}" for value in values] if values else ["- Not enough evidence."]


def _e(value: str) -> str:
    return html.escape(str(value), quote=True)
