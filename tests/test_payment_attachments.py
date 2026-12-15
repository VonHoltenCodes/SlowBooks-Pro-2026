"""Documents on customer payments and bill payments.

A customer payment and a bill payment take files of their own: the check
received, the remittance advice, the vendor's statement the payment settles.
QuickBooks keeps documents on both. /api/attachments takes "payment" and
"bill_payment" (only for a payment that is there), each payment's view shows
an Attachments box, and its Activity says when a file was attached.
"""

import io
from pathlib import Path

import pytest

from app.models.contacts import Customer

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"


@pytest.fixture
def customer_id(db_session):
    c = Customer(name="Ridgeline Bakery", is_active=True)
    db_session.add(c)
    db_session.commit()
    return c.id


@pytest.fixture
def payment(client, customer_id, seed_accounts):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": customer_id,
            "date": "2026-09-10",
            "amount": "250.00",
            "method": "Check",
            "check_number": "5512",
            "allocations": [],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


@pytest.fixture
def bill_payment(client, seed_accounts):
    v = client.post("/api/vendors", json={"name": "Harbor Supply"}).json()
    bill = client.post(
        "/api/bills",
        json={
            "vendor_id": v["id"],
            "bill_number": "HS-1",
            "date": "2026-09-01",
            "lines": [
                {
                    "description": "Supplies",
                    "amount": "80.00",
                    "account_id": seed_accounts["6000"].id,
                }
            ],
        },
    ).json()
    r = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": v["id"],
            "date": "2026-09-10",
            "amount": 80.0,
            "method": "check",
            "allocations": [{"bill_id": bill["id"], "amount": 80.0}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _attach(client, kind, record_id, name="remittance.pdf"):
    return client.post(
        f"/api/attachments/{kind}/{record_id}",
        files={"file": (name, io.BytesIO(b"%PDF-1.4 doc"), "application/pdf")},
    )


@pytest.mark.parametrize("kind", ["payment", "bill_payment"])
def test_a_file_attaches_to_a_payment_and_comes_back(
    client, kind, payment, bill_payment
):
    record = payment if kind == "payment" else bill_payment
    r = _attach(client, kind, record["id"])
    assert r.status_code == 201, r.text
    att = r.json()
    assert att["entity_type"] == kind and att["entity_id"] == record["id"]
    listed = client.get(f"/api/attachments/{kind}/{record['id']}").json()
    assert [a["filename"] for a in listed] == ["remittance.pdf"]
    down = client.get(f"/api/attachments/download/{att['id']}")
    assert down.status_code == 200 and down.content == b"%PDF-1.4 doc"
    activity = client.get(f"/api/activity?type={kind}&id={record['id']}").json()
    assert "remittance.pdf attached" in str(activity)
    assert client.delete(f"/api/attachments/{att['id']}").status_code in (200, 204)
    assert client.get(f"/api/attachments/{kind}/{record['id']}").json() == []


@pytest.mark.parametrize("kind", ["payment", "bill_payment"])
def test_no_file_for_a_payment_that_is_not_there(client, kind):
    r = _attach(client, kind, 987654)
    assert r.status_code == 404, r.text


def test_both_payment_views_show_the_attachments_box():
    payments = (JS / "payments.js").read_text(encoding="utf-8")
    bills = (JS / "bills.js").read_text(encoding="utf-8")
    assert "RecordAttachments.html('payment', p.id)}" in payments
    assert "RecordAttachments.html('bill_payment', p.id)}" in bills
    assert payments.count("RecordAttachments.load(") == 1
    assert bills.count("RecordAttachments.load(") == 1
    app = (JS / "app.js").read_text(encoding="utf-8")
    assert "'RecordAttachments.upload', 'RecordAttachments.remove'" in app
