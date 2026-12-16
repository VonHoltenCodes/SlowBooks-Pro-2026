"""Sending mail with a Google or Microsoft sign-in over XOAUTH2.

The SMTP conversation runs against the local stub from
tests/test_smtp_tls_verify.py: EHLO, STARTTLS with a verified throwaway
certificate, then AUTH XOAUTH2 with the cached access token — never a
password. What the server answers to AUTH decides what the operator
reads: Authenticated SMTP off at the tenant, a plain credential refusal,
or a sign-in that expired before the connection was even made.
"""

import base64
import secrets
import time

import httpx
import pytest

import app.database
import tests.test_smtp_tls_verify as tls_stub
from app.models.email_log import EmailLog
from app.services import email_errors, email_oauth
from app.services.email_service import send_email
from app.services.settings_service import set_setting
from tests.test_email_oauth import (
    ACCESS_TOKEN,
    GOOGLE_CLIENT_ID,
    MS_CLIENT_ID,
    REFRESH_TOKEN,
)
from tests.test_smtp_tls_verify import StubSMTP, _configure

pki = tls_stub.pki
trust_ca = tls_stub.trust_ca


@pytest.fixture(autouse=True)
def stub_host_allowed(monkeypatch):
    """The local stub server stands in for both providers' servers."""
    monkeypatch.setattr(
        email_oauth,
        "ALLOWED_SMTP_HOSTS",
        {
            provider: hosts | {tls_stub.HOST.lower()}
            for provider, hosts in email_oauth.ALLOWED_SMTP_HOSTS.items()
        },
    )


# Captured before any monkeypatch of httpx.Client, so the fake below always
# builds a real client with a mock transport.
REAL_CLIENT = httpx.Client


def company_key():
    return app.database.served_company() or app.database.started_company_file() or ""


def oauth_configure(db, port, provider):
    """SMTP settings for a Google or Microsoft sign-in, with the access
    token already cached so the send makes no HTTP call."""
    _configure(db, port, "")
    set_setting(db, "email_auth", provider)
    set_setting(db, "email_oauth_refresh_token", REFRESH_TOKEN)
    set_setting(db, "email_oauth_account", "books@example.test")
    client_id = GOOGLE_CLIENT_ID if provider == "google" else MS_CLIENT_ID
    set_setting(db, "email_oauth_client_id", client_id)
    db.commit()
    email_oauth._cache[(company_key(), "books@example.test")] = (
        ACCESS_TOKEN,
        time.time() + 3600,
    )


def last_log_row(db):
    return db.query(EmailLog).order_by(EmailLog.id.desc()).first()


def test_a_google_send_signs_in_with_xoauth2(db_session, pki, trust_ca):
    stub = StubSMTP(*pki["trusted"])
    try:
        oauth_configure(db_session, stub.port, "google")
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert ok
    row = last_log_row(db_session)
    assert row.status == "sent"
    verbs = [c.split(" ", 1)[0].upper() for c in stub.commands]
    assert verbs[:4] == ["EHLO", "STARTTLS", "EHLO", "AUTH"]
    auth_line = next(c for c in stub.commands if c.upper().startswith("AUTH "))
    expected = base64.b64encode(
        email_oauth.xoauth2_string("books@example.test", ACCESS_TOKEN).encode("ascii")
    ).decode("ascii")
    assert expected in auth_line
    assert REFRESH_TOKEN not in stub.raw.decode(errors="replace")


def test_a_changed_mail_server_never_gets_the_token(
    db_session, pki, trust_ca, monkeypatch
):
    stub = StubSMTP(*pki["trusted"])
    try:
        monkeypatch.setattr(
            email_oauth,
            "ALLOWED_SMTP_HOSTS",
            {"google": frozenset({"smtp.gmail.com"})},
        )
        oauth_configure(db_session, stub.port, "google")
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert not ok
    assert not stub.commands
    row = last_log_row(db_session)
    assert row.status != "sent"
    sentence = email_errors.failure_sentence(row.error_message)
    assert "own mail server" in sentence


def test_a_microsoft_token_never_goes_to_a_google_server(
    db_session, pki, trust_ca, monkeypatch
):
    # the stub's host counts as Google's server only: a Microsoft sign-in
    # must not send its token there
    stub = StubSMTP(*pki["trusted"])
    try:
        monkeypatch.setattr(
            email_oauth,
            "ALLOWED_SMTP_HOSTS",
            {
                "google": frozenset({tls_stub.HOST.lower()}),
                "microsoft": frozenset({"smtp.office365.com"}),
            },
        )
        oauth_configure(db_session, stub.port, "microsoft")
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert not ok
    assert not stub.commands
    sentence = email_errors.failure_sentence(last_log_row(db_session).error_message)
    assert "own mail server" in sentence


def test_a_google_token_never_goes_to_a_microsoft_server(
    db_session, pki, trust_ca, monkeypatch
):
    stub = StubSMTP(*pki["trusted"])
    try:
        monkeypatch.setattr(
            email_oauth,
            "ALLOWED_SMTP_HOSTS",
            {
                "google": frozenset({"smtp.gmail.com"}),
                "microsoft": frozenset({tls_stub.HOST.lower()}),
            },
        )
        oauth_configure(db_session, stub.port, "google")
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert not ok
    assert not stub.commands
    sentence = email_errors.failure_sentence(last_log_row(db_session).error_message)
    assert "own mail server" in sentence


def test_a_google_send_never_injects_a_header_from_the_settings(
    db_session, pki, trust_ca
):
    stub = StubSMTP(*pki["trusted"])
    try:
        oauth_configure(db_session, stub.port, "google")
        set_setting(db_session, "smtp_from_name", "Books\r\nBcc: evil@example.test")
        set_setting(db_session, "smtp_from_email", "books@example.test\r\nX-Evil: 1")
        db_session.commit()
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert ok
    assert b"\r\nBcc: evil" not in stub.raw
    assert b"X-Evil: 1\r\n" not in stub.raw.split(b"\r\n\r\n")[0]


def test_authenticated_smtp_off_reads_as_a_plain_sentence(db_session, pki, trust_ca):
    stub = StubSMTP(
        *pki["trusted"],
        auth_reply=(
            "535 5.7.139 Authentication unsuccessful, SmtpClientAuthentication "
            "is disabled for the Tenant."
        ),
    )
    try:
        oauth_configure(db_session, stub.port, "microsoft")
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert not ok
    row = last_log_row(db_session)
    assert row.status == "failed"
    sentence = email_errors.failure_sentence(row.error_message)
    assert "Authenticated SMTP" in sentence
    assert (company_key(), "books@example.test") not in email_oauth._cache


def test_a_plain_credential_refusal_says_so(db_session, pki, trust_ca):
    stub = StubSMTP(*pki["trusted"], auth_reply="535 5.7.8 Bad credentials")
    try:
        oauth_configure(db_session, stub.port, "google")
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert not ok
    row = last_log_row(db_session)
    assert row.status == "failed"
    sentence = email_errors.failure_sentence(row.error_message)
    assert "did not accept the saved sign-in" in sentence


def test_an_expired_sign_in_fails_before_connecting(
    db_session, pki, trust_ca, monkeypatch
):
    stub = StubSMTP(*pki["trusted"])
    try:
        oauth_configure(db_session, stub.port, "google")
        email_oauth.forget()

        def handler(request):
            return httpx.Response(400, json={"error": "invalid_grant"})

        monkeypatch.setattr(
            email_oauth.httpx,
            "Client",
            lambda *a, **kw: REAL_CLIENT(transport=httpx.MockTransport(handler)),
        )
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert not ok
    assert not stub.accepted.is_set()
    row = last_log_row(db_session)
    assert row.status == "failed"
    sentence = email_errors.failure_sentence(row.error_message)
    assert "expired" in sentence


def test_a_password_send_still_signs_in_with_a_password(db_session, pki, trust_ca):
    stub = StubSMTP(*pki["trusted"])
    try:
        _configure(db_session, stub.port, secrets.token_urlsafe(12))
        set_setting(db_session, "email_auth", "password")
        db_session.commit()
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert ok
    assert not any("XOAUTH2" in c.upper() for c in stub.commands)
    assert last_log_row(db_session).status == "sent"


def test_a_signed_in_send_with_an_empty_from_goes_as_the_account(
    db_session, pki, trust_ca
):
    # a Save that posted an empty From Email box after a sign-in must not
    # stop every send: the signed-in mailbox is the sender
    stub = StubSMTP(*pki["trusted"])
    try:
        oauth_configure(db_session, stub.port, "microsoft")
        set_setting(db_session, "smtp_from_email", "")
        db_session.commit()
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert ok
    assert last_log_row(db_session).status == "sent"
    mail_from = next(c for c in stub.commands if c.upper().startswith("MAIL FROM"))
    assert "books@example.test" in mail_from
    assert "From: SlowBooks Pro <books@example.test>" in stub.raw.decode(
        errors="replace"
    )


def test_a_password_send_with_an_empty_from_still_needs_one(db_session, pki, trust_ca):
    stub = StubSMTP(*pki["trusted"])
    try:
        _configure(db_session, stub.port, secrets.token_urlsafe(12))
        set_setting(db_session, "email_auth", "password")
        set_setting(db_session, "smtp_from_email", "")
        db_session.commit()
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert not ok
    assert not stub.commands
    assert last_log_row(db_session).status == "failed"
