"""Payments and credit memos on an invoice's view (#1653).

The invoice detail view lists the payments and credit memos applied to it,
each a link to its own document; a payment's and credit memo's own view
links back to the invoices the money settled. The invoice read fills
`applied_money` from the existing money_applied helper, and a credit memo
read fills `applied_invoices` so its view can list them.
"""

from decimal import Decimal

from tests.test_invoice_apply_credit import _credit_memo, _invoice


def _payment(client, cid, amount, allocations):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": cid,
            "date": "2026-09-02",
            "amount": amount,
            "allocations": allocations,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_invoice_detail_lists_applied_payments_and_credit_memos(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id, 100)
    pay = _payment(
        client,
        seed_customer.id,
        30,
        [{"invoice_id": inv["id"], "amount": 30}],
    )
    cm = _credit_memo(client, seed_customer.id, 20)
    r = client.post(
        f"/api/credit-memos/{cm['id']}/apply",
        json={"invoice_id": inv["id"], "amount": 20},
    )
    assert r.status_code == 200, r.text

    got = client.get(f"/api/invoices/{inv['id']}").json()
    entries = got["applied_money"]
    assert [(e["kind"], e["id"], Decimal(e["amount"])) for e in entries] == [
        ("payment", pay["id"], Decimal("30")),
        ("credit_memo", cm["id"], Decimal("20")),
    ]

    memo = client.get(f"/api/credit-memos/{cm['id']}").json()
    assert memo["applied_invoices"] == [
        {
            "invoice_id": inv["id"],
            "invoice_number": inv["invoice_number"],
            "amount": "20.00",
        }
    ]


def test_invoice_detail_leaves_out_voided_payments(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id, 100)
    pay = _payment(
        client,
        seed_customer.id,
        30,
        [{"invoice_id": inv["id"], "amount": 30}],
    )
    r = client.post(f"/api/payments/{pay['id']}/void")
    assert r.status_code == 200, r.text
    assert client.get(f"/api/invoices/{inv['id']}").json()["applied_money"] == []
