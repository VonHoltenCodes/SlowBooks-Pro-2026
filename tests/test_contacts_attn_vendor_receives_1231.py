"""Remainder of #1231: Receives flags on vendor contacts, and an invoice or
purchase order picking one of its customer's/vendor's contacts as Attn."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"


def _customer(client, name="Harbor Supply", email="office@harbor.test", **kw):
    r = client.post("/api/customers", json={"name": name, "email": email, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _vendor(client, name="Ridge Lumber", **kw):
    r = client.post("/api/vendors", json={"name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _contact(client, owner, kind="customers", **body):
    body.setdefault("first_name", "Pat")
    r = client.post(f"/api/{kind}/{owner['id']}/contacts", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _invoice(client, cust, **extra):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cust["id"],
            "date": "2026-06-01",
            "tax_rate": 0,
            "lines": [{"description": "Sign", "quantity": 1, "rate": 100}],
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _po(client, vendor, **extra):
    r = client.post(
        "/api/purchase-orders",
        json={
            "vendor_id": vendor["id"],
            "date": "2026-06-01",
            "lines": [{"description": "Lumber", "quantity": 1, "rate": 100}],
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_vendor_contacts_keep_receives_flags(client):
    vend = _vendor(client)
    r = client.post(
        f"/api/vendors/{vend['id']}/contacts",
        json={
            "first_name": "Lee",
            "last_name": "Rep",
            "email": "lee@ridge.test",
            "receives_invoices": True,
            "receives_statements": True,
            "receives_reminders": True,
        },
    )
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["receives_invoices"] is True
    assert made["receives_statements"] is True
    assert made["receives_reminders"] is True

    r = client.put(
        f"/api/vendors/{vend['id']}/contacts/{made['id']}",
        json={"receives_statements": False},
    )
    assert r.status_code == 200, r.text
    assert r.json()["receives_statements"] is False
    assert r.json()["receives_invoices"] is True

    got = client.get(f"/api/vendors/{vend['id']}").json()["contacts"][0]
    assert got["receives_invoices"] is True
    assert got["receives_reminders"] is True

    # A receiving contact needs an email, as a customer's does.
    r = client.post(
        f"/api/vendors/{vend['id']}/contacts",
        json={"first_name": "Sam", "receives_invoices": True},
    )
    assert r.status_code == 422


def test_invoice_picks_a_customer_contact_as_attn(client, seed_accounts):
    cust = _customer(client)
    pat = _contact(
        client,
        cust,
        first_name="Pat",
        last_name="Buyer",
        title="Purchasing",
        email="pat@harbor.test",
    )
    inv = _invoice(client, cust, contact_id=pat["id"])
    assert inv["contact_id"] == pat["id"]
    assert inv["contact_name"] == "Pat Buyer"
    got = client.get(f"/api/invoices/{inv['id']}").json()
    assert got["contact_id"] == pat["id"]
    assert got["contact_name"] == "Pat Buyer"
    html = client.get(f"/api/invoices/{inv['id']}/print-preview").text
    assert "Attn: Pat Buyer" in html

    # A contact of another customer is not this invoice's.
    other = _customer(client, "Second Harbor", None)
    theirs = _contact(client, other, first_name="Blake")
    r = client.put(f"/api/invoices/{inv['id']}", json={"contact_id": theirs["id"]})
    assert r.status_code in (400, 404, 422)
    # Clearing it leaves no Attn.
    r = client.put(f"/api/invoices/{inv['id']}", json={"contact_id": None})
    assert r.status_code == 200, r.text
    assert r.json()["contact_id"] is None
    assert r.json()["contact_name"] is None
    assert (
        "Attn: Pat Buyer"
        not in client.get(f"/api/invoices/{inv['id']}/print-preview").text
    )


def test_purchase_order_picks_a_vendor_contact_as_attn(client, seed_accounts):
    vend = _vendor(client)
    lee = _contact(
        client,
        vend,
        "vendors",
        first_name="Lee",
        last_name="Rep",
        email="lee@ridge.test",
    )
    po = _po(client, vend, contact_id=lee["id"])
    assert po["contact_id"] == lee["id"]
    assert po["contact_name"] == "Lee Rep"
    got = client.get(f"/api/purchase-orders/{po['id']}").json()
    assert got["contact_id"] == lee["id"]
    assert got["contact_name"] == "Lee Rep"
    html = client.get(f"/api/purchase-orders/{po['id']}/print-preview").text
    assert "Attn: Lee Rep" in html

    other = _vendor(client, "Stone Yard")
    theirs = _contact(client, other, "vendors", first_name="Sam")
    r = client.put(
        f"/api/purchase-orders/{po['id']}", json={"contact_id": theirs["id"]}
    )
    assert r.status_code in (400, 404, 422)
    r = client.put(f"/api/purchase-orders/{po['id']}", json={"contact_id": None})
    assert r.status_code == 200, r.text
    assert r.json()["contact_id"] is None
    assert r.json()["contact_name"] is None


def test_the_contact_pickers_are_on_the_invoice_and_po_pages():
    inv = (JS / "invoices.js").read_text(encoding="utf-8")
    po = (JS / "purchase_orders.js").read_text(encoding="utf-8")
    assert "contact_id" in inv and "Attn" in inv
    assert "contact_id" in po and "Attn" in po
    contacts = (JS / "contacts.js").read_text(encoding="utf-8")
    # Vendor contacts now show the Receives flags and boxes too.
    assert "const receivesHtml = !customer ? ''" not in contacts
