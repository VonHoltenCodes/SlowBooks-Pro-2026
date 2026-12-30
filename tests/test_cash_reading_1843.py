"""The cash basis is the same entries read another way (#1843): nothing is
written for it, so nothing can be left behind when a document changes. What a
closed period was filed with stays as it was filed.

`cash_reading_agrees` (conftest.py) works every test's cash basis out a second
time, in Python, and holds the database's answer to it."""

from datetime import date
from decimal import Decimal as D

import pytest
import sqlalchemy as sa
from alembic import command
from sqlalchemy.orm import Session

from app.models.payments import Payment
from app.models.transactions import (
    BASIS_CASH,
    LEDGER_BASIS_OPTION,
    READ_ALL,
    READ_CASH,
    Transaction,
    TransactionLine,
)
from app.services import cash_filing
from app.services.books_check import books_check
from tests.test_cash_basis import _invoice, _payment
from tests.test_customer_refunds_1840 import _refund
from tests.test_migration_brokerage_1696 import _cfg, _url
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

pytestmark = pytest.mark.usefixtures("cash_reading_agrees")

CLOSE = "2026-03-31"


def _ok(r, codes=(200, 201)):
    assert r.status_code in codes, r.text
    return r.json()


def _close(client, day=CLOSE):
    _ok(client.put("/api/settings", json={"closing_date": day}))


def _cash(client, start, end):
    """{account number: amount} of the cash-basis Profit & Loss."""
    pl = _ok(
        client.get(
            "/api/reports/profit-loss",
            params={"start_date": start, "end_date": end, "basis": "cash"},
        )
    )
    return {
        row["account_number"]: D(str(row["amount"]))
        for section in ("income", "cogs", "expenses")
        for row in pl[section]
        if row["amount"]
    }


def _q1(client):
    return _cash(client, "2026-01-01", CLOSE)


def _q2(client):
    return _cash(client, "2026-04-01", "2026-06-30")


def _on_cash(db, accounts, number):
    """An account's cash-basis balance over every date, credits first."""
    db.expire_all()
    lines = (
        db.query(TransactionLine)
        .filter(TransactionLine.account_id == accounts[number].id)
        .execution_options(**{LEDGER_BASIS_OPTION: READ_CASH})
    )
    return sum((D(str(ln.credit)) - D(str(ln.debit)) for ln in lines), D(0))


def _stored(db, entry=None):
    """[(id, entry, account, debit, credit)] of the cash lines on file."""
    db.expire_all()
    q = db.query(TransactionLine).filter(TransactionLine.basis == BASIS_CASH)
    if entry is not None:
        q = q.filter(TransactionLine.transaction_id == entry)
    return [
        (ln.id, ln.transaction_id, ln.account_id, D(str(ln.debit)), D(str(ln.credit)))
        for ln in q.order_by(TransactionLine.id).execution_options(
            **{LEDGER_BASIS_OPTION: READ_ALL}
        )
    ]


def _older(db, entry, invoice_id, figures):
    """The cash lines an older version wrote: {account: credits less debits}."""
    for account, net in figures.items():
        db.add(
            TransactionLine(
                transaction_id=entry,
                account_id=account.id,
                debit=max(-D(str(net)), D(0)),
                credit=max(D(str(net)), D(0)),
                basis=BASIS_CASH,
                recognizes_invoice_id=invoice_id,
            )
        )
    db.commit()


def _entry(db, payment):
    return db.get(Payment, payment["id"]).transaction_id


def _filed(db, entry):
    db.expire_all()
    return db.get(Transaction, entry).cash_lines_filed


def _row(db):
    db.expire_all()
    rows = {r["key"]: r for r in books_check(db, date(2027, 12, 31))["rows"]}
    return rows["cash_basis_lines"]


def _move_to_labor(client, accounts, invoice, rate):
    """The invoice's one line, now an item sold to another income account."""
    item = _ok(
        client.post(
            "/api/items",
            json={
                "name": "Labor",
                "item_type": "service",
                "rate": 1,
                "income_account_id": accounts["4100"].id,
            },
        )
    )
    line = {"description": "moved", "quantity": 1, "rate": rate, "item_id": item["id"]}
    _ok(client.put(f"/api/invoices/{invoice['id']}", json={"lines": [line]}))


# ── worked out, not written ──────────────────────────────────────────────


def test_nothing_is_written_and_every_reader_has_it(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}], 0.1)
    pay = _payment(client, seed_customer.id, "2026-03-10", 55, [(inv["id"], 55)])
    _payment(client, seed_customer.id, "2026-03-11", 20)
    assert _stored(db_session) == []
    assert _q1(client) == {"4000": 50, "4950": 20}
    _ok(client.post(f"/api/payments/{pay['id']}/void"))
    assert _stored(db_session) == []
    assert _q1(client) == {"4950": 20}


def test_a_change_is_read_at_once_in_the_same_transaction(
    client, db_session, seed_accounts, seed_customer
):
    """The reading is kept for the length of a report, never past a write."""
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}])
    pay = _payment(client, seed_customer.id, "2026-03-10", 100, [(inv["id"], 100)])
    assert _on_cash(db_session, seed_accounts, "4000") == 100
    assert "cash_reading" in db_session.connection().info
    assert _on_cash(db_session, seed_accounts, "4000") == 100
    db_session.commit()  # a savepoint of its own for what is undone below
    db_session.execute(
        sa.text("UPDATE payment_allocations SET amount = 60 WHERE payment_id = :p"),
        {"p": pay["id"]},
    )
    assert _on_cash(db_session, seed_accounts, "4000") == 60
    db_session.rollback()
    assert _on_cash(db_session, seed_accounts, "4000") == 100


def test_a_journal_entry_for_the_cash_basis_only_is_read_as_typed(
    client, db_session, seed_accounts, seed_customer
):
    def entry(basis, amount):
        return _ok(
            client.post(
                "/api/journal",
                json={
                    "date": "2026-03-05",
                    "description": "adjusting",
                    "basis": basis,
                    "lines": [
                        {
                            "account_id": seed_accounts["1400"].id,
                            "debit": amount,
                            "credit": "0",
                        },
                        {
                            "account_id": seed_accounts["4000"].id,
                            "debit": "0",
                            "credit": amount,
                        },
                    ],
                },
            )
        )

    typed = entry("cash", "7.00")
    entry("accrual", "900.00")
    assert _q1(client) == {"4000": 7}
    # closing the period, or opening it, does nothing to it
    before = _stored(db_session)
    _close(client)
    assert _stored(db_session) == before and _filed(db_session, typed["id"]) is None
    _close(client, "")
    assert _q1(client) == {"4000": 7}


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_odd_amounts_out_of_order_agree_with_the_second_opinion(
    client, db_session, seed_accounts, seed_customer, seed
):
    """Lines of the same size, so the odd cent has to be placed; payments
    entered out of the order of their dates, voided, on several documents and
    with money left over; invoices changed while part paid; bills alike."""
    from random import Random

    from tests.test_cash_basis import _bill, _bill_payment, _item, _vendor

    pick = Random(seed)
    cust, vendor = seed_customer.id, _vendor(client)["id"]
    items = [_item(client, f"Kind {n}", n)["id"] for n in ("4000", "4100", "4200")]
    costs = [seed_accounts[n].id for n in ("6000", "6100", "6200")]

    def day(month=0):
        return f"2026-{pick.randint(2, 5) + month:02d}-{pick.randint(1, 28):02d}"

    def sale():
        size = D(pick.randint(101, 999)) / 100
        return [{"rate": float(size), "item_id": i} for i in items]

    invoices = [
        _invoice(client, cust, "2026-02-01", sale(), pick.choice([0, 0.0725]))
        for _ in range(4)
    ]
    size = pick.randint(101, 999) / 100
    bill = _bill(
        client, vendor, "2026-02-01", [{"rate": size, "account_id": a} for a in costs]
    )
    left = {i["id"]: D(str(i["total"])) for i in invoices}
    owed = D(str(bill["total"]))
    made = []
    for _ in range(12):
        allocations = []
        for i in pick.sample(sorted(left), 2):
            part = min(left[i], D(pick.randint(1, 900)) / 100)
            if part > 0:
                allocations.append((i, part))
                left[i] -= part
        over = pick.choice([D(0), D(0), D("0.07")])
        total = sum((a for _i, a in allocations), over)
        if total:
            made.append(
                (_payment(client, cust, day(), total, allocations), allocations)
            )
        part = min(owed, D(pick.randint(1, 400)) / 100)
        if part > 0:
            _bill_payment(client, vendor, day(), part, [(bill["id"], part)])
            owed -= part
    for payment, _allocations in pick.sample(made, 2):
        _ok(client.post(f"/api/payments/{payment['id']}/void"))
    # what is on an invoice changes under its payments; its total does not
    one = invoices[0]
    rates = [ln["rate"] for ln in one["lines"]]
    _ok(
        client.put(
            f"/api/invoices/{one['id']}",
            json={
                "lines": [
                    {"description": "x", "quantity": 1, "rate": r, "item_id": i}
                    for r, i in zip(rates, [items[1], items[1], items[0]])
                ]
            },
        )
    )
    # `cash_reading_agrees` compares every entry when the test ends


# ── what an older version left on file ───────────────────────────────────


def test_an_older_versions_lines_are_not_read_and_are_named(
    client, db_session, seed_accounts, seed_customer
):
    a = seed_accounts
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}], 0.1)
    pay = _payment(client, seed_customer.id, "2026-03-10", 55, [(inv["id"], 55)])
    entry = _entry(db_session, pay)
    # as it would write them today: nothing to say
    _older(db_session, entry, inv["id"], {a["1100"]: -55, a["4000"]: 50, a["2200"]: 5})
    assert _q1(client) == {"4000": 50}
    row = _row(db_session)
    assert row["status"] == "pass" and row["documents"] == []

    # one that says something else is not used either, and is named
    _older(db_session, entry, inv["id"], {a["4000"]: 1, a["2200"]: -1})
    assert _q1(client) == {"4000": 50}
    row = _row(db_session)
    assert row["status"] == "pass" and row["difference"] == 0
    assert [(d["type"], d["id"], d["amount"]) for d in row["documents"]] == [
        ("payment", pay["id"], 1.0)
    ]
    assert "One entry" not in row["sentence"]
    assert "1 entry reads differently" in row["sentence"]
    assert "nothing to fix" in row["sentence"]

    # voided, it comes to nothing either way
    _ok(client.post(f"/api/payments/{pay['id']}/void"))
    assert _row(db_session)["documents"] == []


def test_an_entry_with_no_account_to_stand_on_is_named(
    client, db_session, seed_accounts, seed_customer
):
    _payment(client, seed_customer.id, "2026-03-10", 80)
    db_session.execute(sa.text("DELETE FROM accounts WHERE account_number = '4950'"))
    db_session.execute(
        sa.text("DELETE FROM settings WHERE key LIKE 'system_account_%'")
    )
    db_session.commit()
    row = _row(db_session)
    assert row["status"] == "difference" and len(row["documents"]) == 1
    # opening the books makes the account again
    cash_filing.bring_up_to_date(db_session)
    assert _row(db_session)["status"] == "pass"
    assert _q1(client) == {"4950": 80}


# ── what writing the lines got wrong ─────────────────────────────────────


def test_a_prepayment_in_another_currency_leaves_unapplied_cash_whole(
    client, db_session, seed_accounts, seed_customer
):
    """100 euros received at 1.20 and applied to an invoice at 1.10: the
    lines written when it was applied moved 110 of the 120 out of Unapplied
    Cash, and the 10 stayed there for good."""
    _ok(client.put("/api/settings", json={"multi_currency_enabled": "true"}))
    eur = {"currency": "EUR"}
    pay = _ok(
        client.post(
            "/api/payments",
            json={
                "customer_id": seed_customer.id,
                "date": "2026-03-01",
                "amount": 100,
                "allocations": [],
                "exchange_rate": "1.2",
                **eur,
            },
        )
    )
    inv = _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": seed_customer.id,
                "date": "2026-03-02",
                "exchange_rate": "1.1",
                "lines": [{"description": "x", "quantity": 1, "rate": 100}],
                **eur,
            },
        )
    )
    _ok(
        client.post(
            f"/api/payments/{pay['id']}/apply",
            json={"allocations": [{"invoice_id": inv["id"], "amount": 100}]},
        )
    )
    q1 = _q1(client)
    assert q1.get("4950", 0) == 0 and q1["4000"] == 110
    assert _on_cash(db_session, seed_accounts, "1100") == 0


def test_a_refund_in_cents_takes_its_income_back(
    client, db_session, seed_accounts, seed_customer
):
    """Three lines alike and a refund of one cent: every line's share rounds
    to nothing, and the cent still has to come from somewhere."""
    memo = _ok(
        client.post(
            "/api/credit-memos",
            json={
                "customer_id": seed_customer.id,
                "date": "2026-03-01",
                "lines": [
                    {"description": f"part {i}", "quantity": 1, "rate": 10}
                    for i in range(3)
                ],
            },
        )
    )
    _ok(_refund(client, memo, seed_accounts["1000"], "0.01"))
    assert sum(_q1(client).values()) == D("-0.01")


def test_a_discount_keeps_its_invoices_class_when_the_invoice_changes(
    client, db_session, seed_accounts, seed_customer
):
    """The lines rewritten after an edit left the discount's class off."""
    from tests.test_payment_terms_664 import (
        TWO_TEN,
        _account_id,
        _receive_one,
        _term,
    )

    _term(client, **TWO_TEN)
    made = _ok(client.post("/api/classes", json={"name": "North Crew"}))
    line = {"description": "Svc", "quantity": 1, "rate": 500}
    inv = _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": seed_customer.id,
                "date": "2026-10-05",
                "terms": "2% 10 Net 30",
                "class_id": made["id"],
                "lines": [line],
            },
        )
    )
    account = _account_id(db_session, "4900")
    _ok(_receive_one(client, seed_customer.id, inv["id"], "490", "10", account))

    def classes():
        db_session.expire_all()
        return {
            ln.class_id
            for ln in db_session.query(TransactionLine)
            .join(Transaction, Transaction.id == TransactionLine.transaction_id)
            .filter(
                TransactionLine.basis == BASIS_CASH,
                Transaction.source_type == "credit_memo",
            )
            .execution_options(**{LEDGER_BASIS_OPTION: READ_CASH})
        }

    assert classes() == {made["id"]}
    lines = [{**line, "description": "changed"}]
    _ok(client.put(f"/api/invoices/{inv['id']}", json={"lines": lines}))
    assert classes() == {made["id"]}


# ── a closed period ──────────────────────────────────────────────────────


def test_closing_files_what_was_read_once(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}], 0.1)
    pay = _payment(client, seed_customer.id, "2026-03-10", 55, [(inv["id"], 55)])
    later = _payment(client, seed_customer.id, "2026-04-10", 11, [(inv["id"], 11)])
    before = _q1(client)
    _close(client)
    assert _q1(client) == before == {"4000": 50}
    entry = _entry(db_session, pay)
    filed = _stored(db_session)
    assert {row[1] for row in filed} == {entry}, "only the closed period's"
    assert _filed(db_session, entry) == date(2026, 3, 31)
    assert _filed(db_session, _entry(db_session, later)) is None

    # later still: the first stay the very rows they were, April is added
    _close(client, "2026-04-30")
    assert _stored(db_session, entry) == filed
    assert len(_stored(db_session)) > len(filed)
    assert _q2(client) == {"4000": 10}
    assert "2 entries keep the cash-basis lines filed" in _row(db_session)["sentence"]
    # and opening the books again writes nothing
    everything = _stored(db_session)
    assert cash_filing.bring_up_to_date(db_session) == 0
    assert _stored(db_session) == everything


def test_an_older_versions_lines_in_a_closed_period_stay_as_filed(
    client, db_session, seed_accounts, seed_customer
):
    """What was on file when the period was closed is what it reads, cent for
    cent, though the rule would say otherwise now."""
    a = seed_accounts
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}], 0.1)
    pay = _payment(client, seed_customer.id, "2026-03-10", 55, [(inv["id"], 55)])
    entry = _entry(db_session, pay)
    _older(db_session, entry, inv["id"], {a["1100"]: -55, a["4000"]: 51, a["2200"]: 4})
    # an upgraded file: closed before this version, marked by its migration
    db_session.execute(
        sa.text("INSERT INTO settings (key, value) VALUES ('closing_date', :d)"),
        {"d": CLOSE},
    )
    db_session.execute(
        sa.update(Transaction)
        .where(Transaction.id == entry)
        .values(cash_lines_filed=date(2026, 3, 31))
    )
    db_session.commit()
    rows = _stored(db_session)
    assert cash_filing.bring_up_to_date(db_session) == 0
    assert _stored(db_session) == rows
    assert _q1(client) == {"4000": 51}
    assert _row(db_session)["documents"] == []

    # the rest of the invoice is paid after the close: the whole is right
    _payment(client, seed_customer.id, "2026-04-10", 55, [(inv["id"], 55)])
    assert _q1(client) == {"4000": 51} and _q2(client) == {"4000": 49}
    assert _on_cash(db_session, a, "2200") == 10
    assert _on_cash(db_session, a, "1100") == 0


def test_a_payment_after_the_close_on_an_earlier_invoice_is_worked_out(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}])
    _close(client)
    _payment(client, seed_customer.id, "2026-04-10", 100, [(inv["id"], 100)])
    assert _stored(db_session) == []
    assert _q1(client) == {} and _q2(client) == {"4000": 100}


def test_an_invoice_changed_after_the_close_moves_only_the_open_days(
    client, db_session, seed_accounts, seed_customer
):
    """An invoice of 100, 50 of it paid in the closed period; reclassified
    since then. The filed half stays on its account, the next payment brings
    the invoice to what it says now."""
    inv = _invoice(client, seed_customer.id, "2026-04-02", [{"rate": 100}])
    _payment(client, seed_customer.id, "2026-03-10", 50, [(inv["id"], 50)])
    _close(client)
    filed = _stored(db_session)
    _move_to_labor(client, seed_accounts, inv, 100)
    assert _q1(client) == {"4000": 50} and _stored(db_session) == filed
    assert _q2(client) == {}
    _payment(client, seed_customer.id, "2026-04-10", 50, [(inv["id"], 50)])
    assert _q1(client) == {"4000": 50} and _stored(db_session) == filed
    assert _q2(client) == {"4000": -50, "4100": 100}


def test_a_payment_voided_under_the_override_reverses_what_was_filed(
    client, db_session, seed_accounts, seed_customer
):
    from app.services.settings_service import set_setting

    a = seed_accounts
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}], 0.1)
    pay = _payment(client, seed_customer.id, "2026-03-10", 55, [(inv["id"], 55)])
    _older(
        db_session,
        _entry(db_session, pay),
        inv["id"],
        {a["1100"]: -55, a["4000"]: 50, a["2200"]: 5},
    )
    _close(client)
    filed = _stored(db_session)
    refused = client.post(f"/api/payments/{pay['id']}/void")
    assert refused.status_code == 403, refused.text
    set_setting(db_session, "closing_date_no_password", "warn")
    db_session.commit()
    _ok(
        client.post(
            f"/api/payments/{pay['id']}/void",
            headers={"X-Closing-Date-Password": "confirm"},
        )
    )
    rows = _stored(db_session)
    assert rows[: len(filed)] == filed and len(rows) == 2 * len(filed)
    assert _q1(client) == {}
    # opened again, both come to nothing without them
    _close(client, "")
    assert _q1(client) == {} and _stored(db_session) == rows


def test_a_payment_posted_into_the_closed_period_is_filed_as_it_is_posted(
    client, db_session, seed_accounts, seed_customer
):
    from app.services.settings_service import set_setting

    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}])
    _close(client)
    set_setting(db_session, "closing_date_no_password", "warn")
    db_session.commit()
    body = {
        "customer_id": seed_customer.id,
        "date": "2026-03-15",
        "amount": 40,
        "allocations": [{"invoice_id": inv["id"], "amount": 40}],
    }
    assert client.post("/api/payments", json=body).status_code == 403
    pay = _ok(
        client.post(
            "/api/payments", json=body, headers={"X-Closing-Date-Password": "confirm"}
        )
    )
    entry = _entry(db_session, pay)
    assert _filed(db_session, entry) == date(2026, 3, 31)
    assert len(_stored(db_session, entry)) == 2
    assert _q1(client) == {"4000": 40}


def test_a_closing_date_moved_back_works_the_days_out_again(
    client, db_session, seed_accounts, seed_customer
):
    inv = _invoice(client, seed_customer.id, "2026-04-01", [{"rate": 100}])
    pay = _payment(client, seed_customer.id, "2026-03-10", 100, [(inv["id"], 100)])
    _close(client)
    entry, filed = _entry(db_session, pay), _stored(db_session)
    _move_to_labor(client, seed_accounts, inv, 100)
    assert _q1(client) == {"4000": 100}, "closed: as filed"
    _close(client, "2026-02-28")
    assert _filed(db_session, entry) is None
    assert _stored(db_session) == filed, "still on file, not read"
    assert _q1(client) == {"4100": 100}
    # closed again, it is filed as it reads now
    _close(client)
    assert _q1(client) == {"4100": 100}
    assert _filed(db_session, entry) == date(2026, 3, 31)


def test_a_closed_quarters_sales_tax_agrees_with_its_filed_lines(
    client, db_session, seed_accounts, seed_customer
):
    a = seed_accounts
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}], 0.1)
    pay = _payment(client, seed_customer.id, "2026-03-10", 55, [(inv["id"], 55)])
    _older(
        db_session,
        _entry(db_session, pay),
        inv["id"],
        {a["1100"]: -55, a["4000"]: 51, a["2200"]: 4},
    )
    db_session.execute(
        sa.update(Transaction)
        .where(Transaction.id == _entry(db_session, pay))
        .values(cash_lines_filed=date(2026, 3, 31))
    )
    db_session.commit()
    _payment(client, seed_customer.id, "2026-04-10", 55, [(inv["id"], 55)])

    def tax(start, end):
        r = _ok(
            client.get(
                f"/api/reports/sales-tax?start_date={start}&end_date={end}&basis=cash"
            )
        )
        return D(str(r["total_tax"]))

    assert tax("2026-01-01", CLOSE) == 4
    assert tax("2026-04-01", "2026-06-30") == 6


# ── an existing file, on both engines ────────────────────────────────────

BOOKS = (
    "INSERT INTO accounts (id, account_number, name, account_type, is_active)"
    " VALUES (1000, '9100', 'Test Bank', 'ASSET', {t})",
    "INSERT INTO customers (id, name, is_active) VALUES (1, 'Acme Fence', {t})",
    "INSERT INTO invoices (id, invoice_number, customer_id, date, status, total,"
    " tax_rate, tax_amount, subtotal) VALUES"
    " (1, '1001', 1, '2026-03-01', 'PARTIAL', 100, 0, 0, 100)",
    "INSERT INTO transactions (id, date, description, source_type, source_id)"
    " VALUES (1, '2026-03-01', 'i', 'invoice', 1),"
    " (2, '2026-03-05', 'p', 'payment', 1), (3, '2026-04-05', 'p', 'payment', 2)",
    "INSERT INTO payments (id, customer_id, date, amount, is_voided, transaction_id)"
    " VALUES (1, 1, '2026-03-05', 40, {f}, 2), (2, 1, '2026-04-05', 30, {f}, 3)",
    "INSERT INTO payment_allocations (id, payment_id, invoice_id, amount,"
    " from_remainder) VALUES (1, 1, 1, 40, {f}), (2, 2, 1, 30, {f})",
    "INSERT INTO settings (key, value) VALUES ('closing_date', '2026-03-31')",
)
LINES = (  # entry, account, debit, credit, basis, invoice
    (1, "1100", 100, 0, "accrual", None),
    (1, "4000", 0, 100, "accrual", None),
    (2, "9100", 40, 0, "both", None),
    (2, "1100", 0, 40, "both", None),
    (2, "1100", 40, 0, "cash", None),
    (2, "4000", 0, 41, "cash", 1),  # filed a dollar off, and closed
    (2, "4100", 1, 0, "cash", 1),
    (3, "9100", 30, 0, "both", None),
    (3, "1100", 0, 30, "both", None),
    (3, "1100", 30, 0, "cash", None),
    (3, "4100", 0, 30, "cash", 1),  # wrong, and open: nobody reads it
)


def _walk(url):
    engine = sa.create_engine(url)
    yes, no = ("1", "0") if engine.dialect.name == "sqlite" else ("true", "false")
    try:
        command.upgrade(_cfg(url), "b1843d0c5a71")
        with engine.begin() as conn:
            for number, kind in (
                ("1100", "ASSET"),
                ("4000", "INCOME"),
                ("4100", "INCOME"),
            ):
                if not conn.scalar(
                    sa.text("SELECT 1 FROM accounts WHERE account_number = :n"),
                    {"n": number},
                ):
                    conn.execute(
                        sa.text(
                            "INSERT INTO accounts (id, account_number, name,"
                            f" account_type, is_active) VALUES (:i, :n, :n, '{kind}', {yes})"
                        ),
                        {"i": int(number), "n": number},
                    )
            for sql in BOOKS:
                conn.execute(sa.text(sql.format(t=yes, f=no)))
            for entry, account, debit, credit, basis, invoice in LINES:
                conn.execute(
                    sa.text(
                        "INSERT INTO transaction_lines (transaction_id, account_id,"
                        " debit, credit, basis, recognizes_invoice_id) SELECT :t, id,"
                        " :d, :c, :b, :i FROM accounts WHERE account_number = :a"
                    ),
                    {
                        "t": entry,
                        "a": account,
                        "d": debit,
                        "c": credit,
                        "b": basis,
                        "i": invoice,
                    },
                )
        command.upgrade(_cfg(url), "head")

        def read(db):
            from app.models.accounts import Account

            rows = (
                db.query(
                    TransactionLine.transaction_id,
                    Account.account_number,
                    sa.func.sum(TransactionLine.credit - TransactionLine.debit),
                )
                .join(Account, Account.id == TransactionLine.account_id)
                .group_by(TransactionLine.transaction_id, Account.account_number)
                .execution_options(**{LEDGER_BASIS_OPTION: READ_CASH})
            )
            return {(t, a): D(str(n)).quantize(D("0.01")) for t, a, n in rows if n}

        with Session(engine) as db:
            assert dict(db.query(Transaction.id, Transaction.cash_lines_filed)) == {
                1: None,
                2: date(2026, 3, 31),
                3: None,
            }
            assert read(db) == {
                (2, "9100"): -40,
                (2, "4000"): 41,
                (2, "4100"): -1,
                (3, "9100"): -30,
                (3, "4000"): 29,
                (3, "4100"): 1,
            }
            # kept through a second question, and let go of by a write
            db.execute(
                sa.text("UPDATE payment_allocations SET amount = 20 WHERE id = 2")
            )
            assert read(db)[(3, "4000")] == 19
            db.rollback()
            assert read(db)[(3, "4000")] == 29
        command.downgrade(_cfg(url), "b1843d0c5a71")
        columns = {c["name"] for c in sa.inspect(engine).get_columns("transactions")}
        assert "cash_lines_filed" not in columns
    finally:
        engine.dispose()


def test_an_upgraded_file_keeps_its_closed_period(tmp_path):
    _walk(_url(tmp_path / "books.db"))


def test_the_same_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)


def test_a_statement_that_writes_is_never_pointed_at_the_reading(db_session):
    from app.services.cash_basis import reading

    """Only what reads is given the reading. A write that names the ledger's
    table goes to the table, whatever options ride on it."""
    seen = []

    @sa.event.listens_for(db_session.get_bind(), "before_cursor_execute")
    def _note(conn, cursor, statement, parameters, context, executemany):
        seen.append(statement)

    try:
        db_session.execute(
            sa.text(
                "UPDATE transaction_lines SET description = description WHERE 1 = 0"
            ),
            execution_options=reading(READ_CASH),
        )
    finally:
        sa.event.remove(db_session.get_bind(), "before_cursor_execute", _note)
    written = [s for s in seen if s.lstrip().upper().startswith("UPDATE")]
    assert written and all("transaction_lines" in s for s in written)
    assert not any("sbp_cash" in s for s in written)


def test_the_reading_has_every_column_of_the_ledger():
    """A statement on the cash basis reads the reading wherever it names
    transaction_lines, so the reading carries every column the table does,
    in the table's order. A column added to the table and not to the reading
    stops every cash report with "no such column" (#1908 found it)."""
    from app.db_definitions import cash_ledger
    from app.models.transactions import TransactionLine

    assert [c.name for c in cash_ledger.columns] == [
        c.name for c in TransactionLine.__table__.columns
    ]
