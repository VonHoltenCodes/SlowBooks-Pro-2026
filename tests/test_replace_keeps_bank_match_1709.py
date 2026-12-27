"""An edited payment keeps its bank line (#1709).

Editing a payment voids it and posts the new one in its place. The void
gives the statement line back to To review; the replacement, which puts the
same money in the same bank account, takes it over, so it can't be added a
second time. Every kind changed by void-and-replace does the same.
"""

from datetime import date
from decimal import Decimal

import pytest

from app.models.banking import BankTransaction
from app.models.payments import Payment
from app.models.transactions import TransactionLine
from app.services.ofx_import import import_transactions
from tests.test_replace_transaction_689 import KINDS, books  # noqa: F401

D = Decimal


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _feed(client, account):
    return _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": f"{account.name} feed", "account_id": account.id},
        )
    )["id"]


def _import(db, feed, amount):
    import_transactions(
        db,
        feed,
        [
            {
                "fitid": f"F{feed}",
                "date": date(2026, 4, 10),
                "amount": D(amount),
                "payee": "STATEMENT LINE",
                "memo": "",
            }
        ],
    )
    db.commit()
    return db.query(BankTransaction).filter_by(bank_account_id=feed).one().id


def _state(db, line_id):
    """(status, the ledger line's amount, cleared, its transaction)."""
    db.expire_all()
    bt = db.get(BankTransaction, line_id)
    if bt.transaction_line_id is None:
        assert bt.transaction_id is None
        return bt.match_status, None
    ln = db.get(TransactionLine, bt.transaction_line_id)
    assert ln.transaction_id == bt.transaction_id and ln.cleared
    return bt.match_status, bt.transaction_id


@pytest.fixture
def received(client, db_session, books):  # noqa: F811
    """A $97 bank line received as a payment, with the fee asked for."""

    def make(fee):
        line = _import(db_session, _feed(client, books["a"]["1000"]), "97.00")
        amount = str(D("97.00") + D(fee))
        _ok(
            client.post(
                f"/api/banking/transactions/{line}/receive-payment",
                json={
                    "customer_id": books["customer_id"],
                    "allocations": [
                        {"invoice_id": books["invoice_id"], "amount": amount}
                    ],
                    "fee_amount": fee,
                },
            )
        )
        body = {
            "customer_id": books["customer_id"],
            "date": "2026-04-10",
            "amount": amount,
            "deposit_to_account_id": books["a"]["1000"].id,
            "allocations": [{"invoice_id": books["invoice_id"], "amount": amount}],
        }
        return line, db_session.query(Payment).one().id, body

    return make


@pytest.mark.parametrize("fee", ["0", "3.00"])
def test_an_edited_payment_keeps_its_bank_line(client, db_session, received, fee):
    line, old, body = received(fee)
    for _ in range(2):  # an edit of the edit too
        new = _ok(client.post(f"/api/payments/{old}/replace", json=body))["id"]
        posting = db_session.get(Payment, new).transaction_id
        assert _state(db_session, line) == ("added", posting)
        old = new
    # voiding the replacement gives the line back, as any void does
    _ok(client.post(f"/api/payments/{old}/void"))
    assert _state(db_session, line) == ("unmatched", None)


@pytest.mark.parametrize("change", ["amount", "account"])
def test_a_payment_that_no_longer_fits_the_line_gives_it_back(
    client, db_session, received, books, change  # noqa: F811
):
    line, old, body = received("0")
    if change == "amount":
        body["amount"] = "120.00"
    else:
        body["deposit_to_account_id"] = None
    _ok(client.post(f"/api/payments/{old}/replace", json=body))
    assert _state(db_session, line) == ("unmatched", None)


def test_a_refused_edit_leaves_the_line_matched(client, db_session, received):
    line, old, body = received("0")
    before = _state(db_session, line)
    body["allocations"][0]["amount"] = "98.00"
    r = client.post(f"/api/payments/{old}/replace", json=body)
    assert r.status_code == 400, r.text
    assert _state(db_session, line) == before


@pytest.mark.parametrize("kind", ["expense", "cc_charge", "transfer", "bill_payment"])
def test_the_other_kinds_keep_their_bank_lines(
    client, db_session, books, kind  # noqa: F811
):
    from app.models.bills import BillPayment

    payload, base, new_id, *_ = KINDS[kind]
    body = payload(books)
    if kind == "bill_payment":
        body["pay_from_account_id"] = books["a"]["1000"].id

    def posting(rid):
        if kind == "bill_payment":
            return db_session.get(BillPayment, rid).transaction_id
        return rid

    old = new_id(_ok(client.post(base, json=body)))
    # each bank or card account the entry touches has its statement line
    lines = []
    for number in ("1000", "2100"):
        account = books["a"][number]
        ln = (
            db_session.query(TransactionLine)
            .filter_by(transaction_id=posting(old), account_id=account.id)
            .first()
        )
        if ln is None:
            continue
        # the import matches it to the entry, the only one of its amount
        lines.append(_import(db_session, _feed(client, account), ln.debit - ln.credit))
    assert len(lines) == (2 if kind == "transfer" else 1)
    matched = [_state(db_session, line) for line in lines]
    assert matched == [("auto", posting(old))] * len(lines)
    new = new_id(_ok(client.post(f"{base}/{old}/replace", json=body)))
    matched = [_state(db_session, line) for line in lines]
    assert matched == [("auto", posting(new))] * len(lines)
