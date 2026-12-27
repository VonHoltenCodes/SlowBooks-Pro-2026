"""One definition per figure (#1843): what a customer owes, what is owed a
vendor, what is left of a document, an account's balance and an item's count
are each worked out once, by a view in the database. Every screen that shows
one reads it, a statement's last line is the balance on the page, and Books
Check holds every stored figure to its definition, document by document.

Whether the app's own postings keep the stored figures right is asked over
many other files too: see the `figures_agree` fixture in conftest.py."""

import json
import shutil
import subprocess
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import text

from app import db_definitions as defs
from app.models.contacts import Customer, Vendor
from app.models.invoices import Invoice
from app.models.payments import Payment, PaymentAllocation
from app.models.transactions import (
    BASIS_CASH,
    LEDGER_BASIS_OPTION,
    READ_ALL,
    TransactionLine,
)
from app.routes.reports.receivables import statement_activity
from app.services import pdf_service, stored_figures
from app.services.accounting import create_journal_entry, rebuild_stored_balances
from app.services.books_check import books_check
from app.services.contact_balances import customer_balances, vendor_balances
from app.services.statement_source import StatementSource
from tests.test_cash_basis import _invoice
from tests.test_customer_refunds_1840 import _memo, _pay, _refund, _report
from tests.older_books import triggers_off
from tests.test_late_fee_job_and_void import _apply_late_fees, _overdue_job_invoice

TODAY = date.today()
AHEAD = TODAY + timedelta(days=30)


def _ok(r, codes=(200, 201)):
    assert r.status_code in codes, r.text
    return r.json()


def _rows(db):
    db.expire_all()
    return {r["key"]: r for r in books_check(db)["rows"]}


def _customer(client, db, cid, balance, today=None):
    """Every place this customer's balance is shown says `balance`, and every
    place that reads it as of today says `today`."""
    today = balance if today is None else today
    db.expire_all()
    page = _ok(client.get(f"/api/customers/{cid}"))
    history = _ok(client.get(f"/api/customers/{cid}/account-history"))
    customer = db.get(Customer, cid)
    ids = [cid, *StatementSource(db, date.max).subs(cid)]
    view = sum(
        (
            D(str(row.balance))
            for row in db.query(defs.customer_balance).filter(
                defs.customer_balance.c.customer_id.in_(ids)
            )
        ),
        D(0),
    )
    everything = statement_activity(db, customer, date.max)
    together = statement_activity(
        db, customer, date.max, StatementSource(db, date.max, everyone=True)
    )
    assert together == everything
    aging = [
        i["total"]
        for i in _report(client, f"ar-aging?as_of_date={TODAY}")["items"]
        if i["customer_id"] == cid
    ]
    assert {
        "view": view,
        "page": D(page["billed_balance"]),
        "history": D(str(history["ending_balance"])),
        "history's other name": D(str(history["open_balance"])),
        "statement of everything": everything["balance_due"],
        "as of the last day": sum(
            customer_balances(db, ids, as_of=date.max).values(), D(0)
        ),
    } == dict.fromkeys(
        (
            "view",
            "page",
            "history",
            "history's other name",
            "statement of everything",
            "as of the last day",
        ),
        D(balance),
    )
    assert {
        "page": D(page["balance_today"]),
        "statement": statement_activity(db, customer, TODAY)["balance_due"],
        "aging": D(str(sum(aging))),
    } == dict.fromkeys(("page", "statement", "aging"), D(today))
    rows = _rows(db)
    assert rows["customer_statements"]["status"] == "pass", rows["customer_statements"]


# ── a customer's balance is one figure ───────────────────────────────────


def test_payments_returns_and_refunds(
    client, db_session, seed_accounts, seed_customer, figures_agree
):
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    _customer(client, db_session, cid, "100")
    p = _pay(client, cid, 150, [(inv["id"], 100)], deposit_to_account_id=bank.id)
    _customer(client, db_session, cid, "-50")
    _ok(client.post(f"/api/payments/{p['id']}/return", json={"date": "2026-03-20"}))
    _customer(client, db_session, cid, "100")
    _ok(client.post(f"/api/payments/{p['id']}/return/void"))
    _customer(client, db_session, cid, "-50")
    _ok(_refund(client, p, bank, 20))
    _customer(client, db_session, cid, "-30")
    memo = _memo(client, cid, 40)
    _ok(_refund(client, memo, bank, 15))
    _customer(client, db_session, cid, "-55")


def test_documents_dated_ahead_show_both_figures(
    client, db_session, seed_accounts, seed_customer, figures_agree
):
    bank, cid = seed_accounts["1000"], seed_customer.id
    _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    _invoice(client, cid, AHEAD.isoformat(), [{"rate": 70}])
    _customer(client, db_session, cid, "170", today="100")
    p = _pay(client, cid, 50, deposit_to_account_id=bank.id)
    _ok(_refund(client, p, bank, 50, day=AHEAD.isoformat()))
    _customer(client, db_session, cid, "170", today="50")


def test_a_return_dated_ahead(
    client, db_session, seed_accounts, seed_customer, figures_agree
):
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    p = _pay(client, cid, 100, [(inv["id"], 100)], deposit_to_account_id=bank.id)
    _ok(client.post(f"/api/payments/{p['id']}/return", json={"date": str(AHEAD)}))
    _customer(client, db_session, cid, "100", today="0")


def _on_receivables(db, accounts, amount, customer_id=None, when=date(2026, 3, 1)):
    txn = create_journal_entry(
        db,
        when,
        "Opening balance carried in",
        [
            {
                "account_id": accounts["1100"].id,
                "debit": D(amount),
                "credit": D(0),
                "customer_id": customer_id,
            },
            {"account_id": accounts["4000"].id, "debit": D(0), "credit": D(amount)},
        ],
        source_type="manual",
        reference="JE-7",
    )
    db.commit()
    return txn


def test_a_journal_line_naming_the_customer_is_on_the_statement(
    client, db_session, seed_accounts, seed_customer, figures_agree, monkeypatch
):
    """It was in the balance on the page and in the aging, and missing from
    the statement the customer was sent."""
    cid = seed_customer.id
    printed = []
    monkeypatch.setattr(
        pdf_service, "render_pdf", lambda html, **kw: printed.append(html) or b"%PDF"
    )
    statement = f"/api/reports/customer-statement/{cid}/pdf?as_of_date={TODAY}"
    _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    assert client.get(statement).status_code == 200
    txn = _on_receivables(db_session, seed_accounts, 30, cid)
    _on_receivables(db_session, seed_accounts, 7)  # names nobody: no one's
    _customer(client, db_session, cid, "130")

    (line,) = [
        ln
        for ln in statement_activity(db_session, seed_customer, TODAY)["lines"]
        if ln["kind"] == "journal"
    ]
    assert (line["number"], line["amount"]) == ("JE-7", D(30))
    assert line["description"] == "adjustment to the account"
    history = _ok(client.get(f"/api/customers/{cid}/account-history"))["rows"]
    (row,) = [r for r in history if r["kind"] == "journal"]
    assert row["document_id"] == txn.id
    assert row["description"] == "Opening balance carried in"

    assert client.get(statement).status_code == 200
    without, with_it = printed
    assert "Total Adjustments" not in without and "Journal Entry" not in without
    assert "Total Adjustments" in with_it and "Journal Entry" in with_it
    # the entry's own words are the bookkeeper's, not the customer's
    assert "Opening balance carried in" not in with_it


def test_sub_customers_are_on_the_parents_balance(
    client, db_session, seed_accounts, seed_customer, figures_agree
):
    bank, cid = seed_accounts["1000"], seed_customer.id
    billed = Customer(name="Unit 1", parent_customer_id=cid, bill_with_parent=True)
    own = Customer(name="Unit 2", parent_customer_id=cid, bill_with_parent=False)
    db_session.add_all([billed, own])
    db_session.commit()
    billed_id, own_id = billed.id, own.id
    inv = _invoice(client, billed_id, "2026-03-01", [{"rate": 100}])
    _invoice(client, own_id, "2026-03-01", [{"rate": 60}])
    p = _pay(client, cid, 40, [(inv["id"], 30)], deposit_to_account_id=bank.id)
    _customer(client, db_session, cid, "60")
    _customer(client, db_session, own_id, "60")
    _on_receivables(db_session, seed_accounts, 5, billed_id)
    _customer(client, db_session, cid, "65")
    _ok(client.post(f"/api/payments/{p['id']}/return", json={"date": "2026-04-01"}))
    _customer(client, db_session, cid, "105")


def test_a_foreign_currency_document_is_the_same_to_the_cent(
    client, db_session, seed_accounts, seed_customer, figures_agree
):
    """Each payment is converted at the invoice's rate as its entry was, so
    thirds of a euro do not leave a cent between the page and the statement."""
    cid = seed_customer.id
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cid,
            "date": "2026-03-01",
            "currency": "EUR",
            "exchange_rate": "1.0835",
            "lines": [{"description": "Work", "quantity": 1, "rate": 100}],
        },
    )
    inv = _ok(r)
    for day in ("2026-03-05", "2026-03-06"):
        _pay(
            client,
            cid,
            33.33,
            [(inv["id"], 33.33)],
            day=day,
            currency="EUR",
            exchange_rate="1.0835",
        )
    ledger = db_session.execute(
        text(
            "SELECT SUM(l.debit - l.credit) FROM transaction_lines l "
            "JOIN accounts a ON a.id = l.account_id "
            "WHERE a.account_number = '1100' AND l.basis <> 'cash'"
        )
    ).scalar()
    _customer(client, db_session, cid, D(str(ledger)).quantize(D("0.01")))


def test_a_late_fee_is_owed_from_its_own_day(
    client, db_session, seed_accounts, seed_customer, figures_agree
):
    """A statement as of the day before the fee does not ask for it, as the
    A/R Aging of that day does not."""
    cid = seed_customer.id
    _overdue_job_invoice(client, seed_customer)
    _apply_late_fees(client)
    _customer(client, db_session, cid, "105")
    before = TODAY - timedelta(days=1)
    aging = _report(client, f"ar-aging?as_of_date={before}")["totals"]["total"]
    said = statement_activity(db_session, seed_customer, before)["balance_due"]
    assert (D(str(aging)), said) == (D(100), D(100))


def _raw_payment(db, accounts, cid, amount):
    """A payment another program wrote: its row and its entry, and none of
    the figures the app keeps beside them."""
    txn = create_journal_entry(
        db,
        date(2026, 3, 10),
        "written by a program",
        [
            {"account_id": accounts["1000"].id, "debit": D(amount), "credit": D(0)},
            {"account_id": accounts["1100"].id, "debit": D(0), "credit": D(amount)},
        ],
        source_type="payment",
    )
    payment = Payment(
        customer_id=cid, date=txn.date, amount=D(amount), transaction_id=txn.id
    )
    db.add(payment)
    db.flush()
    txn.source_id = payment.id
    return payment


def test_rows_a_program_wrote_read_the_same_everywhere(
    client, db_session, seed_accounts, seed_customer
):
    cid = seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    payment = _raw_payment(db_session, seed_accounts, cid, 100)
    with triggers_off(db_session):  # a build from before them had the books
        db_session.add(
            PaymentAllocation(
                payment_id=payment.id, invoice_id=inv["id"], amount=D(100)
            )
        )
    db_session.commit()
    _customer(client, db_session, cid, "0")
    rows = _rows(db_session)
    # only the figure stored on the invoice is behind, and it is named
    named = rows["invoice_balances"]["documents"]
    assert [(d["type"], d["id"], d["amount"]) for d in named] == [
        ("invoice", inv["id"], 100.0)
    ]
    assert "Its balance due is $100.00" in named[0]["why"]
    assert "the payments and credits applied to it come to $100.00" in named[0]["why"]
    # and the cash basis does not have the payment
    cash = rows["cash_basis_lines"]["documents"]
    assert [(d["type"], d["id"]) for d in cash] == [("payment", payment.id)]


@pytest.mark.parametrize("stored", ["0", "-25"])
def test_a_figure_stored_on_an_invoice_moves_no_balance(
    client, db_session, seed_accounts, seed_customer, stored
):
    cid = seed_customer.id
    _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    with triggers_off(db_session):
        db_session.execute(
            text("UPDATE invoices SET balance_due = :b, amount_paid = 100 - :b"),
            {"b": float(stored)},
        )
    db_session.commit()
    _customer(client, db_session, cid, "100")
    assert _rows(db_session)["invoice_balances"]["difference"] == 100 - float(stored)


# ── a vendor's ───────────────────────────────────────────────────────────


def test_a_vendors_balance_is_one_figure(
    client, db_session, seed_accounts, figures_agree
):
    vid = _ok(client.post("/api/vendors", json={"name": "Lumber Yard"}))["id"]

    def bill(number, day, amount):
        return _ok(
            client.post(
                "/api/bills",
                json={
                    "vendor_id": vid,
                    "bill_number": number,
                    "date": day,
                    "lines": [
                        {
                            "description": "Lumber",
                            "quantity": 1,
                            "rate": amount,
                            "account_id": seed_accounts["6000"].id,
                        }
                    ],
                },
            )
        )

    first = bill("B-1", "2026-03-01", 100)
    _ok(
        client.post(
            "/api/bill-payments",
            json={
                "vendor_id": vid,
                "date": "2026-03-10",
                "amount": 40,
                "pay_from_account_id": seed_accounts["1000"].id,
                "allocations": [{"bill_id": first["id"], "amount": 40}],
            },
        )
    )
    bill("B-2", AHEAD.isoformat(), 70)
    db_session.expire_all()
    page = _ok(client.get(f"/api/vendors/{vid}"))
    assert (D(page["balance"]), D(page["balance_today"])) == (D(130), D(60))
    assert vendor_balances(db_session, [vid]) == {vid: D(130)}
    assert vendor_balances(db_session, [vid], as_of=date.max) == {vid: D(130)}
    aging = _report(client, f"ap-aging?as_of_date={TODAY}")
    assert aging["totals"]["total"] == 60
    assert _rows(db_session)["vendor_agings"]["status"] == "pass"
    # a list answers the balance alone
    (row,) = [v for v in _ok(client.get("/api/vendors")) if v["id"] == vid]
    assert D(row["balance"]) == D(130) and row["balance_today"] is None


# ── Books Check names what is stored wrong ───────────────────────────────


def test_each_stored_figure_that_is_off_is_named(
    client, db_session, seed_accounts, seed_customer
):
    cid = seed_customer.id
    memo = _memo(client, cid, 40)
    item = _ok(
        client.post(
            "/api/items",
            json={"name": "Hinge", "item_type": "product", "track_inventory": True},
        )
    )
    assert stored_figures.every(db_session) == {}
    with triggers_off(db_session):
        db_session.execute(text("UPDATE credit_memos SET balance_remaining = 25"))
    db_session.execute(
        text("UPDATE accounts SET balance = COALESCE(balance, 0) + 9 WHERE id = :a"),
        {"a": seed_accounts["1000"].id},
    )
    db_session.execute(
        text("UPDATE items SET quantity_on_hand = 3 WHERE id = :i"), {"i": item["id"]}
    )
    db_session.commit()
    rows = _rows(db_session)
    named = {
        key: [(d["type"], d["id"]) for d in rows[key]["documents"]]
        for key in ("credits_remaining", "account_balances", "items_on_hand")
    }
    assert named == {
        "credits_remaining": [("credit_memo", memo["id"])],
        "account_balances": [("account", seed_accounts["1000"].id)],
        "items_on_hand": [("item", item["id"])],
    }
    why = rows["items_on_hand"]["documents"][0]["why"]
    assert why == "It says 3 on hand; its movements add up to 0."
    # the start-up job puts the account right, as the sentence says
    rebuild_stored_balances(db_session)
    assert _rows(db_session)["account_balances"]["status"] == "pass"


def test_a_past_day_leaves_the_stored_figures_out(client, db_session, seed_accounts):
    rows = {r["key"]: r for r in books_check(db_session, date(2026, 1, 31))["rows"]}
    for key in ("invoice_balances", "account_balances", "customer_statements"):
        assert rows[key]["status"] == "not_checked", rows[key]


# ── the cash-basis lines ─────────────────────────────────────────────────


def _cash_check(db):
    row = _rows(db)["cash_basis_lines"]
    return [(d["type"], d["id"], d["amount"]) for d in row["documents"]]


def _cash_lines(db, payment_id):
    txn_id = db.get(Payment, payment_id).transaction_id
    return (
        db.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == txn_id,
            TransactionLine.basis == BASIS_CASH,
        )
        .execution_options(**{LEDGER_BASIS_OPTION: READ_ALL})
        .all()
    )


def test_the_cash_basis_row(client, db_session, seed_accounts, seed_customer):
    cid = seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}], tax_rate=0.1)
    p = _pay(client, cid, 60, [(inv["id"], 60)])
    assert _cash_check(db_session) == []

    # an application changed behind the payment: what it recognizes is stale
    db_session.execute(text("UPDATE payment_allocations SET amount = 50"))
    db_session.commit()
    assert _cash_check(db_session) == [("payment", p["id"], 10.0)]
    db_session.execute(text("UPDATE payment_allocations SET amount = 60"))

    # the invoice's own entry counted on both bases: the income is there
    # when billed and again when paid
    entry = db_session.get(Invoice, inv["id"]).transaction_id
    db_session.execute(
        text("UPDATE transaction_lines SET basis = 'both' WHERE transaction_id = :t"),
        {"t": entry},
    )
    db_session.commit()
    assert [(k, i) for k, i, _ in _cash_check(db_session)] == [("invoice", inv["id"])]


def test_an_invoice_a_program_posted_counted_twice_is_named(
    client, db_session, seed_accounts, seed_customer
):
    """An invoice whose entry a program wrote under a source of its own keeps
    its income on both bases, and the payment recognizes it on the cash
    basis as well: cash income came out double with every other row clean."""
    cid = seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    entry = db_session.get(Invoice, inv["id"]).transaction_id
    db_session.execute(
        text("UPDATE transactions SET source_type = 'import' WHERE id = :t"),
        {"t": entry},
    )
    db_session.execute(
        text("UPDATE transaction_lines SET basis = 'both' WHERE transaction_id = :t"),
        {"t": entry},
    )
    db_session.commit()
    _pay(client, cid, 100, [(inv["id"], 100)])
    named = _rows(db_session)["cash_basis_lines"]["documents"]
    assert ("invoice", inv["id"]) in [(d["type"], d["id"]) for d in named], named
    assert any("counted twice" in d["why"] for d in named)


def test_a_payment_with_no_cash_lines_is_named(
    client, db_session, seed_accounts, seed_customer
):
    cid = seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    p = _pay(client, cid, 100, [(inv["id"], 100)])
    for line in _cash_lines(db_session, p["id"]):
        db_session.delete(line)
    db_session.commit()
    assert _cash_check(db_session) == [("payment", p["id"], 100.0)]


# ── the pages ────────────────────────────────────────────────────────────


def test_the_pages_say_what_is_dated_ahead_in_one_voice():
    from pathlib import Path

    js = Path(__file__).resolve().parents[1] / "app/static/js"
    for page, record in (("customers.js", "customer"), ("vendors.js", "vendor")):
        source = (js / page).read_text(encoding="utf-8")
        assert f"datedAheadHtml(balance, {record}.balance_today)" in source, page
    helper = (js / "utils.js").read_text(encoding="utf-8")
    assert "is dated after today" in helper


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_what_the_line_says():
    from pathlib import Path

    js = Path(__file__).resolve().parents[1] / "app/static/js/utils.js"
    source = js.read_text(encoding="utf-8")
    start = source.index("function datedAheadHtml")
    helper = source[start : source.index("\n}\n", start) + 3]
    script = (
        "const formatCurrency = v => '$' + Number(v).toFixed(2);\n"
        + helper
        + "const cases = [[170,'100.00'],[100,'100.00'],[100,null],[100,'150.00'],"
        "[20,'-50.00']];\n"
        "console.log(JSON.stringify(cases.map(([b,t]) =>"
        " datedAheadHtml(b,t).replace(/<[^>]*>/g, ''))));"
    )
    out = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True
    ).stdout
    assert json.loads(out) == [
        "of which $70.00 is dated after today",
        "",
        "",
        "$150.00 as of today, before what is dated later",
        "$50.00 credit as of today, before what is dated later",
    ]


def test_a_vendor_with_nothing_open_has_no_row(db_session):
    """Asked for by id or not, a contact that owes nothing is left out."""
    vendor = Vendor(name="Quiet Supply")
    db_session.add(vendor)
    db_session.commit()
    assert vendor_balances(db_session) == {}
    assert vendor_balances(db_session, [vendor.id]) == {}
    assert vendor_balances(db_session, []) == {}
