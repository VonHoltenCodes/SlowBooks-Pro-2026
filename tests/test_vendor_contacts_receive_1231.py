"""A vendor's contacts carry the Receives flags a customer's do (#1231,
2.33.1), under the same rules: a contact that receives a document needs an
email address, one the sender keeps whole, in the customer contact's
wording; and a flag change is in the audit log and the vendor's Activity.
"""

from pathlib import Path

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
