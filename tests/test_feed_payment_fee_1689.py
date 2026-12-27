"""Receive payment from a bank line, less a processing fee (#1689).

A card processor used outside SlowBooks Pro deposits an invoice's money less
its fee: a $100 invoice, a $97 bank line. With the fee entered beside the
invoices, the payment is $100 and pays the invoice in full, the bank is
debited $97 as its statement says, and the $3 is an expense. The void takes
all of it back, an edit keeps the fee, and with no fee nothing changes.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.invoices import Invoice, InvoiceStatus
from app.models.payments import Payment
from app.models.transactions import TransactionLine
from app.services.books_check import books_check
from app.services.ofx_import import import_transactions

D = Decimal


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


@pytest.fixture
def books(client, db_session, seed_accounts, seed_customer):
    feed = _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": "Checking feed", "account_id": seed_accounts["1000"].id},
        )
    )
    invoice = _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": seed_customer.id,
                "date": "2026-09-01",
                "lines": [{"description": "Cake", "quantity": 1, "rate": 100}],
            },
        )
    )
    import_transactions(
        db_session,
        feed["id"],
        [
            {
                "fitid": "F1",
                "date": date(2026, 9, 10),
                "amount": D("97.00"),
                "payee": "CARD SETTLEMENT",
                "memo": "",
            }
        ],
    )
    db_session.commit()
    return {"feed": feed["id"], "invoice": invoice["id"], "customer": seed_customer.id}


def _waiting(client, books):
    return _ok(
        client.get(
            f"/api/banking/transactions?bank_account_id={books['feed']}&status=unmatched"
        )
    )


def _receive(client, books, applied="100.00", **extra):
    line = _waiting(client, books)[0]
    return client.post(
        f"/api/banking/transactions/{line['id']}/receive-payment",
        json={
            "customer_id": books["customer"],
            "allocations": [{"invoice_id": books["invoice"], "amount": applied}],
            **extra,
        },
    )


def _posted(db, txn_id):
    db.expire_all()
    out = {}
    for ln in db.query(TransactionLine).filter(
        TransactionLine.transaction_id == txn_id
    ):
        name = db.get(Account, ln.account_id).name
        out[name] = out.get(name, D(0)) + D(str(ln.debit)) - D(str(ln.credit))
    return out


def _books_agree(db):
    db.expire_all()
    rows = books_check(db)["rows"]
    assert [(r["name"], r["sentence"]) for r in rows if r["ok"] is False] == []


def _pl(client, basis):
    data = _ok(
        client.get(
            "/api/reports/profit-loss?start_date=2026-09-10&end_date=2026-09-10"
            f"&basis={basis}"
        )
    )
    return (
        sum(D(str(r["amount"])) for r in data["income"]),
        sum(D(str(r["amount"])) for r in data["expenses"]),
    )


def test_the_invoice_is_paid_in_full_and_the_bank_agrees(
    client, db_session, seed_accounts, books
):
    out = _ok(_receive(client, books, fee_amount="3.00"))
    assert out["match_status"] == "added" and _waiting(client, books) == []
    inv = db_session.get(Invoice, books["invoice"])
    db_session.refresh(inv)
    assert (inv.balance_due, inv.status) == (D("0"), InvoiceStatus.PAID)
    payment = db_session.query(Payment).one()
    assert payment.amount == D("100.00")
    assert _posted(db_session, payment.transaction_id) == {
        "Checking": D("97.00"),
        "Merchant Account Fees": D("3.00"),
        "Accounts Receivable": D("-100.00"),
    }
    reg = _ok(
        client.get(f"/api/banking/check-register?account_id={seed_accounts['1000'].id}")
    )
    assert [e["amount"] for e in reg["entries"]] == [97.0]
    seen = _ok(client.get(f"/api/payments/{payment.id}"))
    assert (D(seen["amount"]), D(seen["processing_fee"]), D(seen["net_received"])) == (
        D("100"),
        D("3"),
        D("97"),
    )
    assert seen["processing_fee_account_name"] == "Merchant Account Fees"
    # it is not an online provider's fee: the void asks nothing about it
    assert seen["has_provider_fee"] is False
    # cash basis: the whole sale is income the day it was paid, the fee an
    # expense that day
    assert _pl(client, "cash") == (D("100"), D("3"))
    assert _pl(client, "accrual") == (D("0"), D("3"))
    _books_agree(db_session)


def test_the_fee_goes_to_the_account_chosen_with_the_payments_class(
    client, db_session, seed_accounts, books
):
    cls = _ok(client.post("/api/classes", json={"name": "Counter"}))
    _ok(
        _receive(
            client,
            books,
            fee_amount="3",
            fee_account_id=seed_accounts["6400"].id,
            class_id=cls["id"],
        )
    )
    line = (
        db_session.query(TransactionLine)
        .filter_by(account_id=seed_accounts["6400"].id)
        .one()
    )
    assert (D(str(line.debit)), line.class_id) == (D("3.00"), cls["id"])
    assert (
        db_session.query(Account).filter_by(name="Merchant Account Fees").count() == 0
    )


@pytest.mark.parametrize("extra", [{}, {"fee_amount": "0"}, {"fee_amount": None}])
def test_no_fee_posts_as_before(client, db_session, books, extra):
    assert _receive(client, books, "100.00", **extra).json()["detail"] == (
        "The amounts applied add up to $100.00, more than this line's $97.00. "
        "Lower one of them."
    )
    _ok(_receive(client, books, "97.00", **extra))
    payment = db_session.query(Payment).one()
    lines = (
        db_session.query(TransactionLine)
        .filter_by(transaction_id=payment.transaction_id)
        .order_by(TransactionLine.id)
        .all()
    )
    names = [db_session.get(Account, ln.account_id).name for ln in lines]
    assert names == ["Checking", "Accounts Receivable"]
    assert payment.amount == D("97.00")
    seen = _ok(client.get(f"/api/payments/{payment.id}"))
    assert seen["processing_fee"] is None and seen["net_received"] is None
    assert (
        db_session.query(Account).filter_by(name="Merchant Account Fees").count() == 0
    )


def test_what_the_payment_and_fee_leave_over_is_a_credit(client, db_session, books):
    _ok(_receive(client, books, "60.00", fee_amount="3.00"))
    payment = db_session.query(Payment).one()
    seen = _ok(client.get(f"/api/payments/{payment.id}"))
    assert D(seen["unapplied"]) == D("40.00")
    _books_agree(db_session)


def test_voiding_the_payment_takes_the_fee_back(client, db_session, books):
    _ok(_receive(client, books, fee_amount="3.00"))
    payment = db_session.query(Payment).one()
    _ok(client.post(f"/api/payments/{payment.id}/void"))
    db_session.expire_all()
    for name in ("Checking", "Merchant Account Fees"):
        acct = db_session.query(Account).filter_by(name=name).one()
        assert D(str(acct.balance)) == 0, name
    assert db_session.get(Invoice, books["invoice"]).balance_due == D("100.00")
    assert len(_waiting(client, books)) == 1
    # the void payment still says what it was
    assert D(_ok(client.get(f"/api/payments/{payment.id}"))["processing_fee"]) == 3
    _books_agree(db_session)


def test_an_edit_keeps_the_fee_and_the_banks_figure(
    client, db_session, seed_accounts, books
):
    _ok(_receive(client, books, fee_amount="3.00"))
    old = db_session.query(Payment).one()
    body = {
        "customer_id": books["customer"],
        "date": "2026-09-10",
        "amount": "100.00",
        "reference": "CORRECTED",
        "deposit_to_account_id": seed_accounts["1000"].id,
        "allocations": [{"invoice_id": books["invoice"], "amount": "100.00"}],
    }
    r = client.post(
        f"/api/payments/{old.id}/replace",
        json={**body, "amount": "3.00", "allocations": []},
    )
    assert r.status_code == 400 and "nothing would reach the bank" in r.text
    assert D(_ok(client.get(f"/api/payments/{old.id}"))["amount"]) == 100
    new = _ok(client.post(f"/api/payments/{old.id}/replace", json=body))
    seen = _ok(client.get(f"/api/payments/{new['id']}"))
    assert D(seen["processing_fee"]) == D("3") and D(seen["net_received"]) == D("97")
    checking = db_session.get(Account, seed_accounts["1000"].id)
    db_session.refresh(checking)
    assert D(str(checking.balance)) == D("97.00")
    # a payment entered after it has no fee of its own
    plain = _ok(client.post("/api/payments", json={**body, "allocations": []}))
    assert _ok(client.get(f"/api/payments/{plain['id']}"))["processing_fee"] is None
    _books_agree(db_session)


@pytest.mark.parametrize(
    "extra, applied, words",
    [
        ({"fee_amount": "3.00"}, "101.00", "more than the $100.00 this line's $97.00"),
        ({"fee_amount": "-3.00"}, "90.00", "can't be negative"),
        ({"fee_amount": "3", "account": "1010"}, "100.00", "not an expense account"),
        ({"fee_amount": "3", "fee_account_id": 999999}, "100.00", "not in the chart"),
    ],
)
def test_a_refused_fee_records_nothing(
    client, db_session, seed_accounts, books, extra, applied, words
):
    number = extra.get("account")
    extra = {k: v for k, v in extra.items() if k != "account"}
    if number:
        extra["fee_account_id"] = seed_accounts[number].id
    r = _receive(client, books, applied, **extra)
    assert r.status_code == 400 and words in r.json()["detail"], r.text
    assert db_session.query(Payment).count() == 0
    assert len(_waiting(client, books)) == 1


def test_a_fee_finer_than_a_cent_is_refused(client, books):
    r = _receive(client, books, fee_amount="3.005")
    assert r.status_code == 422 and "whole cents" in r.text


def test_the_iif_export_keeps_the_bank_and_the_invoice_right(client, db_session, books):
    """QuickBooks' PAYMENT block takes no expense: the payment goes out whole
    and the fee as a journal entry out of the bank."""
    from app.services.iif_export import export_payments

    _ok(_receive(client, books, fee_amount="3.00"))
    rows = [ln.split("\t") for ln in export_payments(db_session).splitlines()]
    moves = [
        (r[1], r[3], D(r[5]))
        for r in rows
        if r[0] in ("TRNS", "SPL") and len(r) > 5 and r[1] != "TRNSTYPE"
    ]
    assert moves == [
        ("PAYMENT", "Checking", D("100.00")),
        ("PAYMENT", "Accounts Receivable", D("-100.00")),
        ("GENERAL JOURNAL", "Merchant Account Fees", D("3.00")),
        ("GENERAL JOURNAL", "Checking", D("-3.00")),
    ]
