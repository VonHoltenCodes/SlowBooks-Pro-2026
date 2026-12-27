"""#1391: a customer's account in date order, with the balance after each row.

The rows are the customer statement's, so the last balance is the statement's
Balance Due; with the journal lines that name the customer added, it is the
balance the customer page shows.
"""

from datetime import date
from decimal import Decimal

from app.models.contacts import Customer
from app.services.accounting import create_journal_entry
from tests.test_customer_refunds_1840 import _invoice, _memo, _pay, _refund

D = Decimal


def _history(client, cid):
    r = client.get(f"/api/customers/{cid}/account-history")
    assert r.status_code == 200, r.text
    return r.json()


def _shown(client, cid):
    """The balance the customer page shows."""
    return client.get(f"/api/customers/{cid}").json()["billed_balance"]


def _rows(history):
    return [
        (r["date"], r["type"], r["amount"], r["balance"], r["kind"], r["document_id"])
        for r in history["rows"]
    ]


def test_every_document_in_date_order_with_its_balance(
    client, db_session, seed_accounts, seed_customer
):
    cid = seed_customer.id
    bank = seed_accounts["1000"]
    # entered out of order: the date decides
    late = _invoice(client, cid, "2026-04-01", [{"rate": 70}])
    first = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    paid = _pay(client, cid, 150, [(first["id"], 100)])
    r = _refund(client, paid, bank, 30, reference="2001")
    assert r.status_code == 201, r.text
    memo = _memo(client, cid, 25, day="2026-04-10")
    voided = _invoice(client, cid, "2026-03-05", [{"rate": 999}])
    assert client.post(f"/api/invoices/{voided['id']}/void").status_code == 200

    history = _history(client, cid)
    pay = client.get(f"/api/payments/{paid['id']}").json()
    refund = pay["refunds"][0]
    assert _rows(history) == [
        ("2026-03-01", "Invoice", 100, 100, "invoice", first["id"]),
        (pay["date"], "Payment", -150, -50, "payment", pay["id"]),
        # a refund opens the payment it paid back
        (refund["date"], "Refund", 30, -20, "payment", pay["id"]),
        ("2026-04-01", "Invoice", 70, 50, "invoice", late["id"]),
        ("2026-04-10", "Credit Memo", -25, 25, "credit_memo", memo["id"]),
    ]
    assert history["rows"][0]["number"] == first["invoice_number"]
    assert history["ending_balance"] == history["open_balance"] == 25
    assert D(_shown(client, cid)) == 25


def test_a_document_dated_ahead_and_a_journal_line_count_as_the_balance_does(
    client, db_session, seed_accounts, seed_customer
):
    cid = seed_customer.id
    ahead = _invoice(client, cid, "2031-01-15", [{"rate": 40}])
    # as an import or a register entry leaves it: the line names the customer
    entry = create_journal_entry(
        db_session,
        date(2026, 2, 1),
        "Opening balance",
        [
            {
                "account_id": seed_accounts["1100"].id,
                "debit": D(60),
                "credit": D(0),
                "customer_id": cid,
            },
            {"account_id": seed_accounts["4000"].id, "debit": D(0), "credit": D(60)},
        ],
        source_type="manual",
        reference="OB-1",
    )
    db_session.commit()
    history = _history(client, cid)
    assert _rows(history) == [
        ("2026-02-01", "Journal Entry", 60, 60, "journal", entry.id),
        ("2031-01-15", "Invoice", 40, 100, "invoice", ahead["id"]),
    ]
    assert history["rows"][0]["number"] == "OB-1"
    assert history["ending_balance"] == history["open_balance"] == 100
    assert D(_shown(client, cid)) == 100


def test_a_parents_rows_include_the_subs_billed_with_it(
    client, db_session, seed_accounts
):
    parent = Customer(name="Harbor Property", is_active=True)
    db_session.add(parent)
    db_session.flush()
    billed = Customer(
        name="Unit 1", parent_customer_id=parent.id, bill_with_parent=True
    )
    own = Customer(name="Unit 2", parent_customer_id=parent.id, bill_with_parent=False)
    db_session.add_all([billed, own])
    db_session.commit()
    _invoice(client, parent.id, "2026-03-01", [{"rate": 10}])
    _invoice(client, billed.id, "2026-03-02", [{"rate": 20}])
    _invoice(client, own.id, "2026-03-03", [{"rate": 40}])
    history = _history(client, parent.id)
    assert [(r["amount"], r["balance"]) for r in history["rows"]] == [
        (10, 10),
        (20, 30),
    ]
    assert history["rows"][1]["description"].startswith("Unit 1")
    assert history["ending_balance"] == history["open_balance"] == 30
    assert [r["amount"] for r in _history(client, own.id)["rows"]] == [40]


def test_a_customer_with_nothing_and_one_that_is_not_there(client, seed_customer):
    history = _history(client, seed_customer.id)
    assert (history["rows"], history["ending_balance"]) == ([], 0)
    assert client.get("/api/customers/999999/account-history").status_code == 404


def test_a_sales_receipt_leaves_the_balance_where_it_was(
    client, seed_accounts, seed_customer
):
    r = client.post(
        "/api/sales-receipts",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-05-01",
            "tax_rate": 0,
            "deposit_to_account_id": seed_accounts["1000"].id,
            "lines": [{"description": "Counter sale", "quantity": 1, "rate": 15}],
        },
    )
    assert r.status_code == 201, r.text
    history = _history(client, seed_customer.id)
    assert [(x["type"], x["balance"]) for x in history["rows"]] == [
        ("Sales Receipt", 15),
        ("Payment", 0),
    ]


def test_a_returned_check_is_owed_again_and_opens_its_payment(
    client, seed_accounts, seed_customer
):
    cid = seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    paid = _pay(
        client,
        cid,
        100,
        [(inv["id"], 100)],
        deposit_to_account_id=seed_accounts["1000"].id,
    )
    r = client.post(f"/api/payments/{paid['id']}/return", json={"date": "2026-03-15"})
    assert r.status_code == 201, r.text
    history = _history(client, cid)
    last = history["rows"][-1]
    assert (last["type"], last["amount"], last["balance"]) == (
        "Returned Check",
        100,
        100,
    )
    assert (last["kind"], last["document_id"]) == ("payment", paid["id"])
    assert history["ending_balance"] == history["open_balance"] == 100
