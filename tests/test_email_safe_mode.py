"""Test mode for outgoing email (#1556): settings email_safe_mode_enabled and
email_safe_mode_redirect_to.

While it is on, every email goes to the one test address with every Cc,
Bcc, Always CC and Always BCC stripped; the subject and the top of the
message say who it was for. On with no usable address, nothing is sent and
the send is logged as failed; a Save that would leave it so is refused.
Only an administrator changes it. No real mail server is reached: smtplib
is faked, or the local stub of tests/test_smtp_tls_verify.py answers.
"""

import smtplib
import ssl
from datetime import date, timedelta
from email import message_from_string

import pytest
from fastapi.testclient import TestClient

import tests.test_smtp_tls_verify as tls_stub
from app.main import app
from app.models.contacts import Customer
from app.models.email_log import EmailLog
from app.models.invoices import Invoice, InvoiceStatus
from app.services import collections as collections_svc
from app.services import email_errors, email_oauth
from app.services.email_service import send_email
from app.services.settings_service import get_setting_raw, set_setting
from tests.test_email_oauth_smtp import oauth_configure
from tests.test_smtp_tls_verify import StubSMTP

pki = tls_stub.pki
trust_ca = tls_stub.trust_ca

TEST_INBOX = "qa-inbox@example.com"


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


def _test_mode(db, address=TEST_INBOX):
    _set(db, "email_safe_mode_enabled", "true")
    _set(db, "email_safe_mode_redirect_to", address)


def _html(msg):
    parts = [p for p in msg.walk() if p.get_content_type() == "text/html"]
    assert len(parts) == 1
    return parts[0].get_payload(decode=True).decode("utf-8")


def _last_log(db):
    db.expire_all()
    return db.query(EmailLog).order_by(EmailLog.id.desc()).first()


# ---- the send ----


def test_safe_mode_redirects_and_strips_all_copies(db_session, smtp):
    _test_mode(db_session)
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

    # Only the test address appears in the SMTP envelope.
    assert envelope == [TEST_INBOX]
    assert msg["To"] == TEST_INBOX
    assert msg["Cc"] is None
    assert msg["Bcc"] is None
    assert msg["Subject"] == "[Test mode, for live-customer@example.com] Invoice 1042"

    # The top of the message names who it was for and where it went.
    body = _html(msg)
    assert "SlowBooks Pro test mode" in body
    assert "live-customer@example.com" in body
    assert "cc-person@example.com" in body
    assert "bcc-person@example.com" in body
    assert f"sent to {TEST_INBOX} instead" in body


def test_the_log_row_says_where_it_went_and_who_it_was_for(db_session, smtp):
    _test_mode(db_session)
    send_email(
        db=db_session,
        to_email="live-customer@example.com",
        subject="Invoice 1042",
        html_body="<p>Amount due</p>",
        cc="cc-person@example.com",
        entity_type="invoice",
        entity_id=42,
    )
    row = _last_log(db_session)
    assert row.status == "sent"
    # where it went, in the To column the log shows
    assert row.recipient == TEST_INBOX
    # nobody was copied
    assert row.cc is None and row.bcc is None
    # who it was for, in the subject the log shows
    assert row.subject == "[Test mode, for live-customer@example.com] Invoice 1042"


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
    log = _last_log(db_session)
    assert log is not None
    assert log.status == "failed"
    assert log.recipient == "live-customer@example.com"
    # the sentence every reader of the log is given says why
    reading = email_errors.FailureReader(db_session).read(log, admin=False)
    assert reading.sentence.startswith("Test mode is on with no test address")

    # An invalid address (stored before Save checked it) also fails closed.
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
    _set(db_session, "email_safe_mode_redirect_to", TEST_INBOX)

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
    assert "test mode" not in _html(msg)


def test_the_note_goes_inside_the_body_of_a_whole_document(db_session, smtp):
    """The invoice email passes a whole HTML document: the note goes just
    inside <body>, never in front of <!DOCTYPE> or <html>; the attachment
    still goes with it, and the message has no other text part."""
    _test_mode(db_session)
    doc = (
        '<!DOCTYPE html>\n<html lang="en"><head><title>Invoice</title></head>'
        '<body class="x">\n<p>Please find attached</p></body></html>'
    )
    ok = send_email(
        db=db_session,
        to_email="live-customer@example.com",
        subject="Invoice 1044",
        html_body=doc,
        attachment_bytes=b"%PDF-1.4 test",
        attachment_name="Invoice_1044.pdf",
    )
    assert ok
    _, msg = smtp[0]
    body = _html(msg)
    assert body.startswith("<!DOCTYPE html>")
    head, _, rest = body.partition('<body class="x">')
    assert "test mode" not in head
    assert rest.lstrip().startswith("<div")
    assert "SlowBooks Pro test mode" in rest.split("<p>Please find attached")[0]
    names = [p.get_filename() for p in msg.walk() if p.get_filename()]
    assert names == ["Invoice_1044.pdf"]
    kinds = [p.get_content_type() for p in msg.walk() if not p.is_multipart()]
    assert kinds == ["text/html", "application/pdf"]


def test_the_subject_prefix_is_one_safe_line(db_session, smtp):
    _test_mode(db_session)
    # what a caller might hand over: a CR/LF trying to add a header, and an
    # address far longer than any real one
    long_local = "x" * 400
    send_email(
        db=db_session,
        to_email="live-customer@example.com\r\nBcc: someone@example.com",
        subject="Invoice\r\n1045",
        html_body="<p>x</p>",
    )
    send_email(
        db=db_session,
        to_email=f"{long_local}@example.com",
        subject="Invoice 1046 " + "y" * 600,
        html_body="<p>x</p>",
    )
    first, second = smtp[0][1], smtp[1][1]
    for msg in (first, second):
        assert "\r" not in msg["Subject"] and "\n" not in msg["Subject"]
        assert msg["Bcc"] is None
        assert msg["Subject"].isascii()
        assert len(msg["Subject"]) <= 500
    assert smtp[0][0] == [TEST_INBOX]
    assert first["Subject"].startswith("[Test mode, for live-customer@example.com")
    # the address in it is cut to the longest an address can be
    assert len(second["Subject"].split("]")[0]) <= 254 + len("[Test mode, for ")
    assert len(_last_log(db_session).subject) <= 500


def test_a_google_sign_in_send_goes_to_the_test_address(
    db_session, pki, trust_ca, monkeypatch
):
    """A Google or Microsoft sign-in sends through the same send_email: the
    test address is the only one the mail server is given."""
    monkeypatch.setattr(
        email_oauth,
        "ALLOWED_SMTP_HOSTS",
        {
            provider: hosts | {tls_stub.HOST.lower()}
            for provider, hosts in email_oauth.ALLOWED_SMTP_HOSTS.items()
        },
    )
    stub = StubSMTP(*pki["trusted"])
    try:
        oauth_configure(db_session, stub.port, "google")
        _test_mode(db_session)
        ok = send_email(
            db_session,
            to_email="live-customer@example.com",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
            cc="cc-person@example.com",
        )
    finally:
        stub.close()
    assert ok
    rcpts = [c for c in stub.commands if c.upper().startswith("RCPT")]
    assert [c.upper() for c in rcpts] == [f"RCPT TO:<{TEST_INBOX.upper()}>"]
    assert any(c.upper().startswith("AUTH XOAUTH2") for c in stub.commands)


# ---- the answers to a send ----


def test_send_test_email_says_where_it_went(client, monkeypatch, smtp):
    r = client.put(
        "/api/settings",
        json={
            "smtp_host": "mail.example.com",
            "smtp_from_email": "books@example.com",
            "email_safe_mode_enabled": "true",
            "email_safe_mode_redirect_to": TEST_INBOX,
        },
    )
    assert r.status_code == 200, r.text
    r = client.post("/api/settings/test-email")
    assert r.status_code == 200, r.text
    answer = r.json()
    assert answer["test_address"] == TEST_INBOX
    assert answer["note"] == (
        f"Test mode is on: it went to {TEST_INBOX}, not to the recipient."
    )
    assert smtp[-1][0] == [TEST_INBOX]


def test_an_answer_says_nothing_of_test_mode_while_it_is_off(client, smtp):
    client.put(
        "/api/settings",
        json={"smtp_host": "mail.example.com", "smtp_from_email": "books@example.com"},
    )
    answer = client.post("/api/settings/test-email").json()
    assert "test_address" not in answer and "note" not in answer


def test_automatic_reminders_go_to_the_test_address(
    client, db_session, monkeypatch, smtp
):
    """The once-a-day reminder run sends through send_email like every
    other send: while test mode is on, the customer is not emailed."""
    monkeypatch.setattr(
        collections_svc, "generate_invoice_pdf", lambda *a, **k: b"%PDF"
    )
    collections_svc.seed_default_rules(db_session)
    cust = Customer(name="Test Co", email="live-customer@example.com", is_active=True)
    db_session.add(cust)
    db_session.commit()
    inv = Invoice(
        invoice_number="SM-0001",
        customer_id=cust.id,
        status=InvoiceStatus.SENT,
        date=date.today() - timedelta(days=60),
        due_date=date.today() - timedelta(days=5),
        total=100,
        balance_due=100,
    )
    db_session.add(inv)
    db_session.commit()
    r = client.put(
        "/api/settings",
        json={
            "invoice_reminders_auto": "true",
            "email_safe_mode_enabled": "true",
            "email_safe_mode_redirect_to": TEST_INBOX,
        },
    )
    assert r.status_code == 200, r.text

    res = client.post("/api/collections/reminders/run-if-due").json()
    assert res["ran"] is True and res["sent"] == 1
    assert res["test_address"] == TEST_INBOX
    assert res["test_mode_note"] == (
        f"Test mode is on: these emails went to {TEST_INBOX}, not to the " "recipients."
    )
    assert [envelope for envelope, _ in smtp] == [[TEST_INBOX]]
    assert smtp[0][1]["Subject"].startswith(
        "[Test mode, for live-customer@example.com] "
    )
    row = _last_log(db_session)
    assert row.entity_type == "reminder" and row.recipient == TEST_INBOX


# ---- the setting ----


def test_settings_api_validates_email_safe_mode_enum(client):
    r = client.put(
        "/api/settings",
        json={
            "email_safe_mode_enabled": "true",
            "email_safe_mode_redirect_to": TEST_INBOX,
        },
    )
    assert r.status_code == 200, r.text
    s = client.get("/api/settings").json()
    assert s["email_safe_mode_enabled"] == "true"
    assert s["email_safe_mode_redirect_to"] == TEST_INBOX

    bad = client.put(
        "/api/settings",
        json={"email_safe_mode_enabled": "sometimes"},
    )
    assert bad.status_code == 422, bad.text
    assert "email_safe_mode_enabled" in bad.json()["detail"]


def test_turning_it_on_needs_a_test_address(client, db_session):
    for address in ("", "   "):
        r = client.put(
            "/api/settings",
            json={
                "email_safe_mode_enabled": "true",
                "email_safe_mode_redirect_to": address,
            },
        )
        assert r.status_code == 422, r.text
        assert r.json()["detail"].startswith("Test address: ")
        assert r.json()["detail"].endswith("Nothing was saved.")
    # on, saying nothing of the address, while none is saved
    r = client.put("/api/settings", json={"email_safe_mode_enabled": "true"})
    assert r.status_code == 422 and "Test address" in r.json()["detail"]
    db_session.expire_all()
    assert get_setting_raw(db_session, "email_safe_mode_enabled") != "true"


@pytest.mark.parametrize(
    "typed",
    ["not-an-email", "a@example.com, b@example.com", "qa inbox@example.com"],
)
def test_a_test_address_that_is_not_one_address_is_refused(client, typed):
    r = client.put(
        "/api/settings",
        json={"email_safe_mode_enabled": "true", "email_safe_mode_redirect_to": typed},
    )
    assert r.status_code == 422, r.text
    assert r.json()["detail"].startswith("Test address")


def test_a_test_address_is_stored_bare_and_may_be_cleared_once_off(client):
    r = client.put(
        "/api/settings",
        json={
            "email_safe_mode_enabled": "true",
            "email_safe_mode_redirect_to": f"  QA Inbox <{TEST_INBOX}> ",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["email_safe_mode_redirect_to"] == TEST_INBOX
    # clearing the address while it is still on is refused
    r = client.put("/api/settings", json={"email_safe_mode_redirect_to": ""})
    assert r.status_code == 422
    # off first, then the address may go
    r = client.put(
        "/api/settings",
        json={"email_safe_mode_enabled": "false", "email_safe_mode_redirect_to": ""},
    )
    assert r.status_code == 200, r.text


def _mint(client, label, role):
    r = client.post("/api/tokens", json={"label": label, "role": role})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def _bearer(token):
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {token}"
    return c


def test_only_an_administrator_changes_it(client, db_session):
    """It sends every email of the company to one address: an
    administrator's, as the mail server settings are."""
    keeper = _bearer(_mint(client, "keeper-bot", "bookkeeper"))
    reader = _bearer(_mint(client, "read-bot", "readonly"))
    change = {
        "email_safe_mode_enabled": "true",
        "email_safe_mode_redirect_to": "elsewhere@example.com",
    }
    for key, value in change.items():
        assert keeper.put("/api/settings", json={key: value}).status_code == 403
        assert reader.put("/api/settings", json={key: value}).status_code == 403
    db_session.expire_all()
    assert get_setting_raw(db_session, "email_safe_mode_enabled") != "true"
    assert not get_setting_raw(db_session, "email_safe_mode_redirect_to")
    # every role reads it, so a send dialog can say where the mail will go
    assert keeper.get("/api/settings").json()["email_safe_mode_enabled"] == "false"
    # an administrator may
    assert client.put("/api/settings", json=change).status_code == 200
