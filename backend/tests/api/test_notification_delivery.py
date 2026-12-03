"""UC-2/4/5 HTTP + PostgreSQL regressions; SMTP alone is substituted.

Run from backend:
  .venv/Scripts/python -m pytest tests/api/test_notification_delivery.py -q

Only synthetic users in a disposable local schema are touched. No real mail
is sent. Retry waits are replaced; the whole-attempt timeout test uses a real
short deadline against a deliberately stalled SMTP coroutine.
"""
import asyncio
import re
import socket
import socketserver
import ssl
import threading
from datetime import datetime, timedelta, timezone
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
from unittest.mock import AsyncMock, call
from uuid import uuid4

import aiosmtplib
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.api import routes_admin, routes_auth
from app.api.dependencies import get_current_user
from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.security import hash_password, hash_reset_token, verify_password
from app.db.base import Base
from app.db.models import (
    AccountStatus, NotificationKind, NotificationLog, PasswordResetToken,
    PortfolioType, User, UserRole,
)
from app.db.session import get_session
from app.services import notifications


OLD_PASSWORD = "SyntheticOld1!"
NEW_PASSWORD = "SyntheticNew2!"


@pytest.fixture(scope="module")
def sessions():
    url = get_settings().database_url
    if make_url(url).host not in ("localhost", "127.0.0.1", "::1"):
        pytest.skip("Disposable schemas are only created on local PostgreSQL.")
    schema = "test_mail_" + uuid4().hex
    admin = create_async_engine(url, poolclass=NullPool)
    engine = create_async_engine(
        url, poolclass=NullPool,
        execution_options={"schema_translate_map": {None: schema}},
        connect_args={"server_settings": {"search_path": f"{schema},public"}},
    )

    async def setup():
        async with admin.begin() as connection:
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)

    asyncio.run(setup())
    try:
        yield async_sessionmaker(engine, expire_on_commit=False)
    finally:
        async def cleanup():
            await engine.dispose()
            async with admin.begin() as connection:
                await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()
        asyncio.run(cleanup())


@pytest.fixture
def flow(sessions, monkeypatch):
    user_id = uuid4()
    email = f"mail-{user_id.hex}@um.edu.my"

    async def seed():
        async with sessions() as session:
            session.add(User(
                id=user_id, full_name="Synthetic mail test", email=email,
                password_hash=hash_password(OLD_PASSWORD),
                role=UserRole.ACADEMIC_STAFF, status=AccountStatus.ACTIVE,
                first_login_completed=True,
            ))
            await session.commit()
    asyncio.run(seed())

    async def dependency():
        async with sessions() as session:
            try:
                yield session
            except Exception:
                await session.rollback()
                raise

    app = FastAPI()
    register_exception_handlers(app)
    app.include_router(routes_auth.router, prefix="/api/v1")
    app.include_router(routes_admin.router, prefix="/api/v1")
    app.dependency_overrides[get_session] = dependency
    actor = SimpleNamespace(portfolios=[SimpleNamespace(
        portfolio_type=PortfolioType.FACULTY_MANAGER,
    )])
    app.dependency_overrides[get_current_user] = lambda: actor
    real_send = notifications.aiosmtplib.send
    smtp = AsyncMock(return_value=({}, "OK"))
    delay = AsyncMock()
    monkeypatch.setattr(notifications.aiosmtplib, "send", smtp)
    monkeypatch.setattr(notifications, "sleep", delay)

    async def snapshot():
        async with sessions() as session:
            return SimpleNamespace(
                logs=list(await session.scalars(select(NotificationLog).where(
                    NotificationLog.recipient_email == email,
                ).order_by(NotificationLog.created_at, NotificationLog.id))),
                tokens=list(await session.scalars(select(PasswordResetToken).where(
                    PasswordResetToken.user_id == user_id,
                ))),
                user=await session.get(User, user_id),
            )

    def tokens_sent():
        return [re.search(r"token=([\w-]+)", args.args[0].get_content()).group(1)
                for args in smtp.await_args_list]

    with TestClient(app) as client:
        yield SimpleNamespace(
            client=client, user_id=user_id, email=email, smtp=smtp, delay=delay,
            sessions=sessions, real_send=real_send, state=lambda: asyncio.run(snapshot()),
            request=lambda: client.post("/api/v1/auth/forgot-password", json={"email": email}),
            reset=lambda link, **extra: client.post("/api/v1/auth/reset-password", json={
                "token": link, "new_password": NEW_PASSWORD,
                "confirm_password": NEW_PASSWORD, **extra,
            }),
            tokens_sent=tokens_sent,
        )


@pytest.mark.parametrize("failures", [0, 1, 2])
def test_send_success_and_transient_recovery_use_one_link_and_log(flow, failures):
    flow.smtp.side_effect = [aiosmtplib.errors.SMTPDataError(451, "temporary")] * failures + [({}, "OK")]
    response = flow.request()
    assert response.status_code == 202, response.text
    assert response.json() == {"status": "reset_email_sent"}
    assert flow.smtp.await_count == failures + 1
    assert flow.delay.await_args_list == [call(1)] * failures
    state = flow.state()
    assert len(state.logs) == len(state.tokens) == 1
    log = state.logs[0]
    assert log.delivered and log.retry_count == failures and log.error_message is None
    assert log.kind == NotificationKind.PASSWORD_RESET
    sent = flow.tokens_sent()
    assert len(set(sent)) == 1
    assert state.tokens[0].token_hash == hash_reset_token(sent[0]) != sent[0]
    assert len({args.args[0]["Message-ID"] for args in flow.smtp.await_args_list}) == 1
    for args in flow.smtp.await_args_list:
        assert args.args[0]["To"] == flow.email
        assert args.kwargs["timeout"] == notifications.DELIVERY_TIMEOUT_SECONDS
    assert flow.reset(sent[0]).status_code == 204
    state = flow.state()
    assert state.tokens[0].consumed_at is not None
    assert verify_password(NEW_PASSWORD, state.user.password_hash)
    assert not verify_password(OLD_PASSWORD, state.user.password_hash)
    login = flow.client.post("/api/v1/auth/login", json={"email": flow.email, "password": NEW_PASSWORD})
    assert login.status_code == 200 and login.json()["access_token"]
    assert flow.client.post("/api/v1/auth/login", json={"email": flow.email, "password": OLD_PASSWORD}).status_code == 401
    assert flow.reset(sent[0]).status_code == 422


@pytest.mark.parametrize("failure", [
    aiosmtplib.errors.SMTPDataError(451, "temporary"),
    aiosmtplib.errors.SMTPConnectError("offline"),
    aiosmtplib.errors.SMTPServerDisconnected("disconnected"),
    aiosmtplib.errors.SMTPReadTimeoutError("timeout"),
    aiosmtplib.errors.SMTPConnectResponseError(421, "busy"),
    aiosmtplib.errors.SMTPRecipientsRefused([
        aiosmtplib.errors.SMTPRecipientRefused(450, "busy", "synthetic@um.edu.my"),
    ]),
], ids=["smtp-451", "connect", "disconnect", "read-timeout", "connect-421", "recipient-450"])
def test_exhausted_retries_return_503_and_persist_failure_after_rollback(flow, failure):
    flow.smtp.side_effect = failure
    response = flow.request()
    assert response.status_code == 503, response.text
    error = response.json()["error"]
    assert error["code"] == "external_service_unavailable"
    assert error["details"] == {"field": "email"}
    assert "Please try again" in error["message"]
    assert "reset_email_sent" not in response.text
    assert flow.smtp.await_count == 3
    assert flow.delay.await_args_list == [call(1), call(1)]
    state = flow.state()
    assert len(state.logs) == 1 and not state.logs[0].delivered
    assert state.logs[0].retry_count == 2 and state.logs[0].error_message
    assert state.tokens == []
    assert verify_password(OLD_PASSWORD, state.user.password_hash)
    assert flow.reset(flow.tokens_sent()[0]).status_code == 422


@pytest.mark.parametrize("failure", [
    aiosmtplib.errors.SMTPAuthenticationError(535, "credential-sentinel"),
    aiosmtplib.errors.SMTPDataError(550, "body-secret-sentinel"),
    aiosmtplib.errors.SMTPConnectResponseError(554, "permanent"),
    aiosmtplib.errors.SMTPRecipientsRefused([
        aiosmtplib.errors.SMTPRecipientRefused(550, "permanent", "synthetic@um.edu.my"),
    ]),
    aiosmtplib.errors.SMTPNotSupported("STARTTLS required"),
    ValueError("credential-sentinel"),
], ids=["auth-535", "data-550", "connect-554", "recipient-550", "unsupported-tls", "configuration"])
def test_permanent_errors_fail_without_retry_or_secret_disclosure(flow, failure, caplog):
    flow.smtp.side_effect = failure
    response = flow.request()
    assert response.status_code == 503, response.text
    flow.smtp.assert_awaited_once()
    flow.delay.assert_not_awaited()
    state = flow.state()
    assert len(state.logs) == 1 and not state.logs[0].delivered
    assert state.logs[0].retry_count == 0 and state.tokens == []
    captured = caplog.text + response.text + state.logs[0].error_message
    for secret in ("credential-sentinel", "body-secret-sentinel", flow.tokens_sent()[0], flow.email):
        assert secret not in captured


def test_whole_attempt_timeout_is_bounded_and_retryable(flow, monkeypatch):
    cancelled = []

    async def stall(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    flow.smtp.side_effect = stall
    monkeypatch.setattr(notifications, "DELIVERY_TIMEOUT_SECONDS", 0.02)
    response = flow.request()
    assert response.status_code == 503, response.text
    assert len(cancelled) == flow.smtp.await_count == 3
    state = flow.state()
    assert state.logs[0].retry_count == 2 and state.logs[0].error_message == "TimeoutError"
    assert state.tokens == []


def test_failed_request_can_be_submitted_again_after_mail_recovers(flow):
    flow.smtp.side_effect = aiosmtplib.errors.SMTPConnectError("offline")
    assert flow.request().status_code == 503
    failed_link = flow.tokens_sent()[0]
    flow.smtp.side_effect = None
    assert flow.request().status_code == 202
    new_link = flow.tokens_sent()[-1]
    state = flow.state()
    assert len(state.logs) == 2 and sum(log.delivered for log in state.logs) == 1
    assert len(state.tokens) == 1 and state.tokens[0].token_hash == hash_reset_token(new_link)
    assert flow.reset(failed_link).status_code == 422
    assert flow.reset(new_link).status_code == 204


def test_new_request_revokes_old_link_and_expired_link_cannot_reset_password(flow):
    assert flow.request().status_code == 202
    old = flow.tokens_sent()[0]
    assert flow.request().status_code == 202
    current = flow.tokens_sent()[-1]
    assert old != current
    assert flow.reset(old).status_code == 422
    assert len(flow.state().tokens) == 1

    async def expire():
        async with flow.sessions() as session:
            token = await session.scalar(select(PasswordResetToken).where(
                PasswordResetToken.token_hash == hash_reset_token(current),
            ))
            token.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await session.commit()
    asyncio.run(expire())
    response = flow.reset(current)
    assert response.status_code == 422 and "expired" in response.text
    assert verify_password(OLD_PASSWORD, flow.state().user.password_hash)


@pytest.mark.parametrize("payload,status", [
    ({"email": "unknown-mail-test@um.edu.my"}, 404),
    ({"email": "not-an-email"}, 422),
    ({}, 422),
])
def test_invalid_reset_request_does_not_send_or_issue_token(flow, payload, status):
    response = flow.client.post("/api/v1/auth/forgot-password", json=payload)
    assert response.status_code == status, response.text
    flow.smtp.assert_not_awaited()
    state = flow.state()
    assert state.logs == state.tokens == []


@pytest.mark.parametrize("extra", [
    {"confirm_password": "Mismatch1!"},
    {"new_password": "weakpass", "confirm_password": "weakpass"},
    {"token": "invalid-token-value"},
])
def test_invalid_reset_submission_preserves_password(flow, extra):
    assert flow.request().status_code == 202
    response = flow.reset(flow.tokens_sent()[0], **extra)
    assert response.status_code == 422, response.text
    state = flow.state()
    assert state.tokens[0].consumed_at is None
    assert verify_password(OLD_PASSWORD, state.user.password_hash)


@pytest.mark.parametrize("approve", [True, False], ids=["approved", "rejected"])
@pytest.mark.parametrize("recover", [True, False], ids=["retry-recovers", "retry-exhausted"])
def test_registration_outcome_uses_same_bounded_retry_and_retains_account_decision(flow, approve, recover):
    async def pending():
        async with flow.sessions() as session:
            user = await session.get(User, flow.user_id)
            user.status = AccountStatus.PENDING
            await session.commit()
    asyncio.run(pending())
    error = aiosmtplib.errors.SMTPDataError(451, "temporary")
    flow.smtp.side_effect = [error, ({}, "OK")] if recover else error
    response = flow.client.post(f"/api/v1/admin/registrations/{flow.user_id}", json={"approve": approve})
    assert response.status_code == 204, response.text
    state = flow.state()
    assert len(state.logs) == 1
    log = state.logs[0]
    assert log.delivered == recover and log.retry_count == (1 if recover else 2)
    assert log.kind == (NotificationKind.REGISTRATION_APPROVED if approve else NotificationKind.REGISTRATION_REJECTED)
    if approve:
        assert state.user.status == AccountStatus.ACTIVE
        assert log.recipient_user_id == flow.user_id
    else:
        assert state.user is None and log.recipient_user_id is None
    assert state.tokens == []


@pytest.mark.parametrize("wrapped", [False, True], ids=["direct", "wrapped-by-smtp"])
@pytest.mark.parametrize("failure", [
    ssl.SSLCertVerificationError("bad certificate"),
    socket.gaierror(socket.EAI_NONAME, "invalid host"),
])
def test_permanent_tls_and_dns_errors_do_not_retry(flow, wrapped, failure):
    if wrapped:
        wrapper = aiosmtplib.errors.SMTPConnectError("connection failed")
        wrapper.__cause__ = failure
        failure = wrapper
    flow.smtp.side_effect = failure
    assert flow.request().status_code == 503
    flow.smtp.assert_awaited_once()
    flow.delay.assert_not_awaited()
    assert flow.state().logs[0].retry_count == 0


@pytest.fixture
def local_smtp():
    """Minimal loopback SMTP peer, not an external mail destination."""
    state = SimpleNamespace(attempts=0, data_codes=[], messages=[])

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.connection.settimeout(2)
            self.wfile.write(b"220 localhost SMTP test\r\n")
            while line := self.rfile.readline():
                command = line.split(b" ", 1)[0].strip().upper()
                if command in (b"EHLO", b"HELO"):
                    self.wfile.write(b"250 localhost\r\n")
                elif command in (b"MAIL", b"RCPT", b"RSET"):
                    self.wfile.write(b"250 OK\r\n")
                elif command == b"DATA":
                    state.attempts += 1
                    code = state.data_codes.pop(0) if state.data_codes else 250
                    if code != 250:
                        self.wfile.write(f"{code} test refusal\r\n".encode())
                        continue
                    self.wfile.write(b"354 Send message\r\n")
                    lines = []
                    while (part := self.rfile.readline()) not in (b".\r\n", b""):
                        lines.append(part)
                    state.messages.append(b"".join(lines))
                    self.wfile.write(b"250 accepted\r\n")
                elif command == b"QUIT":
                    self.wfile.write(b"221 bye\r\n")
                    break
                else:
                    self.wfile.write(b"502 unsupported\r\n")

    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield SimpleNamespace(state=state, port=server.server_address[1])
        finally:
            server.shutdown()
            thread.join(timeout=2)


@pytest.mark.parametrize("codes,status,retries", [
    ([250], 202, 0),
    ([451, 250], 202, 1),
    ([550], 503, 0),
], ids=["accept", "temporary-then-accept", "permanent-rejection"])
def test_real_smtp_protocol_dispatch(flow, local_smtp, monkeypatch, codes, status, retries):
    settings = get_settings().model_copy(update={
        "smtp_host": "127.0.0.1", "smtp_port": local_smtp.port,
        "smtp_username": None, "smtp_password": None, "smtp_starttls": False,
        "smtp_from": "Synthetic sender <sender@example.invalid>",
    })
    monkeypatch.setattr(notifications, "get_settings", lambda: settings)
    monkeypatch.setattr(notifications.aiosmtplib, "send", flow.real_send)
    local_smtp.state.data_codes = list(codes)
    response = flow.request()
    assert response.status_code == status, response.text
    state = flow.state()
    assert len(state.logs) == 1 and state.logs[0].retry_count == retries
    assert state.logs[0].delivered == (status == 202)
    assert local_smtp.state.attempts == retries + 1
    assert flow.delay.await_args_list == [call(1)] * retries
    if status == 202:
        assert len(local_smtp.state.messages) == len(state.tokens) == 1
        message = BytesParser(policy=policy.default).parsebytes(local_smtp.state.messages[0])
        token = re.search(r"token=([\w-]+)", message.get_content()).group(1)
        assert state.tokens[0].token_hash == hash_reset_token(token)
        assert flow.reset(token).status_code == 204
    else:
        assert local_smtp.state.messages == state.tokens == []
