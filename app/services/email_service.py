"""Email delivery for completed interview reports."""
from __future__ import annotations

import html
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.config import Settings, get_settings
from app.services.errors import AppError

logger = logging.getLogger("ai_interviewer")

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
IST = timezone(timedelta(hours=5, minutes=30), "IST")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

CATEGORY_LABELS = {
    "role_knowledge": "Role-specific knowledge",
    "answer_relevance": "Answer relevance and accuracy",
    "problem_solving": "Problem-solving and reasoning",
    "communication": "Communication and structure",
    "resume_understanding": "Resume and project understanding",
}


def is_valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.match((value or "").strip()))


def _to_ist(value: Any) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        try:
            value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(IST)


def format_interview_datetime(value: Any) -> str:
    dt = _to_ist(value)
    if dt is None:
        return ""
    hour = dt.strftime("%I:%M %p").lstrip("0")
    return f"{dt.day} {dt.strftime('%b %Y')}, {hour} IST"


def score_band(score: float) -> str:
    if score <= 20:
        return "Needs significant improvement"
    if score <= 40:
        return "Beginner performance"
    if score <= 60:
        return "Developing"
    if score <= 80:
        return "Good"
    return "Strong"


def build_email_content(report: dict, interview_time: Any = None) -> tuple[str, str, str]:
    """Build the subject, HTML body and plain-text body for a report email."""
    name = str(report.get("candidate_name") or "Candidate")
    role = str(report.get("target_role") or "")
    mode = str(report.get("interview_mode") or "text").title()
    when = format_interview_datetime(interview_time or report.get("completed_at") or report.get("interview_date"))
    score = float(report.get("overall_score") or 0)
    subject = f"Interview report: {name} — {role}" + (f" · {when}" if when else "")

    category_lines = []
    for key, label in CATEGORY_LABELS.items():
        value = float((report.get("category_scores") or {}).get(key, 0))
        category_lines.append((label, value))

    strengths = [str(point) for point in report.get("strengths") or []]
    improvements = [str(point) for point in report.get("improvements") or []]
    topics = [str(point) for point in report.get("suggested_topics") or []]
    questions = report.get("question_feedback") or []
    overall_feedback = str(report.get("overall_feedback") or "")
    disclaimer = str(report.get("disclaimer") or "")
    partial = bool(report.get("partial"))

    esc = html.escape

    category_rows = "".join(
        f'<tr><td style="padding:6px 10px;border-bottom:1px solid #e5e7eb;">{esc(label)}</td>'
        f'<td style="padding:6px 10px;border-bottom:1px solid #e5e7eb;text-align:right;">{value:.0f} / 100</td></tr>'
        for label, value in category_lines
    )

    question_blocks = []
    for item in questions:
        qid = esc(str(item.get("question_id") or ""))
        item_score = float(item.get("score") or 0)
        max_score = float(item.get("max_score") or 0)
        status = "answered" if item.get("answered") else "not answered"
        feedback = esc(str(item.get("feedback") or "No feedback."))
        points = "".join(
            f"<li>{esc(str(point))}</li>" for point in item.get("suggested_points") or []
        )
        points_html = (
            f'<p style="margin:6px 0 2px 0;color:#4b5563;">A strong answer would include:</p><ul style="margin:0 0 0 18px;">{points}</ul>'
            if points
            else ""
        )
        question_blocks.append(
            f'<div style="margin:0 0 14px 0;padding:10px 12px;border:1px solid #e5e7eb;border-radius:8px;">'
            f'<p style="margin:0 0 6px 0;font-weight:700;">{qid} — {item_score:.0f}/{max_score:.0f} points ({status})</p>'
            f'<p style="margin:0 0 6px 0;">{feedback}</p>{points_html}</div>'
        )

    def bullet_list(items: list[str]) -> str:
        return "".join(f"<li>{esc(point)}</li>" for point in items)

    html_body = (
        '<html><body style="font-family:Arial,Helvetica,sans-serif;color:#111827;line-height:1.5;">'
        '<div style="max-width:720px;margin:0 auto;padding:16px;">'
        '<h2 style="margin:0 0 4px 0;color:#0B1F3A;">Thought Frameworks Interviewer</h2>'
        '<p style="margin:0 0 16px 0;color:#6b7280;">Interview report for HR</p>'
        f'<p style="margin:0 0 4px 0;"><strong>Candidate:</strong> {esc(name)}</p>'
        f'<p style="margin:0 0 4px 0;"><strong>Role:</strong> {esc(role)}</p>'
        f'<p style="margin:0 0 4px 0;"><strong>Interview mode:</strong> {esc(mode)} interview</p>'
        f'<p style="margin:0 0 4px 0;"><strong>Interview date and time:</strong> {esc(when or "Not available")}</p>'
        f'<p style="margin:0 0 16px 0;"><strong>Session:</strong> {esc(str(report.get("session_id") or ""))}</p>'
        + (
            '<p style="margin:0 0 16px 0;padding:8px 12px;background:#fef3c7;border-radius:6px;">'
            'This report is based on a partial interview. Some questions were not answered.</p>'
            if partial
            else ""
        )
        + f'<p style="margin:0 0 4px 0;font-size:20px;"><strong>Overall score: {score:.0f} / 100</strong> '
        f'({esc(score_band(score))})</p>'
        f'<p style="margin:0 0 16px 0;">{esc(overall_feedback)}</p>'
        '<h3 style="margin:18px 0 6px 0;color:#0B1F3A;">Category scores</h3>'
        f'<table style="width:100%;border-collapse:collapse;font-size:14px;">{category_rows}</table>'
        '<h3 style="margin:18px 0 6px 0;color:#0B1F3A;">Strengths</h3>'
        f'<ul style="margin:0 0 0 18px;">{bullet_list(strengths)}</ul>'
        '<h3 style="margin:18px 0 6px 0;color:#0B1F3A;">Areas for improvement</h3>'
        f'<ul style="margin:0 0 0 18px;">{bullet_list(improvements)}</ul>'
        '<h3 style="margin:18px 0 6px 0;color:#0B1F3A;">Question-wise feedback</h3>'
        f'{"".join(question_blocks) or "<p>No question feedback.</p>"}'
        + (
            '<h3 style="margin:18px 0 6px 0;color:#0B1F3A;">Topics to practise</h3>'
            f'<p style="margin:0 0 16px 0;">{esc(", ".join(topics))}</p>'
            if topics
            else ""
        )
        + f'<hr style="border:none;border-top:1px solid #e5e7eb;margin:18px 0 10px 0;">'
        f'<p style="margin:0;color:#6b7280;font-size:12px;">{esc(disclaimer)}</p>'
        '</div></body></html>'
    )

    text_lines = [
        "Thought Frameworks Interviewer — Interview report for HR",
        "",
        f"Candidate: {name}",
        f"Role: {role}",
        f"Interview mode: {mode} interview",
        f"Interview date and time: {when or 'Not available'}",
        f"Session: {report.get('session_id') or ''}",
        "",
    ]
    if partial:
        text_lines.append("Note: This report is based on a partial interview. Some questions were not answered.")
        text_lines.append("")
    text_lines += [
        f"Overall score: {score:.0f} / 100 ({score_band(score)})",
        overall_feedback,
        "",
        "Category scores:",
    ]
    for label, value in category_lines:
        text_lines.append(f"- {label}: {value:.0f} / 100")
    text_lines += ["", "Strengths:"]
    text_lines += [f"- {point}" for point in strengths] or ["- None"]
    text_lines += ["", "Areas for improvement:"]
    text_lines += [f"- {point}" for point in improvements] or ["- None"]
    text_lines += ["", "Question-wise feedback:"]
    for item in questions:
        status = "answered" if item.get("answered") else "not answered"
        text_lines.append(
            f"- {item.get('question_id')} — {float(item.get('score') or 0):.0f}/"
            f"{float(item.get('max_score') or 0):.0f} points ({status}): "
            f"{item.get('feedback') or 'No feedback.'}"
        )
        for point in item.get("suggested_points") or []:
            text_lines.append(f"  - A strong answer would include: {point}")
    if topics:
        text_lines += ["", "Topics to practise: " + ", ".join(topics)]
    if disclaimer:
        text_lines += ["", disclaimer]

    return subject, html_body, "\n".join(text_lines)


class EmailService:
    """Send the interview report to an HR email address through Brevo."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    @property
    def configured(self) -> bool:
        return bool(self.settings.brevo_api_key and self.settings.email_from)

    def send_report(
        self, report: dict, interview_time: Any = None, to_email: str = ""
    ) -> dict:
        raw_to = (to_email or "").strip()
        recipients = (
            [item.strip().lower() for item in raw_to.split(",") if item.strip()]
            if raw_to
            else self.settings.hr_report_emails
        )
        if not recipients:
            raise AppError(
                "HR_EMAIL_REQUIRED",
                "No HR email is saved on the server. Add HR_REPORT_EMAIL, or type an email address to send the report.",
                422,
            )
        if any(not is_valid_email(item) for item in recipients):
            raise AppError(
                "INVALID_EMAIL",
                "The HR email address is not valid. Check it and try again.",
                422,
            )
        if not self.configured:
            raise AppError(
                "EMAIL_NOT_CONFIGURED",
                "Email delivery is not set up yet. Add BREVO_API_KEY and EMAIL_FROM on the server.",
                503,
            )

        subject, html_body, text_body = build_email_content(report, interview_time)
        payload = {
            "sender": {
                "name": self.settings.email_from_name or "Thought Frameworks Interviewer",
                "email": self.settings.email_from,
            },
            "to": [{"email": item} for item in recipients],
            "subject": subject,
            "htmlContent": html_body,
            "textContent": text_body,
        }
        headers = {
            "accept": "application/json",
            "content-type": "application/json",
            "api-key": self.settings.brevo_api_key,
        }
        try:
            response = httpx.post(BREVO_API_URL, headers=headers, json=payload, timeout=20.0)
        except httpx.HTTPError:
            logger.warning("Email request failed: network error")
            raise AppError(
                "EMAIL_UNAVAILABLE",
                "Could not reach the email service. Please retry.",
                503,
            )

        if response.status_code >= 400:
            logger.warning("Email send failed with status %s", response.status_code)
            if response.status_code == 401:
                message = "The email service key is not valid."
            elif response.status_code == 400 and "sender" in response.text.lower():
                message = "The sender email is not verified in Brevo."
            else:
                message = "The email service could not send the message. Please retry."
            raise AppError("EMAIL_SEND_FAILED", message, 502)

        message_id = ""
        try:
            message_id = str(response.json().get("messageId") or "")
        except ValueError:
            pass
        return {
            "sent": True,
            "to": ", ".join(recipients),
            "recipients": recipients,
            "message_id": message_id,
            "sent_at": datetime.now(timezone.utc).isoformat(),
        }
