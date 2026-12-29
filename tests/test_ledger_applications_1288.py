"""A payment applied to a journal line on Accounts Receivable or Payable
(#1288): 100.00 received settles an 80.00 invoice and a 20.00 journal line.
The credit left, the balance, both agings, the statement, the cash basis and
Books Check all say so, and voiding the payment opens each part once.

`figures_agree` (conftest.py) holds every stored figure to its definition, and
the cash basis to a second working of it in Python, when each test ends."""

import threading
from datetime import date
from decimal import Decimal as D

import pytest
import sqlalchemy as sa
from alembic import command
from fastapi import HTTPException
from sqlalchemy.orm import sessionmaker

from app import db_definitions as defs
from app.models.accounts import Account, AccountType
from app.models.bills import BillPayment, BillPaymentLedgerApplication
from app.models.contacts import Customer, Vendor
from app.models.invoices import Invoice
from app.models.payments import Payment, PaymentLedgerApplication
from app.models.transactions import Transaction, TransactionLine
from app.services import cash_filing
from app.services import ledger_applications as la
from app.services.accounting import create_journal_entry
from app.services.contact_balances import customer_balances, vendor_balances
from tests.test_cash_basis import _bill, _invoice
from tests.test_migration_brokerage_1696 import _cfg, _url
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

LATER = date(2026, 12, 31)
YEAR = "start_date=2026-01-01&end_date=2026-12-31"
agree = pytest.mark.usefixtures("figures_agree")


def _ok(r, code=200):
    assert r.status_code == code, r.text
    return r.json()


def _refused(r, *words, code=400):
    assert r.status_code == code, r.text
    for word in words:
        assert word in r.json()["detail"], r.json()["detail"]
    return r.json()["detail"]


def _entry(db, day, *lines, vendor=None, basis=None, reference="OB-1"):
    """A journal entry as an import posts one: (account, debit, credit,
    customer id) lines, which may name a customer on Accounts Receivable."""
    txn = create_journal_entry(
        db,
        day,
        "Opening balance",
        [
            {
                "account_id": a.id,
                "debit": D(str(dr)),
                "credit": D(str(cr)),
                "customer_id": who,
                "basis": basis,
            }
            for a, dr, cr, who in lines
        ],
        source_type="qbo_export_import",
        reference=reference,
    )
    txn.vendor_id = vendor
    db.commit()
    return txn


def _owed(db, acc, customer, amount=20, day=date(2026, 1, 10), to="4000", **extra):
    """`customer` owes `amount` by a journal line; the line."""
    txn = _entry(
        db,
        day,
        (acc["1100"], amount, 0, customer),
        (acc[to], 0, amount, None),
        **extra,
    )
    return _line(db, txn, acc["1100"])


def _owing(db, acc, vendor, amount=20, day=date(2026, 1, 10), to="6000"):
    txn = _entry(
        db,
        day,
        (acc[to], amount, 0, None),
        (acc["2000"], 0, amount, None),
        vendor=vendor,
    )
    return _line(db, txn, acc["2000"])


def _line(db, txn, account):
    return (
        db.query(TransactionLine)
        .filter_by(transaction_id=txn.id, account_id=account.id)
        .first()
    )


def _on(line, amount):
    return {"transaction_line_id": line.id, "amount": str(amount)}


def _pay(client, cid, amount, invoices=(), lines=None, day="2026-03-05", **extra):
    body = {
        "customer_id": cid,
        "date": day,
        "amount": str(amount),
        "method": "check",
        "allocations": [{"invoice_id": i, "amount": str(a)} for i, a in invoices],
        **extra,
    }
    if lines is not None:
        body["ledger_applications"] = lines
    return client.post("/api/payments", json=body)


def _pay_bill(client, vid, amount, bills=(), lines=None, day="2026-03-05", **extra):
    body = {
        "vendor_id": vid,
        "date": day,
        "amount": str(amount),
        "allocations": [{"bill_id": i, "amount": str(a)} for i, a in bills],
        **extra,
    }
    if lines is not None:
        body["ledger_applications"] = lines
    return client.post("/api/bill-payments", json=body)


def _report(client, path):
    return _ok(client.get(f"/api/reports/{path}"))


def _net(client, basis, span=YEAR):
    return D(str(_report(client, f"profit-loss?{span}&basis={basis}")["net_income"]))


def _aged(client, side, as_of):
    """(columns, credit, total) of a one-contact aging."""
    totals = _report(client, f"{side}-aging?as_of_date={as_of}")["totals"]
    columns = {
        k: D(str(totals[k])) for k in ("current", "over_30", "over_60", "over_90")
    }
    return (
        {k: v for k, v in columns.items() if v},
        D(str(totals["unapplied_credits"])),
        D(str(totals["total"])),
    )


def _on_control(client, number, as_of):
    sheet = _report(client, f"balance-sheet?as_of_date={as_of}&basis=accrual")
    return sum(
        (
            D(str(a["amount"]))
            for a in [*sheet["assets"], *sheet["liabilities"]]
            if a["account_number"] == number
        ),
        D(0),
    )


def _books_check(client, as_of=LATER):
    found = _report(client, f"books-check?as_of={as_of}")
    assert found["differences"] == 0, [
        (r["key"], r["documents"]) for r in found["rows"] if r["ok"] is False
    ]


def _customer_owes(client, db, cid, as_of=LATER):
    """What the customer owes, by every reader of it, held to agree."""
    from app.routes.reports.receivables import statement_activity

    db.expire_all()
    owed = customer_balances(db, [cid], as_of=as_of).get(cid, D(0))
    if as_of == LATER:
        assert owed == D(str(_ok(client.get(f"/api/customers/{cid}"))["balance"]))
    assert _aged(client, "ar", as_of)[2] == owed
    assert _on_control(client, "1100", as_of) == owed
    activity = statement_activity(db, db.get(Customer, cid), as_of)
    assert activity["balance_due"] == owed
    _books_check(client, as_of)
    return owed


def _owed_to(client, db, vid, as_of=LATER):
    db.expire_all()
    owed = vendor_balances(db, [vid], as_of=as_of).get(vid, D(0))
    assert _aged(client, "ap", as_of)[2] == owed
    assert _on_control(client, "2000", as_of) == owed
    _books_check(client, as_of)
    return owed


@pytest.fixture
def vendor(db_session):
    v = Vendor(name="Test Vendor", is_active=True)
    db_session.add(v)
    db_session.commit()
    return v


# ── the example ───────────────────────────────────────────────────────────


@agree
def test_a_payment_settles_an_invoice_and_a_journal_line(
    client, db_session, seed_accounts, seed_customer
):
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    line = _owed(db, acc, cid)
    inv = _invoice(client, cid, "2026-02-01", [{"rate": 80}])
    assert _customer_owes(client, db, cid) == 100

    pay = _ok(_pay(client, cid, 100, [(inv["id"], 80)], [_on(line, 20)]), 201)
    assert D(pay["unapplied"]) == 0
    (on,) = pay["ledger_applications"]
    assert (on["transaction_line_id"], on["transaction_id"]) == (
        line.id,
        line.transaction_id,
    )
    assert (on["reference"], on["date"], D(on["amount"])) == (
        "OB-1",
        "2026-01-10",
        20,
    )
    (listed,) = _ok(client.get("/api/payments"))
    assert D(listed["unapplied"]) == 0 and listed["ledger_applications"] == [on]

    # nothing offers the 20.00 again
    credits = _ok(client.get(f"/api/customers/{cid}/credits"))
    assert credits["credits"] == []
    other = _invoice(client, cid, "2026-03-06", [{"rate": 20}])
    r = client.post(
        f"/api/payments/{pay['id']}/apply",
        json={"allocations": [{"invoice_id": other["id"], "amount": "20"}]},
    )
    _refused(r, "Only $0.00 of this payment is not applied")
    assert _customer_owes(client, db, cid) == 20
    _ok(client.post(f"/api/invoices/{other['id']}/void"))

    assert _customer_owes(client, db, cid) == 0
    assert _aged(client, "ar", LATER) == ({}, 0, 0)
    assert (_net(client, "accrual"), _net(client, "cash")) == (100, 100)

    void = _ok(client.post(f"/api/payments/{pay['id']}/void"))
    assert void["is_voided"] and D(void["unapplied"]) == 0
    assert len(void["ledger_applications"]) == 1, "the record of what it paid"
    assert D(_ok(client.get(f"/api/invoices/{inv['id']}"))["balance_due"]) == 80
    assert _customer_owes(client, db, cid) == 100
    assert _aged(client, "ar", LATER) == ({"over_90": 100}, 0, 100)
    # the journal entry is on both bases; the invoice is unpaid again
    assert (_net(client, "accrual"), _net(client, "cash")) == (100, 20)

    entries = db.query(Transaction).count()
    _refused(client.post(f"/api/payments/{pay['id']}/void"), "already voided")
    assert db.query(Transaction).count() == entries
    assert _customer_owes(client, db, cid) == 100
    # and both parts can be paid again
    again = _ok(_pay(client, cid, 100, [(inv["id"], 80)], [_on(line, 20)]), 201)
    assert D(again["unapplied"]) == 0 and _customer_owes(client, db, cid) == 0


@agree
def test_a_bill_payment_settles_a_bill_and_a_journal_line(
    client, db_session, seed_accounts, vendor
):
    db, acc, vid = db_session, seed_accounts, vendor.id
    line = _owing(db, acc, vid)
    bill = _bill(
        client, vid, "2026-02-01", [{"rate": 80, "account_id": acc["6000"].id}]
    )
    assert _owed_to(client, db, vid) == 100

    pay = _ok(_pay_bill(client, vid, 100, [(bill["id"], 80)], [_on(line, 20)]), 201)
    assert D(str(pay["ledger_applications"][0]["amount"])) == 20
    assert _owed_to(client, db, vid) == 0
    assert _aged(client, "ap", LATER) == ({}, 0, 0)
    assert (_net(client, "accrual"), _net(client, "cash")) == (-100, -100)
    left = defs.bill_payment_remaining.c
    assert db.query(left.unapplied).scalar() == 0

    from app.routes.checks import bill_payment_check_data

    stub = bill_payment_check_data(db, db.get(BillPayment, pay["id"]))
    assert [d["description"] for d in stub["details"]][1:] == ["Journal entry OB-1"]
    assert sum(d["amount"] for d in stub["details"]) == 100

    void = f"/api/bill-payments/{pay['id']}/void"
    _ok(client.post(void))
    assert _owed_to(client, db, vid) == 100
    assert (_net(client, "accrual"), _net(client, "cash")) == (-100, -20)
    _refused(client.post(void), "already voided")
    assert _owed_to(client, db, vid) == 100


@agree
def test_what_is_left_can_be_applied_later(
    client, db_session, seed_accounts, seed_customer
):
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    line = _owed(db, acc, cid, 50)
    pay = _ok(_pay(client, cid, 100), 201)
    apply = f"/api/payments/{pay['id']}/apply"
    assert _net(client, "cash") == 150  # 100 of it on no document yet
    after = _ok(client.post(apply, json={"ledger_applications": [_on(line, 30)]}))
    assert D(after["unapplied"]) == 70
    assert _net(client, "cash") == 120
    assert _customer_owes(client, db, cid) == -50
    # part of a line, then the rest of it and an invoice in one request
    inv = _invoice(client, cid, "2026-03-06", [{"rate": 50}])
    body = {
        "allocations": [{"invoice_id": inv["id"], "amount": "49"}],
        "ledger_applications": [_on(line, 21)],
    }
    _refused(
        client.post(apply, json=body),
        "$21.00 is more than the $20.00 still open on journal entry OB-1",
        "Nothing was applied.",
    )
    assert D(_ok(client.get(f"/api/invoices/{inv['id']}"))["balance_due"]) == 50
    body["allocations"][0]["amount"] = "50"
    body["ledger_applications"] = [_on(line, 20)]
    assert D(_ok(client.post(apply, json=body))["unapplied"]) == 0
    assert _customer_owes(client, db, cid) == 0
    assert client.post(apply, json={}).status_code == 422
    # the refund can't spend it either
    refund = {"date": "2026-04-01", "account_id": acc["1000"].id}
    r = client.post(f"/api/payments/{pay['id']}/refund", json=refund)
    _refused(r, "Nothing is left of this payment")


# ── the three wrong numbers ───────────────────────────────────────────────


@agree
def test_balances_and_agings_as_of_each_day_before_and_after_a_void(
    client, db_session, seed_accounts, seed_customer, vendor
):
    """A figure as of a day is what was true then: before the payment, on its
    day, and after; and after a void, on every day, what was owed is owed
    once. The aging, the balance and Accounts Receivable agree throughout."""
    db, acc, cid, vid = db_session, seed_accounts, seed_customer.id, vendor.id
    days = [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 5), LATER]
    owed = _owed(db, acc, cid)
    owing = _owing(db, acc, vid)
    inv = _invoice(client, cid, "2026-02-01", [{"rate": 80}])
    bill = _bill(
        client, vid, "2026-02-01", [{"rate": 80, "account_id": acc["6000"].id}]
    )
    before = [D(20), D(100), D(100), D(100)]
    for reads, who in ((_customer_owes, cid), (_owed_to, vid)):
        assert [reads(client, db, who, d) for d in days] == before
    pay = _ok(_pay(client, cid, 100, [(inv["id"], 80)], [_on(owed, 20)]), 201)
    check = _ok(_pay_bill(client, vid, 100, [(bill["id"], 80)], [_on(owing, 20)]), 201)
    for reads, who, side in ((_customer_owes, cid, "ar"), (_owed_to, vid, "ap")):
        assert [reads(client, db, who, d) for d in days] == [20, 100, 0, 0]
        assert _aged(client, side, days[1])[1] == 0, "no credit before the payment"
        assert _aged(client, side, days[2]) == ({}, 0, 0)
    _ok(client.post(f"/api/payments/{pay['id']}/void"))
    _ok(client.post(f"/api/bill-payments/{check['id']}/void"))
    for reads, who, side in ((_customer_owes, cid, "ar"), (_owed_to, vid, "ap")):
        assert [reads(client, db, who, d) for d in days] == before
        assert _aged(client, side, days[1])[1:] == (0, 100)


@agree
def test_a_line_dated_after_the_payment_was_a_credit_until_then(
    client, db_session, seed_accounts, seed_customer
):
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    line = _owed(db, acc, cid, day=date(2026, 4, 1))
    _ok(_pay(client, cid, 20, lines=[_on(line, 20)]), 201)
    assert _customer_owes(client, db, cid, date(2026, 3, 31)) == -20
    assert _aged(client, "ar", "2026-03-31")[1] == 20
    assert _customer_owes(client, db, cid) == 0
    assert _aged(client, "ar", LATER) == ({}, 0, 0)


@agree
def test_an_applied_entry_is_voided_only_after_its_payment(
    client, db_session, seed_accounts, seed_customer
):
    """Voiding the entry under a payment would leave the payment on nothing;
    afterwards nothing of the entry is left in any balance."""
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    line = _owed(db, acc, cid)
    pay = _ok(_pay(client, cid, 20, lines=[_on(line, 20)]), 201)
    void = f"/api/journal/{line.transaction_id}/void"
    _refused(client.post(void), "a payment is applied to it", "Void the payment first")
    assert _customer_owes(client, db, cid) == 0
    _ok(client.post(f"/api/payments/{pay['id']}/void"))
    assert _customer_owes(client, db, cid) == 20
    assert client.post(void).status_code in (200, 201)
    assert _customer_owes(client, db, cid) == 0
    assert _aged(client, "ar", LATER) == ({}, 0, 0)
    _refused(
        _pay(client, cid, 20, lines=[_on(line, 20)]), "Journal entry OB-1", "is void"
    )


def test_an_entry_voided_by_a_script_gives_the_money_back(
    client, db_session, seed_accounts, seed_customer
):
    """Rows written past the app: the definitions still count each side once.
    The payment is a credit again, as one on a void invoice is."""
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    line = _owed(db, acc, cid)
    pay = _ok(_pay(client, cid, 20, lines=[_on(line, 20)]), 201)
    void = Transaction(
        date=date(2026, 1, 10), source_type="manual_void", source_id=line.transaction_id
    )
    db.add(void)
    db.flush()
    for ln in db.get(Transaction, line.transaction_id).lines:
        db.add(
            TransactionLine(
                transaction_id=void.id,
                account_id=ln.account_id,
                debit=ln.credit,
                credit=ln.debit,
            )
        )
    db.commit()
    cash_filing.bring_up_to_date(db)  # as the next start does
    assert D(_ok(client.get(f"/api/payments/{pay['id']}"))["unapplied"]) == 20
    assert _customer_owes(client, db, cid) == -20


# ── what changes under it ─────────────────────────────────────────────────


@agree
def test_a_returned_check_opens_the_journal_line_from_that_day(
    client, db_session, seed_accounts, seed_customer
):
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    line = _owed(db, acc, cid)
    inv = _invoice(client, cid, "2026-02-01", [{"rate": 80}])
    pay = _ok(
        _pay(
            client,
            cid,
            100,
            [(inv["id"], 80)],
            [_on(line, 20)],
            deposit_to_account_id=acc["1000"].id,
        ),
        201,
    )
    back = f"/api/payments/{pay['id']}/return"
    _ok(client.post(back, json={"date": "2026-04-10"}), 201)
    assert _customer_owes(client, db, cid, date(2026, 4, 9)) == 0
    assert _customer_owes(client, db, cid) == 100
    assert _net(client, "cash") == 20
    _ok(client.post(f"{back}/void"))
    assert _customer_owes(client, db, cid) == 0
    assert _net(client, "cash") == 100


@agree
def test_a_changed_payment_keeps_its_journal_lines(
    client, db_session, seed_accounts, seed_customer, vendor
):
    db, acc, cid, vid = db_session, seed_accounts, seed_customer.id, vendor.id
    owed, owing = _owed(db, acc, cid), _owing(db, acc, vid)
    pay = _ok(_pay(client, cid, 100, lines=[_on(owed, 20)]), 201)
    body = {"customer_id": cid, "date": "2026-03-06", "amount": "100"}
    new = _ok(client.post(f"/api/payments/{pay['id']}/replace", json=body))
    assert D(new["ledger_applications"][0]["amount"]) == 20
    assert D(new["unapplied"]) == 80 and _customer_owes(client, db, cid) == -80
    small = {**body, "amount": "10"}
    r = client.post(f"/api/payments/{new['id']}/replace", json=small)
    _refused(r, "$20.00 is applied to journal entries", "only $10.00")
    # dropped when the request says so
    body["ledger_applications"] = []
    new = _ok(client.post(f"/api/payments/{new['id']}/replace", json=body))
    assert new["ledger_applications"] == [] and D(new["unapplied"]) == 100
    assert _customer_owes(client, db, cid) == -80

    check = _ok(_pay_bill(client, vid, 20, lines=[_on(owing, 20)]), 201)
    body = {"vendor_id": vid, "date": "2026-03-06", "amount": "20"}
    new = _ok(client.post(f"/api/bill-payments/{check['id']}/replace", json=body))
    assert D(str(new["ledger_applications"][0]["amount"])) == 20
    assert _owed_to(client, db, vid) == 0


@agree
def test_an_edited_entry_keeps_the_payment_or_is_refused(
    client, db_session, seed_accounts, seed_customer
):
    """An entry is rewritten in place, its lines new rows: the application
    follows its line, and a line whose amount would change stays."""
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    line = _owed(db, acc, cid)
    entry, first = db.get(Transaction, line.transaction_id), line.id
    entry.source_type = "manual"  # one made here, which the journal can edit
    db.commit()
    pay = _ok(_pay(client, cid, 20, lines=[_on(line, 20)]), 201)
    url = f"/api/journal/{entry.id}"

    def body(owed, *income):
        lines = [{"account_id": acc["1100"].id, "debit": str(owed)}]
        lines += [{"account_id": acc[n].id, "credit": str(a)} for n, a in income]
        return {"date": "2026-01-10", "description": "Opening balance", "lines": lines}

    _refused(
        client.put(url, json=body(25, ("4000", 25))),
        "A payment is applied to this entry's Accounts Receivable line",
    )
    assert _customer_owes(client, db, cid) == 0
    _ok(client.put(url, json=body(20, ("4000", 15), ("4100", 5))))
    db.expire_all()
    (row,) = db.query(PaymentLedgerApplication).all()
    assert row.payment_id == pay["id"] and row.line.transaction_id == entry.id
    assert (row.line.account_id, row.line.debit) == (acc["1100"].id, 20)
    assert db.get(TransactionLine, first) is None or first == row.transaction_line_id
    assert _customer_owes(client, db, cid) == 0
    # a void payment holds nothing: the edit goes through, its record with it
    _ok(client.post(f"/api/payments/{pay['id']}/void"))
    _ok(client.put(url, json=body(25, ("4000", 25))))
    assert db.query(PaymentLedgerApplication).count() == 0
    assert _customer_owes(client, db, cid) == 25


def test_the_name_a_payment_settled_under_stays(
    client, db_session, seed_accounts, seed_customer, vendor
):
    db, acc, cid, vid = db_session, seed_accounts, seed_customer.id, vendor.id
    owed, owing = _owed(db, acc, cid), _owing(db, acc, vid)
    _ok(_pay(client, cid, 20, lines=[_on(owed, 20)]), 201)
    _ok(_pay_bill(client, vid, 20, lines=[_on(owing, 20)]), 201)
    db.commit()  # this session's own transaction ends before the refusals
    owed_id, owing_id, entry_id = owed.id, owing.id, owing.transaction_id
    db.commit()
    for change in (
        lambda: setattr(db.get(TransactionLine, owed_id), "customer_id", None),
        lambda: setattr(db.get(TransactionLine, owed_id), "debit", D(19)),
        lambda: setattr(db.get(Transaction, entry_id), "vendor_id", None),
        lambda: db.delete(db.get(TransactionLine, owing_id)),
    ):
        change()
        with pytest.raises(HTTPException, match="is applied to this entry's Accounts"):
            db.flush()
        db.rollback()
    db.get(TransactionLine, owed_id).description = "another memo"
    db.commit()


# ── the cash basis ────────────────────────────────────────────────────────


@agree
def test_a_closed_period_keeps_its_figures(
    client, db_session, seed_accounts, seed_customer
):
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    q1 = "start_date=2026-01-01&end_date=2026-03-31"
    line = _owed(db, acc, cid)
    second = _owed(db, acc, cid, 30, reference="OB-2")
    inv = _invoice(client, cid, "2026-02-01", [{"rate": 80}])
    paid = _ok(_pay(client, cid, 100, [(inv["id"], 80)], [_on(line, 20)]), 201)
    spare = _ok(_pay(client, cid, 30), 201)

    def close(day):
        _ok(client.put("/api/settings", json={"closing_date": day}))

    before = {basis: _net(client, basis, q1) for basis in ("accrual", "cash")}
    assert before == {"accrual": 130, "cash": 160}
    close("2026-03-31")
    assert {b: _net(client, b, q1) for b in before} == before
    r = client.post(f"/api/payments/{paid['id']}/void")
    assert r.status_code in (400, 403, 409), r.text
    assert "clos" in str(r.json()["detail"]).lower()
    # filed as money on no document: it can't become the entry's now
    apply = f"/api/payments/{spare['id']}/apply"
    body = {"ledger_applications": [_on(second, 30)]}
    _refused(client.post(apply, json=body), "closed period", "move the closing date")
    assert {b: _net(client, b, q1) for b in before} == before
    _books_check(client)
    # opened, applied and closed again
    close("2026-02-28")
    _ok(client.post(apply, json=body))
    close("2026-03-31")
    assert _net(client, "cash", q1) == 130
    close("2026-02-28")
    _ok(client.post(f"/api/payments/{paid['id']}/void"))
    assert _net(client, "cash", q1) == 50
    close("2026-03-31")
    assert _net(client, "cash", q1) == 50
    assert _customer_owes(client, db, cid) == 100


@agree
def test_an_entry_that_counts_nothing_leaves_the_money_as_income(
    client, db_session, seed_accounts, seed_customer
):
    """A balance moved from one customer to another, and an opening balance on
    the accrual basis only, count nothing on the cash basis: money received
    on them is still income there, once."""
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    other = Customer(name="Other Customer", is_active=True)
    db.add(other)
    db.commit()
    ar = acc["1100"]
    moved = _entry(db, date(2026, 1, 5), (ar, 60, 0, cid), (ar, 0, 60, other.id))
    opening = _owed(db, acc, cid, 40, to="3000", basis="accrual")
    line = next(ln for ln in moved.lines if ln.debit)
    _ok(_pay(client, cid, 100, lines=[_on(line, 60), _on(opening, 40)]), 201)
    assert (_net(client, "accrual"), _net(client, "cash")) == (0, 100)
    db.expire_all()
    assert customer_balances(db, [cid]).get(cid, D(0)) == 0
    _books_check(client)


def test_entries_the_cash_basis_can_not_tell_are_refused(
    client, db_session, seed_accounts, seed_customer
):
    db, acc, cid = db_session, seed_accounts, seed_customer.id
    other = Customer(name="Other Customer", is_active=True)
    db.add(other)
    db.commit()
    accrual = _owed(db, acc, cid, basis="accrual")
    _refused(
        _pay(client, cid, 20, lines=[_on(accrual, 20)]), "one accounting basis only"
    )
    mixed = _entry(
        db,
        date(2026, 1, 5),
        (acc["1100"], 100, 0, cid),
        (acc["1100"], 0, 40, other.id),
        (acc["4000"], 0, 60, None),
    )
    line = next(ln for ln in mixed.lines if ln.debit)
    _refused(
        _pay(client, cid, 100, lines=[_on(line, 100)]),
        "Enter it as two journal entries",
    )
    assert db.query(Payment).count() == 0


# ── what is refused ───────────────────────────────────────────────────────


def test_what_can_not_be_applied_is_refused_in_words(
    client, db_session, seed_accounts, seed_customer, vendor
):
    db, acc, cid, vid = db_session, seed_accounts, seed_customer.id, vendor.id
    other = Customer(name="Other Customer", is_active=True)
    db.add(other)
    db.commit()
    line = _owed(db, acc, cid)
    income = _line(db, db.get(Transaction, line.transaction_id), acc["4000"])
    theirs = _owed(db, acc, other.id)
    nobody = _owed(db, acc, None)
    credit = _entry(
        db, date(2026, 1, 9), (acc["4000"], 5, 0, None), (acc["1100"], 0, 5, cid)
    )
    inv = _invoice(client, cid, "2026-02-01", [{"rate": 80}])
    billed = (
        db.query(TransactionLine)
        .join(Transaction, Transaction.id == TransactionLine.transaction_id)
        .filter(
            Transaction.source_type == "invoice",
            TransactionLine.account_id == acc["1100"].id,
        )
        .one()
    )
    for lines, words in (
        ([_on(line, 21)], "more than the $20.00 still open on journal entry OB-1"),
        ([_on(line, 15), _on(line, 15)], "$30.00 is more than the $20.00"),
        ([_on(line, 0)], "must be positive"),
        ([_on(income, 5)], "is not on Accounts Receivable"),
        ([_on(theirs, 20)], "names a different customer"),
        ([_on(nobody, 20)], "names no customer"),
        ([_on(_line(db, credit, acc["1100"]), 5)], "is a credit the customer holds"),
        ([_on(billed, 80)], "Apply the payment to the invoice itself"),
    ):
        _refused(_pay(client, cid, 100, lines=lines), words)
    _refused(
        _pay(client, cid, 90, [(inv["id"], 80)], [_on(line, 20)]),
        "only $10.00 of this payment is left",
    )
    missing = [{"transaction_line_id": 999999, "amount": "5"}]
    _refused(_pay(client, cid, 100, lines=missing), "not found", code=404)
    foreign = {"currency": "EUR", "exchange_rate": "1.1"}
    _refused(
        _pay(client, cid, 20, lines=[_on(line, 20)], **foreign),
        "This payment is in EUR",
        "only a payment in USD",
    )
    owing = _owing(db, acc, vid)
    unnamed = _owing(db, acc, None)
    _refused(_pay_bill(client, vid, 20, lines=[_on(unnamed, 20)]), "names no vendor")
    _refused(_pay_bill(client, vid, 20, lines=[_on(line, 20)]), "Accounts Payable")
    _refused(
        _pay_bill(client, vid, 20, lines=[_on(owing, 20)], **foreign),
        "This payment is in EUR",
    )
    assert db.query(Payment).count() == db.query(BillPayment).count() == 0
    assert db.query(PaymentLedgerApplication).count() == 0
    # a foreign payment kept as a credit, applied later: the same refusal
    pay = _ok(_pay(client, cid, 20, **foreign), 201)
    r = client.post(
        f"/api/payments/{pay['id']}/apply",
        json={"ledger_applications": [_on(line, 20)]},
    )
    _refused(r, "This payment is in EUR")


@pytest.mark.parametrize("role, code", [("bookkeeper", 201), ("readonly", 403)])
def test_who_may_apply_one(
    client, db_session, seed_accounts, seed_customer, role, code
):
    """The API tokens that may apply a payment to an invoice, no others."""
    line = _owed(db_session, seed_accounts, seed_customer.id)
    token = _ok(client.post("/api/tokens", json={"label": "t", "role": role}), 201)
    pay = _ok(_pay(client, seed_customer.id, 10), 201)
    client.post("/api/auth/logout")
    client.headers["Authorization"] = f"Bearer {token['token']}"
    made = _pay(client, seed_customer.id, 10, lines=[_on(line, 10)])
    assert made.status_code == code, made.text
    body = {"ledger_applications": [_on(line, 10)]}
    r = client.post(f"/api/payments/{pay['id']}/apply", json=body)
    assert r.status_code == (200 if code == 201 else code), r.text


# ── what is said of it ────────────────────────────────────────────────────


@agree
def test_the_statement_and_the_activity_say_what_was_paid(
    client, db_session, seed_accounts, seed_customer
):
    from app.routes.reports.receivables import statement_activity

    db, acc, cid = db_session, seed_accounts, seed_customer.id
    line = _owed(db, acc, cid)
    pay = _ok(_pay(client, cid, 50, lines=[_on(line, 20)]), 201)
    lines = statement_activity(db, db.get(Customer, cid), LATER)["lines"]
    assert [D(ln["amount"]) for ln in lines] == [20, -50]
    said = lines[1]["description"]
    assert "$20.00 applied to journal entry OB-1" in said
    assert "$30.00 not applied to an invoice yet" in said
    events = _ok(client.get(f"/api/activity?type=payment&id={pay['id']}"))
    assert "$20.00 applied to journal entry OB-1" in str(events)


# ── two at once ───────────────────────────────────────────────────────────


def _books(engine):
    """One customer who owes 20.00 by a journal line, and three payments of
    20.00; {what: id}."""
    from app.database import Base

    Base.metadata.create_all(engine)
    Local = sessionmaker(bind=engine, autoflush=False)
    with Local() as db:
        ar = Account(
            account_number="1100",
            name="Accounts Receivable",
            account_type=AccountType.ASSET,
        )
        income = Account(
            account_number="4000", name="Sales", account_type=AccountType.INCOME
        )
        customer = Customer(name="Test Customer")
        db.add_all([ar, income, customer])
        db.flush()
        txn = Transaction(date=date(2026, 1, 10), source_type="manual")
        db.add(txn)
        db.flush()
        line = TransactionLine(
            transaction_id=txn.id, account_id=ar.id, debit=20, customer_id=customer.id
        )
        db.add_all(
            [
                line,
                TransactionLine(transaction_id=txn.id, account_id=income.id, credit=20),
            ]
        )
        pays = [
            Payment(customer_id=customer.id, date=date(2026, 3, 5), amount=20)
            for _ in range(2)
        ]
        db.add_all(pays)
        db.commit()
        return Local, line.id, [p.id for p in pays], customer.id


class _Asked:
    def __init__(self, line_id, amount):
        self.transaction_line_id, self.amount = line_id, D(amount)


def _race(engine):
    Local, line_id, pays, customer_id = _books(engine)
    together, results = threading.Barrier(2), []

    def settle(payment_id):
        with Local() as db:
            payment = db.get(Payment, payment_id)
            db.commit()
            together.wait(10)
            try:
                la.apply(db, payment, [_Asked(line_id, "20")])
                db.commit()
                results.append(200)
            except HTTPException as exc:
                db.rollback()
                results.append(exc.status_code)

    threads = [threading.Thread(target=settle, args=(i,)) for i in pays]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == [200, 400]
    with engine.connect() as conn:
        b = defs.customer_balance.c
        row = conn.execute(sa.select(b.journal_lines, b.unapplied_payments)).one()
    assert tuple(row) == (0, 20)


def test_two_payments_at_once_settle_a_line_once(tmp_path):
    from app.database import enable_sqlite_tuning

    engine = sa.create_engine(
        _url(tmp_path / "books.db"), connect_args={"check_same_thread": False}
    )
    enable_sqlite_tuning(engine)
    try:
        _race(engine)
    finally:
        engine.dispose()


def test_the_same_on_postgresql(postgres_url):  # noqa: F811
    engine = sa.create_engine(postgres_url)
    try:
        _race(engine)
        _figures(engine)
    finally:
        engine.dispose()


def _figures(engine):
    """The views on this engine, before and after a void, by plain SQL: the
    figures follow whoever writes the rows."""
    left, line, cash = (
        defs.payment_remaining.c,
        defs.receivable_line.c,
        defs.cash_unapplied.c,
    )
    with engine.begin() as conn:
        conn.execute(sa.text("DELETE FROM payment_ledger_applications"))
        pid = conn.execute(sa.text("SELECT MIN(id) FROM payments")).scalar()
        lid = conn.execute(sa.select(line.transaction_line_id)).scalar()
        conn.execute(
            sa.text(
                "INSERT INTO transactions (id, date, source_type, source_id) "
                "VALUES (900, '2026-03-05', 'payment', :p)"
            ),
            {"p": pid},
        )
        conn.execute(
            sa.text("UPDATE payments SET transaction_id = 900 WHERE id = :p"),
            {"p": pid},
        )

        def read():
            return (
                conn.execute(
                    sa.select(left.unapplied).where(left.payment_id == pid)
                ).scalar(),
                conn.execute(sa.select(line.remaining)).scalar(),
                conn.execute(sa.select(sa.func.sum(cash.cents))).scalar(),
            )

        assert read() == (20, 20, 2000)
        conn.execute(
            sa.insert(PaymentLedgerApplication.__table__).values(
                payment_id=pid, transaction_line_id=lid, amount=15
            )
        )
        assert read() == (5, 5, 500)
        conn.execute(
            sa.text("UPDATE payments SET is_voided = true WHERE id = :p"), {"p": pid}
        )
        assert read() == (0, 20, None)


# ── the migration ─────────────────────────────────────────────────────────

REVISION, BEFORE = "d1288a5c0b31", "c1843e7a4b20"
TABLES = {
    PaymentLedgerApplication.__tablename__,
    BillPaymentLedgerApplication.__tablename__,
}


def _walk(url):
    engine = sa.create_engine(url)

    def tables():
        return TABLES & set(sa.inspect(engine).get_table_names())

    def views():
        with engine.connect() as conn:
            return {name for kind, name in defs._installed(conn) if kind == "view"}

    try:
        command.upgrade(_cfg(url), BEFORE)
        assert tables() == set() == views()
        command.upgrade(_cfg(url), "head")
        assert tables() == TABLES
        assert views() == set(defs.definitions(engine.dialect.name))
        insp = sa.inspect(engine)
        for table in TABLES:
            keys = {
                k["referred_table"]: k["options"].get("ondelete")
                for k in insp.get_foreign_keys(table)
            }
            assert keys.pop("transaction_lines") == "RESTRICT"
            assert list(keys.values()) == ["CASCADE"]
            indexed = {i["column_names"][0] for i in insp.get_indexes(table)}
            assert "transaction_line_id" in indexed and len(indexed) == 3
        command.downgrade(_cfg(url), BEFORE)
        assert tables() == set() == views()
        command.upgrade(_cfg(url), REVISION)
        assert tables() == TABLES
    finally:
        engine.dispose()


def test_the_migration_up_and_down(tmp_path):
    _walk(_url(tmp_path / "books.db"))


def test_the_migration_up_and_down_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)


def test_an_invoice_alone_reads_as_before(
    client, db_session, seed_accounts, seed_customer
):
    """Books with no such application: one field more in the answer, empty."""
    inv = _invoice(client, seed_customer.id, "2026-02-01", [{"rate": 80}])
    pay = _ok(_pay(client, seed_customer.id, 100, [(inv["id"], 80)]), 201)
    assert pay["ledger_applications"] == [] and D(pay["unapplied"]) == 20
    assert db_session.get(Invoice, inv["id"]).balance_due == 0
    assert _customer_owes(client, db_session, seed_customer.id) == -20
