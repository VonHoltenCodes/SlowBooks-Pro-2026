"""An address that takes a payment goes only to a reader the link is open to.

Two addresses open a page that takes a customer's payment from whoever
holds them: Stripe's page for an invoice sent through Stripe Invoicing
(#1692), and the Pay Online link, which is the invoice's payment token.
Both are refused to a read-only and an accountant reader where they are
asked for by name (#822). They reached those readers another way: the audit
log kept the Stripe address with every other column of its row, the
accountant's package handed a read-only sign-in that same log as a file, and
every invoice answer carried the token.
"""

import io
import json
import zipfile
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.stripe_invoices import StripeInvoice
from app.services import company_file
from app.services.audit_redaction import REDACTED
from tests.stripe_double import make_key, stripe_fixture  # noqa: F401
from tests.test_stripe_invoicing_1692 import (  # noqa: F401
    customer,
    goods,
    invoice,
    labor,
    send,
)


@pytest.fixture
def sent(client, stripe, invoice):  # noqa: F811
    stripe.key = make_key()
    r = client.put("/api/settings", json={"stripe_invoicing_key": stripe.key})
    assert r.status_code == 200, r.text
    assert send(client, invoice)["state"] == "sent"
    return invoice


def token_client(client, role):
    r = client.post("/api/tokens", json={"label": f"t-{role}", "role": role})
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def _address(db_session, invoice):  # noqa: F811
    db_session.expire_all()
    row = db_session.query(StripeInvoice).filter_by(invoice_id=invoice["id"]).one()
    assert row.hosted_url and row.send_key
    return row


def test_the_audit_log_does_not_keep_stripes_payment_page(client, db_session, sent):
    row = _address(db_session, sent)
    written = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "stripe_invoices")
        .all()
    )
    assert written
    kept = json.dumps([[r.old_values, r.new_values] for r in written])
    assert row.hosted_url not in kept and row.send_key not in kept
    assert any((r.new_values or {}).get("hosted_url") == REDACTED for r in written)
    # the row is still in the log: that it was sent, by whom, and its number
    assert row.stripe_number in kept
    log = token_client(client, "accountant").get("/api/audit?limit=500")
    assert log.status_code == 200
    assert row.hosted_url not in log.text and row.send_key not in log.text


def test_a_row_written_before_this_is_redacted_when_it_is_read(
    client, db_session, sent
):
    row = _address(db_session, sent)
    db_session.add(
        AuditLog(
            table_name="stripe_invoices",
            record_id=row.id,
            action="UPDATE",
            old_values={"hosted_url": None},
            new_values={"hosted_url": row.hosted_url},
            changed_fields=["hosted_url"],
            source="api",
            username="admin",
        )
    )
    db_session.commit()
    log = client.get("/api/audit?table_name=stripe_invoices&limit=500")
    assert log.status_code == 200 and log.json()
    assert row.hosted_url not in log.text


def _package(c):
    # the offset the Reports page sends: with none, "to today" is read as a
    # UTC day, and in the evening west of Greenwich today's rows fall past it
    offset = -int(datetime.now().astimezone().utcoffset().total_seconds() // 60)
    r = c.get(f"/api/reports/accountants-package?tz_offset={offset}")
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return {name: z.read(name).decode("utf-8", "replace") for name in z.namelist()}


def test_a_read_only_package_has_no_audit_log(client, db_session, sent):
    row = _address(db_session, sent)
    reader = token_client(client, "readonly")
    assert reader.get("/api/audit").status_code == 403
    files = _package(reader)
    assert not [name for name in files if name.startswith("audit-log_")]
    assert "The audit log is not in this package" in json.dumps(files)
    assert row.hosted_url not in json.dumps(files)
    # the readers the audit log is open to still get it, without the address
    for role_client in (client, token_client(client, "accountant")):
        files = _package(role_client)
        log = [text for name, text in files.items() if name.startswith("audit-log_")]
        assert len(log) == 1 and "stripe" in log[0].lower()
        assert row.hosted_url not in json.dumps(files)


@pytest.mark.parametrize(
    ("role", "shown"),
    [("bookkeeper", True), ("accountant", False), ("readonly", False)],
)
def test_the_pay_link_token_goes_only_to_a_reader_the_link_is_open_to(
    client, invoice, role, shown  # noqa: F811
):
    token = client.get(f"/api/invoices/{invoice['id']}").json()["payment_token"]
    assert token and invoice["payment_token"] == token
    reader = token_client(client, role)
    link = reader.get(f"/api/payments/payment-link/{invoice['id']}")
    assert (link.status_code != 403) is shown
    one = reader.get(f"/api/invoices/{invoice['id']}")
    listed = reader.get("/api/invoices")
    assert one.status_code == 200 and listed.status_code == 200
    assert (one.json()["payment_token"] == token) is shown
    assert (token in listed.text) is shown
    # and the administrator's own next answer is not changed by theirs
    assert client.get(f"/api/invoices/{invoice['id']}").json()["payment_token"] == token


def test_the_pay_page_does_not_send_its_address_on(
    client, unauthed_client, invoice  # noqa: F811
):
    token = client.get(f"/api/invoices/{invoice['id']}").json()["payment_token"]
    page = unauthed_client.get(f"/pay/{token}")
    assert page.status_code == 200
    assert page.headers["referrer-policy"] == "no-referrer"


def test_an_accountants_copy_carries_neither_address(tmp_path):
    from app.services.accountants_copy import _strip_owner

    plain = tmp_path / "copy.db"
    page = "https://invoice.example/" + "p" * 24
    conn = company_file.connect_raw(plain, None)
    conn.execute(
        "CREATE TABLE settings (id INTEGER PRIMARY KEY, key TEXT UNIQUE, value TEXT)"
    )
    conn.execute(
        "CREATE TABLE invoices (id INTEGER PRIMARY KEY, invoice_number TEXT, "
        "payment_token TEXT)"
    )
    conn.execute(
        "CREATE TABLE stripe_invoices (id INTEGER PRIMARY KEY, invoice_id INTEGER, "
        "stripe_number TEXT, hosted_url TEXT, send_key TEXT)"
    )
    conn.execute(
        "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, table_name TEXT, "
        "record_id INTEGER, action TEXT, old_values TEXT, new_values TEXT)"
    )
    conn.execute("INSERT INTO invoices VALUES (1, '1001', ?)", ("t" * 36,))
    conn.execute(
        "INSERT INTO stripe_invoices VALUES (1, 1, 'ABCD-0001', ?, ?)",
        (page, "k" * 32),
    )
    conn.execute(
        "INSERT INTO audit_log VALUES (1, 'stripe_invoices', 1, 'UPDATE', ?, ?)",
        (
            json.dumps({"hosted_url": None}),
            json.dumps({"hosted_url": page, "stripe_number": "ABCD-0001"}),
        ),
    )
    conn.commit()
    conn.close()
    _strip_owner(
        plain,
        {
            "copy_id": "c" * 36,
            "token": "t" * 64,
            "dividing_date": "2026-03-31",
            "made_at": "2026-10-20T00:00:00+00:00",
            "company_name": "Harbor Light",
            "last_txn_id": 0,
        },
    )
    conn = company_file.connect_raw(plain, None)
    try:
        assert conn.execute("SELECT payment_token FROM invoices").fetchall() == [
            (None,)
        ]
        assert conn.execute(
            "SELECT hosted_url, send_key, stripe_number FROM stripe_invoices"
        ).fetchall() == [(None, "copy-1", "ABCD-0001")]
        log = conn.execute("SELECT new_values FROM audit_log").fetchone()[0]
    finally:
        conn.close()
    assert page not in log and json.loads(log)["stripe_number"] == "ABCD-0001"
