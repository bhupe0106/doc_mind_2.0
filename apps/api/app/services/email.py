"""Transactional email. Falls back to logging when SMTP is not configured."""

from __future__ import annotations

import asyncio
import logging
import smtplib
from email.message import EmailMessage

from app.core.config import settings

logger = logging.getLogger("docmind.email")


def _send_smtp(to: str, subject: str, html: str) -> None:
    message = EmailMessage()
    message["From"] = settings.email_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content("This message requires an HTML-capable email client.")
    message.add_alternative(html, subtype="html")
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as server:
        if settings.smtp_starttls:
            server.starttls()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(message)


async def send_email(to: str, subject: str, html: str) -> bool:
    """Return True when the email was handed to SMTP."""
    if not settings.smtp_host:
        logger.info("SMTP not configured; email to %s with subject '%s' was not sent", to, subject)
        return False
    try:
        await asyncio.to_thread(_send_smtp, to, subject, html)
        return True
    except Exception as exc:
        logger.warning("SMTP delivery failed for %s: %s", to, exc)
        return False


def verification_email(link: str) -> tuple[str, str]:
    return (
        "Verify your DocMind AI email",
        f"<p>Welcome to DocMind AI.</p><p><a href='{link}'>Verify your email address</a></p>"
        f"<p>If you did not create this account, ignore this email.</p>",
    )


def password_reset_email(link: str) -> tuple[str, str]:
    return (
        "Reset your DocMind AI password",
        f"<p><a href='{link}'>Choose a new password</a></p>"
        f"<p>This link expires in 60 minutes. If you did not request it, ignore this email.</p>",
    )
