"""Outbound email safe mode (email_safe_mode_enabled / email_safe_mode_redirect_to).

When email_safe_mode_enabled is "true", every outbound email goes exclusively
to email_safe_mode_redirect_to with all CC, BCC, smtp_always_cc, and
smtp_always_bcc recipients stripped, a subject prefix showing the original
recipient, and a banner in the HTML body. If Safe Mode is enabled without a
valid redirect address, sends fail closed and are logged.
"""

import smtplib
import ssl
from email import message_from_string

import pytest

from app.models.email_log import EmailLog
from app.services.email_service import send_email
from app.services.settings_service import set_setting


@pytest.fixture
def smtp(monkeypatch, db_session):
    """SMTP configured and faked: returns the list of (envelope, message)."""
    sent = []

    class FakeSMTP:
        def __init__(self, *a, **k):
            pass

        def ehlo_or_helo_if_needed(self):
            pass

        def has_extn(self, name):
            return name == "starttls"

        def starttls(self, context=None):
            assert context.verify_mode == ssl.CERT_REQUIRED

        def ehlo(self):
            pass

        def login(self, *a):
            pass

        def sendmail(self, _from, to, message):
            sent.append((list(to), message_from_string(message)))

        def quit(self):
            pass

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    set_setting(db_session, "smtp_host", "mail.example.com")
    set_setting(db_session, "smtp_from_email", "books@example.com")
    db_session.commit()
    return sent


def _set(db, key, value):
    set_setting(db, key, value)
    db.commit()


def test_safe_mode_redirects_and_strips_all_copies(db_session, smtp):
    _set(db_session, "email_safe_mode_enabled", "true")
    _set(db_session, "email_safe_mode_redirect_to", "qa-inbox@example.com")
    _set(db_session, "smtp_always_cc", "always-cc@example.com")
    _set(db_session, "smtp_always_bcc", "always-bcc@example.com")

    ok = send_email(
        db=db_session,
        to_email="live-customer@example.com",
        subject="Invoice 1042",
        html_body="<p>Amount due</p>",
        cc=["cc-person@example.com"],
        bcc=["bcc-person@example.com"],
        entity_type="invoice",
        entity_id=42,
    )
    assert ok is True
    assert len(smtp) == 1
    envelope, msg = smtp[0]

    # Only the redirect address appears in the SMTP envelope.
    assert envelope == ["qa-inbox@example.com"]
    assert msg["To"] == "qa-inbox@example.com"
    assert msg["Cc"] is None
    assert msg["Bcc"] is None
    assert msg["Subject"] == "[SAFE MODE -> live-customer@example.com] Invoice 1042"

    # Body includes the Safe Mode banner with original recipients.
    body = msg.get_payload(0).get_payload(decode=True).decode("utf-8")
    assert "SlowBooks Pro Safe Mode" in body
    assert "live-customer@example.com" in body
    assert "cc-person@example.com" in body
    assert "bcc-person@example.com" in body


def test_safe_mode_fails_closed_without_valid_redirect(db_session, smtp):
    _set(db_session, "email_safe_mode_enabled", "true")
    _set(db_session, "email_safe_mode_redirect_to", "")

    ok = send_email(
        db=db_session,
        to_email="live-customer@example.com",
        subject="Overdue Reminder",
        html_body="<p>Reminder</p>",
        entity_type="invoice",
        entity_id=7,
    )
    assert ok is False
    assert smtp == []
    log = db_session.query(EmailLog).order_by(EmailLog.id.desc()).first()
    assert log is not None
    assert log.status == "failed"
    assert "safe mode" in (log.error_message or "").lower()

    # Invalid address also fails closed.
    _set(db_session, "email_safe_mode_redirect_to", "not-an-email")
    ok2 = send_email(
        db=db_session,
        to_email="live-customer@example.com",
        subject="Overdue Reminder",
        html_body="<p>Reminder</p>",
        entity_type="invoice",
        entity_id=8,
    )
    assert ok2 is False
    assert smtp == []


def test_safe_mode_off_delivers_normally(db_session, smtp):
    _set(db_session, "email_safe_mode_enabled", "false")
    _set(db_session, "email_safe_mode_redirect_to", "qa-inbox@example.com")

    ok = send_email(
        db=db_session,
        to_email="live-customer@example.com",
        subject="Invoice 1043",
        html_body="<p>Hello</p>",
        cc=["cc-person@example.com"],
        entity_type="invoice",
        entity_id=43,
    )
    assert ok is True
    assert len(smtp) == 1
    envelope, msg = smtp[0]
    assert set(envelope) == {"live-customer@example.com", "cc-person@example.com"}
    assert msg["Subject"] == "Invoice 1043"


def test_settings_api_validates_email_safe_mode_enum(client):
    r = client.put(
        "/api/settings",
        json={
            "email_safe_mode_enabled": "true",
            "email_safe_mode_redirect_to": "qa-inbox@example.com",
        },
    )
    assert r.status_code == 200, r.text
    s = client.get("/api/settings").json()
    assert s["email_safe_mode_enabled"] == "true"
    assert s["email_safe_mode_redirect_to"] == "qa-inbox@example.com"

    bad = client.put(
        "/api/settings",
        json={"email_safe_mode_enabled": "sometimes"},
    )
    assert bad.status_code == 422, bad.text
    assert "email_safe_mode_enabled" in bad.json()["detail"]
