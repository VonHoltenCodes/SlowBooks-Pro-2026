"""Replacing a payment made from a bank line keeps the line matched (#1709).

A payment received from a To review line posts a payment and links the
statement line to its bank line (``match_status="added"``).  Void-and-replace
released that link and the replacement payment did not take it back, so the
statement line returned to To review and could be added again.
"""

from datetime import date
from decimal import Decimal

from app.models.banking import BankTransaction
from app.models.payments import Payment
from app.services.ofx_import import import_transactions


def test_replacing_bank_line_payment_keeps_statement_line_matched(
    client, db_session, seed_accounts, seed_customer
):
    feed = client.post(
        "/api/banking/accounts",
        json={"name": "Checking feed", "account_id": seed_accounts["1000"].id},
    ).json()
    invoice = client.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-08-01",
            "lines": [{"description": "Cake", "quantity": 1, "rate": 100}],
        },
    ).json()
    import_transactions(
        db_session,
        feed["id"],
        [
            {
                "fitid": "P1",
                "date": date(2026, 9, 10),
                "amount": Decimal("100.00"),
                "payee": "MOBILE DEPOSIT",
                "memo": "",
            }
        ],
    )
    line = client.get(
        f"/api/banking/transactions?bank_account_id={feed['id']}&status=unmatched"
    ).json()[0]
    received = client.post(
        f"/api/banking/transactions/{line['id']}/receive-payment",
        json={
            "customer_id": seed_customer.id,
            "allocations": [{"invoice_id": invoice["id"], "amount": "100.00"}],
        },
    )
    assert received.status_code == 200, received.text
    payment = db_session.query(Payment).one()

    replaced = client.post(
        f"/api/payments/{payment.id}/replace",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-09-10",
            "amount": "100.00",
            "method": "Check",
            "deposit_to_account_id": seed_accounts["1000"].id,
            "allocations": [{"invoice_id": invoice["id"], "amount": 100.0}],
        },
    )
    assert replaced.status_code == 200, replaced.text
    db_session.expire_all()
    new_payment = db_session.get(Payment, replaced.json()["id"])
    statement_line = db_session.get(BankTransaction, line["id"])
    assert statement_line.match_status == "added"
    assert statement_line.transaction_id == new_payment.transaction_id
    waiting = client.get(
        f"/api/banking/transactions?bank_account_id={feed['id']}&status=unmatched"
    ).json()
    assert line["id"] not in {r["id"] for r in waiting}
