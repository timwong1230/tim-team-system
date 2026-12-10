"""Email alerts for problems nobody is watching for (e.g. the morning sheet check).

Env:
  POLAR_ALERT_EMAIL_TO — comma-separated recipients
  POLAR_SMTP_USER / POLAR_SMTP_PASSWORD — for Gmail, the address and an App Password
  POLAR_SMTP_HOST (default smtp.gmail.com), POLAR_SMTP_PORT (default 587, STARTTLS)
  POLAR_ALERT_EMAIL_FROM — defaults to POLAR_SMTP_USER
"""

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage


def alert_recipients() -> list[str]:
    raw = os.getenv("POLAR_ALERT_EMAIL_TO", "")
    return [a.strip() for a in raw.split(",") if a.strip()]


def email_config_gap() -> str | None:
    if not alert_recipients():
        return "POLAR_ALERT_EMAIL_TO is not set"
    if not os.getenv("POLAR_SMTP_USER", "").strip():
        return "POLAR_SMTP_USER is not set"
    if not os.getenv("POLAR_SMTP_PASSWORD", "").strip():
        return "POLAR_SMTP_PASSWORD is not set"
    return None


def send_alert(subject: str, body: str) -> tuple[bool, str | None]:
    """(sent, error). Never raises: an alert failure must not break the caller."""
    gap = email_config_gap()
    if gap:
        return False, gap
    user = os.getenv("POLAR_SMTP_USER", "").strip()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = os.getenv("POLAR_ALERT_EMAIL_FROM", "").strip() or user
    msg["To"] = ", ".join(alert_recipients())
    msg.set_content(body)
    host = os.getenv("POLAR_SMTP_HOST", "smtp.gmail.com").strip()
    port = int(os.getenv("POLAR_SMTP_PORT", "587") or 587)
    try:
        with smtplib.SMTP(host, port, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(user, os.getenv("POLAR_SMTP_PASSWORD", "").strip())
            smtp.send_message(msg)
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {exc}"
    return True, None
