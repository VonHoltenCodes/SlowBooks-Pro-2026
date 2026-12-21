"""A vendor's contacts carry the Receives flags a customer's do (#1231,
2.33.1), under the same rules: a contact that receives a document needs an
email address, one the sender keeps whole, in the customer contact's
wording; and a flag change is in the audit log and the vendor's Activity.

A purchase order can be emailed to its vendor, by the estimate's path. The
same shared code decides the To and CC (services/contacts.py): the vendor's
own email is the To address and its active contacts that receive invoices
and estimates are copied; a vendor with no email of its own is written to
at the first of them.
"""

from pathlib import Path

import pytest

from app.main import app
from app.models.audit import AuditLog

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"


def _ok(r, code=(200, 201)):
    assert r.status_code in ((code,) if isinstance(code, int) else code), r.text
    return r.json()


def _vendor(client, name="Ridge Lumber", email="orders@ridge.test"):
    return _ok(client.post("/api/vendors", json={"name": name, "email": email}))


def _contact(client, vendor, **body):
    body.setdefault("first_name", "Pat")
    return _ok(client.post(f"/api/vendors/{vendor['id']}/contacts", json=body))


def _po(client, vendor):
    return _ok(
        client.post(
            "/api/purchase-orders",
            json={
                "vendor_id": vendor["id"],
                "date": "2026-06-01",
                "lines": [{"description": "Studs", "quantity": 10, "rate": 5}],
            },
        )
    )


def _flagged(client, vendor):
    for name in ("Blake", "Casey"):
        _contact(
            client,
            vendor,
            first_name=name,
            email=f"{name.lower()}@ridge.test",
            receives_invoices=True,
        )


@pytest.fixture
def outbox(monkeypatch, client):
    """A mail server that records each send; the PDF is not under test."""
    import app.services.email_service as es
    import app.services.pdf_service as pdf

    sent = []

    def fake_send(db, to_email, subject, html_body, **kw):
        sent.append(
            {
                "to": to_email,
                "cc": kw.get("cc"),
                "type": kw.get("entity_type"),
                "subject": subject,
                "attachment": kw.get("attachment_name"),
            }
        )
        return True

    monkeypatch.setattr(es, "send_email", fake_send)
    monkeypatch.setattr(pdf, "render_pdf", lambda *a, **k: b"%PDF-")
    client.put("/api/settings", json={"smtp_host": "smtp.example.com"})
    return sent


# ── the boxes on a vendor's contact ──────────────────────────────────────


def test_receiving_needs_an_email_the_sender_keeps_whole(client):
    """The customer contact's rules and wording, word for word."""
    vend = _vendor(client)
    r = client.post(
        f"/api/vendors/{vend['id']}/contacts",
        json={"first_name": "Sam", "receives_invoices": True},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == (
        "A contact needs an email address to receive documents. Add the "
        "email address, or clear the boxes under Receives."
    )
    r = client.post(
        f"/api/vendors/{vend['id']}/contacts",
        json={"first_name": "Sam", "email": "sam,desk@ridge.test"},
    )
    assert r.status_code == 422
    assert "not an email address a document can be sent to" in r.json()["detail"]


def test_a_vendor_contact_flag_change_is_audited(client, db_session):
    vend = _vendor(client)
    rep = _contact(client, vend, email="lee@ridge.test")
    client.put(
        f"/api/vendors/{vend['id']}/contacts/{rep['id']}",
        json={"receives_invoices": True},
    )
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "contacts", AuditLog.record_id == rep["id"])
        .order_by(AuditLog.id)
        .all()
    )
    changed = [
        sorted(f for f in (r.changed_fields or []) if f != "updated_at")
        for r in rows
        if r.action == "UPDATE"
    ]
    assert ["receives_invoices"] in changed
    assert all(r.username for r in rows)
    # and the vendor's Activity names it as a contact change
    feed = _ok(client.get(f"/api/activity?type=vendor&id={vend['id']}&tz_offset=0"))
    assert "Contact Pat changed by Operator." in [e["text"] for e in feed["events"]]


# ── who a purchase order goes to ─────────────────────────────────────────


def test_send_to_answers_for_a_vendor_as_for_a_customer(client):
    vend = _vendor(client)
    _flagged(client, vend)
    _contact(client, vend, first_name="Drew", email="drew@ridge.test")
    # the statement and reminder boxes do not choose a purchase order's copies
    _contact(
        client,
        vend,
        first_name="Erin",
        email="erin@ridge.test",
        receives_statements=True,
        receives_reminders=True,
    )
    got = _ok(client.get(f"/api/vendors/{vend['id']}/send-to?document=purchase_order"))
    assert got == {
        "to": "orders@ridge.test",
        "cc": ["blake@ridge.test", "casey@ridge.test"],
    }
    # a vendor is sent purchase orders only
    r = client.get(f"/api/vendors/{vend['id']}/send-to?document=invoice")
    assert r.status_code == 422
    bare = _vendor(client, "Pine Supply", email=None)
    _flagged(client, bare)
    got = _ok(client.get(f"/api/vendors/{bare['id']}/send-to?document=purchase_order"))
    assert got == {"to": "blake@ridge.test", "cc": ["casey@ridge.test"]}


def test_a_purchase_order_emailed_copies_the_contacts_that_receive_it(client, outbox):
    vend = _vendor(client)
    _flagged(client, vend)
    # not flagged, and flagged but inactive: neither is copied
    _contact(client, vend, first_name="Drew", email="drew@ridge.test")
    gone = _contact(
        client,
        vend,
        first_name="Erin",
        email="erin@ridge.test",
        receives_invoices=True,
    )
    client.delete(f"/api/vendors/{vend['id']}/contacts/{gone['id']}")
    po = _po(client, vend)
    _ok(client.post(f"/api/purchase-orders/{po['id']}/email", json={}))
    assert outbox[-1]["to"] == "orders@ridge.test"
    assert outbox[-1]["cc"] == ["blake@ridge.test", "casey@ridge.test"]
    assert outbox[-1]["type"] == "purchase_order"
    assert outbox[-1]["subject"].startswith(f"Purchase Order #{po['po_number']}")
    assert outbox[-1]["attachment"] == f"PurchaseOrder_{po['po_number']}.pdf"
    # a CC the request names is taken at its word, an empty one too
    client.post(f"/api/purchase-orders/{po['id']}/email", json={"cc": None})
    assert outbox[-1]["cc"] is None
    # a typed recipient that is one of the contacts is not copied as well
    client.post(
        f"/api/purchase-orders/{po['id']}/email",
        json={"recipient": "Blake@ridge.test"},
    )
    assert outbox[-1]["to"] == "Blake@ridge.test"
    assert outbox[-1]["cc"] == ["casey@ridge.test"]


def test_a_vendor_with_no_email_is_sent_to_its_first_flagged_contact(client, outbox):
    vend = _vendor(client, email=None)
    po = _po(client, vend)
    r = client.post(f"/api/purchase-orders/{po['id']}/email", json={})
    assert r.status_code == 400
    assert "no email address to send to" in r.json()["detail"]
    _flagged(client, vend)
    _ok(client.post(f"/api/purchase-orders/{po['id']}/email", json={}))
    assert (outbox[-1]["to"], outbox[-1]["cc"]) == (
        "blake@ridge.test",
        ["casey@ridge.test"],
    )


def test_a_purchase_order_send_that_fails_says_so(client, monkeypatch):
    import app.services.email_service as es
    import app.services.pdf_service as pdf

    monkeypatch.setattr(es, "send_email", lambda *a, **k: False)
    monkeypatch.setattr(pdf, "render_pdf", lambda *a, **k: b"%PDF-")
    vend = _vendor(client)
    po = _po(client, vend)
    r = client.post(f"/api/purchase-orders/{po['id']}/email", json={})
    assert r.status_code == 502
    assert r.json()["detail"].startswith("Email could not be sent.")
    r = client.post(
        f"/api/purchase-orders/{po['id']}/email", json={"cc": "not an address"}
    )
    assert r.status_code == 400


def test_a_read_only_token_cannot_email_a_purchase_order(client):
    from fastapi.testclient import TestClient

    vend = _vendor(client)
    po = _po(client, vend)
    tok = client.post("/api/tokens", json={"label": "ro", "role": "readonly"}).json()[
        "token"
    ]
    api = TestClient(app)
    api.headers["Authorization"] = f"Bearer {tok}"
    r = api.post(f"/api/purchase-orders/{po['id']}/email", json={})
    assert r.status_code == 403, r.text
    # it may read who a send would go to
    assert (
        api.get(
            f"/api/vendors/{vend['id']}/send-to?document=purchase_order"
        ).status_code
        == 200
    )


# ── the screens ──────────────────────────────────────────────────────────


def _src(name):
    return (JS / name).read_text(encoding="utf-8")


def test_the_vendor_contact_form_says_so_and_the_po_window_starts_from_it():
    src = _src("contacts.js")
    assert (
        "One that receives invoices and estimates is copied when a purchase "
        "order is emailed to the vendor." in src
    )
    assert "async sendTo(ownerId, documentKind, kind = 'customers')" in src
    po = _src("purchase_orders.js")
    assert "ContactsPanel.sendTo(po.vendor_id, 'purchase_order', 'vendors')" in po
    assert 'name="cc" placeholder="office@example.com" value="${escapeHtml(' in po
    assert "PurchaseOrdersPage.emailPO(${po.id})" in po
    # every field of the send window has its label
    for name in ("recipient", "cc", "bcc", "subject", "message"):
        assert f'<label for="po-email-{name}">' in po
        assert f'id="po-email-{name}" name="{name}"' in po
    assert "purchase_order: 'Purchase order'" in _src("settings.js")


def test_the_routes_are_in_the_api():
    paths = app.openapi()["paths"]
    assert "get" in paths["/api/vendors/{vendor_id}/send-to"]
    assert "post" in paths["/api/purchase-orders/{po_id}/email"]
