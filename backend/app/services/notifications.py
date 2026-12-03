"""UC-5 — Notification email service.

Sends rendered transactional emails (registration outcome and password
reset) via asynchronous SMTP, with bounded retries for transient failures.
Each dispatch and its final retry count are recorded in ``notification_log``.
"""
from __future__ import annotations

import asyncio
from asyncio import sleep
import logging
import socket
import ssl

import aiosmtplib
from email.message import EmailMessage
from email.utils import make_msgid
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.db.models import NotificationKind, NotificationLog, User

logger = logging.getLogger(__name__)

# Keep this existing request-time dispatch bounded, including connect/TLS/auth.
MAX_DELIVERY_ATTEMPTS = 3
RETRY_DELAY_SECONDS = 1
DELIVERY_TIMEOUT_SECONDS = 5


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, aiosmtplib.errors.SMTPRecipientsRefused):
        return bool(exc.recipients) and all(
            400 <= recipient.code < 500 for recipient in exc.recipients
        )
    # Check responses before connection errors: SMTPConnectResponseError is both.
    if isinstance(exc, aiosmtplib.errors.SMTPResponseException):
        return 400 <= exc.code < 500
    if isinstance(exc, aiosmtplib.errors.SMTPConnectError) and exc.__cause__ is not None:
        # aiosmtplib wraps DNS/TLS failures when opening the connection.
        return _is_retryable(exc.__cause__)
    if isinstance(exc, ssl.SSLError):
        return False
    if isinstance(exc, socket.gaierror):
        return exc.errno == socket.EAI_AGAIN
    return isinstance(exc, (TimeoutError, OSError))


def _error_summary(exc: Exception) -> str:
    # Provider text can contain addresses, credentials or message content.
    code = getattr(exc, "code", None)
    return f"{type(exc).__name__} (SMTP {code})" if code is not None else type(exc).__name__


class NotificationService:
    """Thin wrapper around ``aiosmtplib`` with structured logging."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._settings = get_settings()

    async def send(
        self,
        *,
        recipient: User,
        kind: NotificationKind,
        subject: str,
        body: str,
    ) -> NotificationLog:
        record = NotificationLog(
            recipient_user_id=recipient.id,
            recipient_email=recipient.email,
            kind=kind,
            subject=subject,
        )
        self._session.add(record)
        await self._session.flush()

        message = EmailMessage()
        message["From"] = self._settings.smtp_from
        message["To"] = recipient.email
        message["Subject"] = subject
        message["Message-ID"] = make_msgid()
        message.set_content(body)

        for attempt in range(MAX_DELIVERY_ATTEMPTS):
            record.retry_count = attempt
            try:
                # SMTP's timeout applies to individual operations. Also cap the
                # entire attempt so a slow server cannot hold the request open.
                await asyncio.wait_for(
                    aiosmtplib.send(
                        message,
                        hostname=self._settings.smtp_host,
                        port=self._settings.smtp_port,
                        username=self._settings.smtp_username,
                        password=self._settings.smtp_password,
                        start_tls=self._settings.smtp_starttls,
                        timeout=DELIVERY_TIMEOUT_SECONDS,
                    ),
                    timeout=DELIVERY_TIMEOUT_SECONDS,
                )
                record.delivered = True
                record.error_message = None
                break
            except Exception as exc:  # Record terminal errors, including bad configuration.
                record.delivered = False
                record.error_message = _error_summary(exc)
                retry = _is_retryable(exc) and attempt + 1 < MAX_DELIVERY_ATTEMPTS
                logger.warning(
                    "Notification %s attempt %s failed: %s; retry=%s",
                    record.id, attempt + 1, record.error_message, retry,
                )
                if not retry:
                    break
                await sleep(RETRY_DELAY_SECONDS)
        await self._session.flush()
        return record

    # --- Convenience helpers --------------------------------------------------

    async def notify_registration_outcome(self, user: User, *, approved: bool) -> None:
        kind = (
            NotificationKind.REGISTRATION_APPROVED
            if approved
            else NotificationKind.REGISTRATION_REJECTED
        )
        verdict = "Approved" if approved else "Rejected"
        subject = f"Expertise Insight Registration {verdict}"
        body = (
            f"Hello {user.full_name},\n\n"
            f"Your Expertise Insight account registration has been {verdict}.\n"
            + (
                "You may now sign in at "
                f"{self._settings.frontend_base_url}/login.\n"
                if approved
                else "If you believe this decision was made in error, please contact your Faculty Manager.\n"
            )
            + "\nRegards,\nExpertise Insight"
        )
        await self.send(recipient=user, kind=kind, subject=subject, body=body)

    async def notify_password_reset(self, user: User, token: str) -> NotificationLog:
        link = f"{self._settings.frontend_base_url}/reset-password?token={token}"
        subject = "Reset Your Expertise Insight Password"
        body = (
            f"Hello {user.full_name},\n\n"
            f"A password reset was requested for your account. The following link "
            f"is valid for {self._settings.password_reset_ttl_minutes} minutes:\n\n"
            f"{link}\n\n"
            "If you did not request this reset, you may safely ignore this message.\n\n"
            "Regards,\nExpertise Insight"
        )
        return await self.send(
            recipient=user,
            kind=NotificationKind.PASSWORD_RESET,
            subject=subject,
            body=body,
        )
