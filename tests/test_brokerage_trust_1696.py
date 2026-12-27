"""Brokerage (#1696), stage 2: earnest money the brokerage holds, a ledger per
deal in a trust account, and earnest money someone else holds. The reports'
figures are tests/test_brokerage_reports_1696.py. Every name and figure is
made up, in round numbers a person can check."""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.models.accounts import Account
from app.models.audit import AuditLog
from app.models.banking import BankTransaction
from app.models.brokerage import TRUST_TABLES, TrustEntry
from app.models.transactions import Transaction, TransactionLine
from app.services.accounting import create_journal_entry
from app.services.ofx_import import import_transactions
from tests.test_brokerage_1696 import (
    API,
    DAY,
    _agent,
    _balances,
    _close,
    _customer,
    _deal,
    _ok,
    _plan,
    _refused,
    _statement,
    _vendor,
)
from tests.test_payroll_posting_accounts import _employee, _run

HELD = "Earnest Money Held in Trust"
DUE = "Commission Due from Trust"


def _account(client, name, kind="bank"):
    body = {"name": name, "account_type": "asset", "bank_kind": kind}
    return _ok(client.post("/api/accounts", json=body))["id"]


def _named(client, name):
    rows = _ok(client.get("/api/accounts"))
    return next(a["id"] for a in rows if a["name"] == name)


def _trust(client, name="Trust Checking"):
    """A new bank account, marked as a trust account; its ledger account id."""
    account = _account(client, name)
    _ok(client.post(f"{API}/trust-accounts", json={"account_id": account}))
    return account


def _enter(client, deal, account, kind="receipt", amount=5000, on="2026-05-01", **more):
    if kind != "commission":
        more.setdefault("party", "Blair Buyer")
    body = {"kind": kind, "account_id": account, "amount": amount, "date": on, **more}
    return client.post(f"{API}/deals/{deal}/trust", json=body)


def _entries(got, n=0):
    return got["trust"]["ledgers"][n]["entries"]


@pytest.fixture()
def co(client, seed_accounts):
    _ok(
        client.put(
            "/api/settings",
            json={"company_type": "real_estate", "feature_brokerage": "true"},
        )
    )
    return client


@pytest.fixture()
def deal(co):
    return _deal(co, [_agent(co, plan=_plan(co))])


# ── marking an account ────────────────────────────────────────────────────


def test_only_an_empty_bank_account_is_marked(co, db_session, deal):
    checking = _named(co, "Checking")
    income = next(
        a["id"] for a in _ok(co.get("/api/accounts")) if a["account_type"] == "income"
    )

    def mark(account):
        return co.post(f"{API}/trust-accounts", json={"account_id": account})

    _refused(mark(income), 409, "Only a bank account")
    _refused(mark(9999), 404, "not found")
    create_journal_entry(
        db_session,
        date(2026, 1, 2),
        "Opening",
        [
            {"account_id": checking, "debit": Decimal(100)},
            {"account_id": income, "credit": Decimal(100)},
        ],
    )
    db_session.commit()
    _refused(mark(checking), 409, "has a balance of $100.00 that is on no deal's")
    account = _trust(co)
    _refused(mark(account), 409, "already a trust account")
    row = _ok(co.get(f"{API}/trust-accounts"))[0]
    assert (row["name"], row["book_balance"], row["held"]) == ("Trust Checking", 0, 0)
    # unused, it can be an ordinary account again; used, it can't
    _ok(co.delete(f"{API}/trust-accounts/{row['id']}"))
    assert _ok(co.get(f"{API}/trust-accounts")) == []
    row = _ok(co.post(f"{API}/trust-accounts", json={"account_id": account}))
    _ok(_enter(co, deal, account))
    _refused(co.delete(f"{API}/trust-accounts/{row['id']}"), 409, "stays a trust")
    # and it stays an active bank account while it holds money
    url = f"/api/accounts/{account}"
    _refused(co.put(url, json={"is_active": False}), 409, "holds $5,000.00 for others")
    assert co.put(url, json={"bank_kind": None}).status_code in (400, 409)
    _ok(co.put(url, json={"name": "Client Trust"}))
    assert co.delete(url).status_code == 409


# ── a deal's ledger ───────────────────────────────────────────────────────


def test_a_receipt_and_each_payment_post_what_is_owed(co, db_session, deal):
    account = _trust(co)
    got = _ok(_enter(co, deal, account, amount=10000, reference="1001"))
    assert _balances(db_session) == {"Trust Checking": "10000.00", HELD: "-10000.00"}
    first = _entries(got)[0]
    assert (first["kind_words"], first["running"]) == ("Received", 10000)
    for kind, amount, party, words in (
        ("closing", 4000, "Test Title Co", "Paid to the closing company"),
        ("refund", 3000, "Blair Buyer", "Returned to the buyer"),
        ("default", 2000, "Sam Seller", "Paid to the seller"),
        ("other", 1000, "Test Escrow Co", "Paid to someone else"),
    ):
        got = _ok(_enter(co, deal, account, kind, amount, "2026-05-10", party=party))
        assert _entries(got)[-1]["kind_words"] == words
    assert [e["running"] for e in _entries(got)] == [10000, 6000, 3000, 1000, 0]
    assert got["trust"]["balance"] == 0
    assert _balances(db_session) == {}
    assert got["can_delete"] is False and "held in trust" in got["cannot_delete_reason"]
    _refused(co.delete(f"{API}/deals/{deal}"), 409, "held in trust")
    kinds = [t.source_type for t in db_session.query(Transaction).order_by("id")]
    assert kinds == ["trust_receipt"] + ["trust_payment"] * 4


def test_a_ledger_is_never_below_zero_on_any_day(co, deal):
    account = _trust(co)
    other = _deal(co, [], "2 Other Way")
    _ok(_enter(co, other, account, amount=50000))
    _refused(
        _enter(co, deal, account, "refund", 1, "2026-05-02"),
        409,
        "This deal has $0.00 in Trust Checking on May 2, 2026",
    )
    _ok(_enter(co, deal, account, amount=5000, on="2026-05-10"))
    # another deal's money does not pay for it, and neither does tomorrow's
    _refused(
        _enter(co, deal, account, "refund", 5000.01, "2026-05-10"), 409, "$5,000.00"
    )
    _refused(_enter(co, deal, account, "refund", 100, "2026-05-09"), 409, "$0.00")
    _ok(_enter(co, deal, account, "refund", 4000, "2026-05-20"))
    # there on the day, and spent by a payment already entered after it
    _refused(
        _enter(co, deal, account, "refund", 2000, "2026-05-12"),
        409,
        "below zero on May 20, 2026",
    )
    # a day's receipts count before its payments
    _ok(_enter(co, deal, account, "refund", 1000, "2026-05-10"))
    second = _trust(co, "Second Trust")
    _refused(
        _enter(co, deal, second, "refund", 1, "2026-06-01"), 409, "in Second Trust"
    )


def test_corrections_are_voids_and_both_stay(co, db_session, deal):
    account = _trust(co)
    receipt = _entries(_ok(_enter(co, deal, account)))[0]["id"]
    paid = _entries(_ok(_enter(co, deal, account, "refund", 3000, "2026-05-05")))[-1]
    got = _ok(co.get(f"{API}/deals/{deal}"))
    assert "Void the payment first" in _entries(got)[0]["cannot_void_reason"]
    _refused(co.post(f"{API}/trust/{receipt}/void"), 409, "below zero on May 5, 2026")
    _ok(co.post(f"{API}/trust/{paid['id']}/void"))
    _refused(co.post(f"{API}/trust/{paid['id']}/void"), 409, "already void")
    got = _ok(co.post(f"{API}/trust/{receipt}/void"))
    assert [e["voided"] for e in _entries(got)] == [True, True]
    assert got["trust"]["balance"] == 0 and _balances(db_session) == {}
    txns = db_session.query(Transaction).order_by(Transaction.id).all()
    assert [t.source_type for t in txns] == [
        "trust_receipt",
        "trust_payment",
        "trust_payment_void",
        "trust_receipt_void",
    ]
    assert txns[2].source_id == txns[1].id and txns[2].date == txns[1].date
    logged = [
        r.action
        for r in db_session.query(AuditLog)
        .filter(AuditLog.table_name == "trust_entries")
        .order_by(AuditLog.id)
    ]
    assert logged == ["INSERT", "INSERT", "UPDATE", "UPDATE"]
    # the journal does not undo one behind the ledger's back
    more = _entries(_ok(_enter(co, deal, account)))[-1]
    _refused(
        co.post(f"/api/journal/{more['transaction_id']}/void"),
        400,
        "Void it on the deal",
    )


def test_a_closed_period_and_a_reconciled_entry_are_kept(co, db_session, deal):
    account = _trust(co)
    entry = _entries(_ok(_enter(co, deal, account)))[0]
    _reconcile(co, account, "2026-05-31", 5000, [entry["transaction_id"]])
    r = co.post(f"{API}/trust/{entry['id']}/void")
    assert r.status_code == 400 and "reconcil" in r.json()["detail"].lower()
    _ok(co.put("/api/settings", json={"closing_date": "2026-12-31"}))
    assert _enter(co, deal, account).status_code == 403
    assert db_session.query(TrustEntry).count() == 1


def _reconcile(client, account, on, balance, transactions):
    """Complete a bank reconciliation of the account with these entries on
    the statement."""
    recon = _ok(
        client.post(
            "/api/banking/reconciliations",
            json={
                "account_id": account,
                "statement_date": on,
                "statement_balance": str(balance),
            },
        )
    )["id"]
    url = f"/api/banking/reconciliations/{recon}"
    for line in _ok(client.get(f"{url}/transactions"))["transactions"]:
        if line["transaction_id"] in transactions:
            _ok(client.post(f"{url}/toggle/{line['id']}"))
    _ok(client.post(f"{url}/complete"))
    return recon


# ── the brokerage's own commission ────────────────────────────────────────


def test_commission_moves_out_of_trust_once_the_deal_closes(co, db_session, deal):
    account, checking = _trust(co), _named(co, "Checking")
    _ok(_enter(co, deal, account, amount=10000))

    def move(amount, to=checking, on="2026-06-16"):
        return _enter(co, deal, account, "commission", amount, on, to_account_id=to)

    _refused(move(1000), 409, "Close the deal first")
    _ok(co.put(f"{API}/deals/{deal}", json={"commission_from_trust": 8000}))
    figured = _statement(co, deal)
    assert (figured["from_trust"], figured["from_closing"]) == ("8000.00", "4000.00")
    _close(co, deal)
    # the whole commission is income; 8,000 of it is still in trust
    after = {
        "Undeposited Funds": "4000.00",
        DUE: "8000.00",
        "Trust Checking": "10000.00",
        HELD: "-10000.00",
        "Commission Income": "-12000.00",
        "Agent Commissions": "8400.00",
        "Accounts Payable": "-8400.00",
    }
    assert _balances(db_session) == after
    _refused(move(8000.01), 409, "$8,000.00 of this deal's commission")
    _refused(move(5000, account), 409, "Choose the operating bank account")
    _refused(move(5000, None), 422, "operating bank account")
    got = _ok(move(5000))
    assert got["trust"]["commission_due"] == 3000 and got["trust"]["balance"] == 5000
    moved = _entries(got)[-1]
    assert (moved["kind_words"], moved["to_account_name"]) == (
        "Commission to the brokerage",
        "Checking",
    )
    assert _balances(db_session) == {
        **after,
        DUE: "3000.00",
        "Checking": "5000.00",
        "Trust Checking": "5000.00",
        HELD: "-5000.00",
    }
    # only what is there: the buyer's share is paid first here
    _ok(_enter(co, deal, account, "refund", 4000, "2026-06-16"))
    _refused(move(3000), 409, "This deal has $1,000.00")
    # the deal is reopened only with its commission back in trust
    _refused(co.post(f"{API}/deals/{deal}/reopen"), 409, "moved out of trust")
    _ok(co.post(f"{API}/trust/{moved['id']}/void"))
    _ok(co.post(f"{API}/deals/{deal}/reopen"))
    assert _balances(db_session) == {"Trust Checking": "6000.00", HELD: "-6000.00"}


def test_a_closing_takes_from_trust_only_what_is_there(co, db_session, deal):
    account = _trust(co)
    _ok(_enter(co, deal, account, amount=5000))
    _ok(co.put(f"{API}/deals/{deal}", json={"commission_from_trust": 12000.01}))
    _refused(co.get(f"{API}/deals/{deal}/statement"), 422, "more than the $12,000.00")
    _ok(co.put(f"{API}/deals/{deal}", json={"commission_from_trust": 5000.01}))
    before = _balances(db_session)
    _refused(
        co.post(f"{API}/deals/{deal}/close", json={"date": DAY}),
        409,
        "this deal has $5,000.00 there",
    )
    assert _balances(db_session) == before
    _ok(co.put(f"{API}/deals/{deal}", json={"commission_from_trust": None}))
    _close(co, deal)
    _refused(
        _enter(
            co,
            deal,
            account,
            "commission",
            1,
            "2026-06-20",
            to_account_id=_named(co, "Checking"),
        ),
        409,
        "none of its commission coming out of trust",
    )


def test_all_of_a_commission_from_trust_leaves_no_check_to_deposit(
    co, db_session, deal
):
    account = _trust(co)
    _ok(_enter(co, deal, account, amount=12000))
    _ok(co.put(f"{API}/deals/{deal}", json={"commission_from_trust": 12000}))
    page = co.get(f"{API}/deals/{deal}/disbursement/print?on={DAY}").text
    assert "do not pay this" in page
    assert "earnest money the brokerage holds in trust" in (
        co.get(f"{API}/deals/{deal}/statement/print?on={DAY}").text
    )
    _close(co, deal)
    assert "Undeposited Funds" not in _balances(db_session)


# ── nothing else spends from a trust account ──────────────────────────────


def _spending(client, account, db):
    """Every kind of entry a person makes from or into a bank account."""
    vendor = _vendor(client, "Sample Supplies")
    customer = _customer(client, "Walk In")
    checking = _named(client, "Checking")
    expense = next(
        a["id"]
        for a in _ok(client.get("/api/accounts"))
        if a["account_type"] == "expense"
    )
    bill = _ok(
        client.post(
            "/api/bills",
            json={
                "vendor_id": vendor,
                "bill_number": "B-1",
                "date": DAY,
                "lines": [{"account_id": expense, "quantity": 1, "rate": 50}],
            },
        )
    )["id"]
    invoice = _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": customer,
                "date": DAY,
                "lines": [{"description": "Work", "quantity": 1, "rate": 50}],
            },
        )
    )["id"]
    return {
        "Pay Bills": (
            "/api/bill-payments",
            {
                "vendor_id": vendor,
                "date": DAY,
                "amount": 50,
                "pay_from_account_id": account,
                "allocations": [{"bill_id": bill, "amount": 50}],
            },
        ),
        "Enter Expense": (
            "/api/expenses",
            {
                "date": DAY,
                "vendor_id": vendor,
                "expense_account_id": expense,
                "paid_from_account_id": account,
                "amount": 50,
            },
        ),
        "Write Checks and the register": (
            "/api/banking/transactions",
            {
                "account_id": account,
                "date": DAY,
                "amount": -50,
                "category_account_id": expense,
                "payee": "Sample Supplies",
            },
        ),
        "a check that pays into it": (
            "/api/banking/transactions",
            {
                "account_id": checking,
                "date": DAY,
                "amount": -50,
                "category_account_id": account,
            },
        ),
        "Transfer out": (
            "/api/transfers",
            {
                "date": DAY,
                "from_account_id": account,
                "to_account_id": checking,
                "amount": 50,
            },
        ),
        "Transfer in": (
            "/api/transfers",
            {
                "date": DAY,
                "from_account_id": checking,
                "to_account_id": account,
                "amount": 50,
            },
        ),
        "Journal Entry": (
            "/api/journal",
            {
                "date": DAY,
                "description": "Rent",
                "lines": [
                    {"account_id": expense, "debit": 50, "credit": 0},
                    {"account_id": account, "debit": 0, "credit": 50},
                ],
            },
        ),
        "Make Deposits": (
            "/api/deposits",
            {
                "deposit_to_account_id": account,
                "date": DAY,
                "other_lines": [{"account_id": expense, "amount": 50}],
            },
        ),
        "Receive Payment": (
            "/api/payments",
            {
                "customer_id": customer,
                "date": DAY,
                "amount": 50,
                "deposit_to_account_id": account,
                "allocations": [{"invoice_id": invoice, "amount": 50}],
            },
        ),
        "Pay Sales Tax": (
            "/api/reports/sales-tax/pay",
            {"date": DAY, "amount": 50, "pay_from_account_id": account},
        ),
    }


def test_every_way_to_spend_from_a_bank_account_is_refused(co, db_session, deal):
    account = _trust(co)
    _ok(_enter(co, deal, account, amount=10000))
    before = None
    for what, (url, body) in _spending(co, account, db_session).items():
        before = before or _balances(db_session)
        r = co.post(url, json=body)
        assert r.status_code == 409, (what, r.status_code, r.text)
        said = r.json()["detail"]
        assert "Trust Checking is a trust account" in said, (what, said)
        assert "Brokerage, Deals, open the deal" in said, what
        assert _balances(db_session) == before, what
    # a closing's check can't be deposited there either
    _refused(
        co.post(
            f"{API}/deals/{deal}/close",
            json={"date": DAY, "deposit_account_id": account},
        ),
        409,
        "is a trust account",
    )
    # and what the ledgers add up to is posted by nothing else
    held = _named(co, HELD)
    body = {
        "date": DAY,
        "description": "x",
        "lines": [
            {"account_id": held, "debit": 5, "credit": 0},
            {"account_id": _named(co, "Checking"), "debit": 0, "credit": 5},
        ],
    }
    _refused(co.post("/api/journal", json=body), 409, "trust ledgers add up to")
    assert _balances(db_session) == before


def test_the_same_entries_post_from_an_ordinary_account(co, db_session, deal):
    """The refusals are the trust account's alone."""
    _trust(co)
    plain = _account(co, "Plain Checking")
    for what, (url, body) in _spending(co, plain, db_session).items():
        if what == "Pay Sales Tax":
            continue  # nothing is owed here, its own refusal
        assert co.post(url, json=body).status_code in (200, 201), what


def test_payroll_batch_payments_and_the_bank_feed_are_refused_too(co, db_session, deal):
    account = _trust(co)
    got = _ok(_enter(co, deal, account, amount=10000))
    expense = next(
        a["id"] for a in _ok(co.get("/api/accounts")) if a["account_type"] == "expense"
    )
    _url, payment = _spending(co, account, db_session)["Receive Payment"]
    before = _balances(db_session)
    # Batch Payments
    batch = {
        "date": DAY,
        "deposit_to_account_id": account,
        "allocations": [
            {**payment["allocations"][0], "customer_id": payment["customer_id"]}
        ],
    }
    _refused(co.post("/api/batch-payments", json=batch), 409, "is a trust account")
    # a pay run whose net pay is set to come out of it
    _ok(co.put("/api/settings", json={"payroll_net_pay_account_id": str(account)}))
    run = _run(co, _employee(co)["id"])
    _refused(co.post(f"/api/payroll/{run['id']}/process"), 409, "is a trust account")
    # its statement lines: added as an entry, no; matched to the deal's, yes
    feed = _ok(
        co.post(
            "/api/banking/accounts", json={"name": "Trust feed", "account_id": account}
        )
    )["id"]
    rows = [
        {"fitid": "F1", "date": date(2026, 5, 1), "amount": Decimal(10000)},
        {"fitid": "F2", "date": date(2026, 5, 9), "amount": Decimal(-15)},
    ]
    import_transactions(
        db_session, feed, [{**r, "payee": "Bank", "memo": ""} for r in rows]
    )
    db_session.commit()
    lines = db_session.query(BankTransaction).order_by(BankTransaction.amount).all()
    fee, receipt = lines[0].id, lines[1].id
    _refused(
        co.post(
            f"/api/banking/transactions/{fee}/add",
            json={"category_account_id": expense},
        ),
        409,
        "is a trust account",
    )
    db_session.get(BankTransaction, fee).category_account_id = expense
    db_session.commit()
    out = _ok(co.post(f"/api/banking/accounts/{feed}/feed/add-all"))
    assert out["added"] == 0 and "is a trust account" in out["skipped"][0]["reason"]
    if db_session.get(BankTransaction, receipt).match_status == "unmatched":
        entry = got["trust"]["ledgers"][0]["entries"][0]["transaction_id"]
        line = (
            db_session.query(TransactionLine)
            .filter_by(transaction_id=entry, account_id=account)
            .one()
        )
        _ok(
            co.post(
                f"/api/banking/transactions/{receipt}/match",
                json={"line_id": line.id},
            )
        )
    db_session.expire_all()
    assert db_session.get(BankTransaction, receipt).match_status != "unmatched"
    assert _balances(db_session) == before


@pytest.mark.parametrize(
    "source", ["payroll", "bank_entry", "opening_balance", "iif_import", "check", None]
)
def test_whatever_posts_is_held_to_it(co, db_session, source):
    """Payroll, the bank feed, imports, memorized transactions and anything
    to come: all of them post through create_journal_entry."""
    account = _trust(co)
    checking = _named(co, "Checking")
    with pytest.raises(HTTPException) as exc:
        create_journal_entry(
            db_session,
            date(2026, 6, 1),
            "Net pay",
            [
                {"account_id": checking, "debit": Decimal(5)},
                {"account_id": account, "credit": Decimal(5)},
            ],
            source_type=source,
        )
    assert "is a trust account" in exc.value.detail
    assert db_session.query(Transaction).count() == 0


def test_nothing_writes_a_ledger_line_around_that_check():
    """The one function that makes a transaction, and the record of what a
    closed period read on the cash basis (which moves no bank account, #1843),
    are the only makers of ledger lines."""
    root = Path(__file__).resolve().parents[1] / "app"
    made = re.compile(
        r"(?<![\w.])Transaction(?:Line)?\((?=\s*(?:\*\*|\w+\s*=))"
        r"|\binsert\((?:lines|TransactionLine)\b"
    )
    makers = {
        p.relative_to(root).as_posix()
        for p in root.rglob("*.py")
        if made.search(p.read_text(encoding="utf-8"))
    }
    # an import's preview reads a description off a line it never saves
    makers.discard("services/migration_common.py")
    assert makers == {"services/accounting.py", "services/cash_filing.py"}


def test_an_entry_from_before_it_was_marked_is_not_rewritten(co, db_session):
    account, checking = _account(co, "Later Trust"), _named(co, "Checking")
    move = {"date": "2026-01-05", "amount": 50}
    there = _ok(
        co.post(
            "/api/transfers",
            json={**move, "from_account_id": checking, "to_account_id": account},
        )
    )["id"]
    _ok(
        co.post(
            "/api/transfers",
            json={**move, "from_account_id": account, "to_account_id": checking},
        )
    )
    _ok(co.post(f"{API}/trust-accounts", json={"account_id": account}))
    before = db_session.query(TransactionLine).count()
    _refused(co.post(f"/api/transfers/{there}/void"), 409, "is a trust account")
    db_session.expire_all()
    assert db_session.query(TransactionLine).count() == before


# ── held by someone else ──────────────────────────────────────────────────


def test_money_someone_else_holds_posts_nothing(co, db_session, deal):
    url = f"{API}/deals/{deal}/earnest-money"
    body = {
        "holder_kind": "title_company",
        "holder_name": "Test Title Co",
        "amount": 7500,
        "delivered_date": "2026-05-03",
    }
    _refused(co.post(url, json={**body, "holder_kind": "bank"}), 422, "The holder is")
    _refused(co.post(url, json={**body, "amount": 0}), 422, "more than 0")
    row = _ok(co.post(url, json=body))["earnest_held"][0]
    assert (row["holder_name"], row["amount"]) == ("Test Title Co", 7500)
    one = f"{API}/earnest-money/{row['id']}"
    _refused(co.put(one, json={"released_date": "2026-06-15"}), 422, "Enter both")
    _refused(co.put(one, json={"released_to": "Seller"}), 422, "Enter the day")
    _refused(
        co.put(one, json={"released_date": "2026-05-01", "release_reason": "closing"}),
        422,
        "before it was delivered",
    )
    _close(co, deal)
    before = _balances(db_session)
    # its release is still recorded once the deal is closed
    got = _ok(
        co.put(
            one,
            json={
                "released_date": "2026-06-15",
                "release_reason": "closing",
                "released_to": "Sample Seller",
            },
        )
    )
    assert got["earnest_held"][0]["released_to"] == "Sample Seller"
    second = _ok(co.post(url, json={**body, "holder_name": "Other Broker"}))
    _ok(co.delete(f"{API}/earnest-money/{second['earnest_held'][1]['id']}"))
    assert _balances(db_session) == before
    assert (
        not db_session.query(Transaction)
        .filter(Transaction.source_type.like("trust%"))
        .count()
    )


# ── printing, the office and who may see it ───────────────────────────────


def test_the_receipt_prints(co, deal):
    account = _trust(co)
    entry = _entries(_ok(_enter(co, deal, account, reference="1001")))[0]["id"]
    page = co.get(f"{API}/trust/{entry}/receipt/print").text
    for said in ("EARNEST MONEY RECEIPT", "Blair Buyer", "$5,000.00", "1001"):
        assert said in page
    assert "VOID" not in page
    paid = _entries(_ok(_enter(co, deal, account, "refund", 1)))[-1]["id"]
    _refused(co.get(f"{API}/trust/{paid}/receipt/pdf"), 409, "Only money taken in")
    _ok(co.post(f"{API}/trust/{paid}/void"))
    _ok(co.post(f"{API}/trust/{entry}/void"))
    assert "VOID" in co.get(f"{API}/trust/{entry}/receipt/print").text


def test_a_deal_takes_its_first_agents_office(co):
    agent = _agent(co, plan=_plan(co), office="North")
    deal = _deal(co, [agent])
    assert _ok(co.get(f"{API}/deals/{deal}"))["office"] == "North"
    other = _deal(co, [agent], "2 Test Lane", office="South")
    _close(co, other)
    got = _ok(co.put(f"{API}/deals/{other}", json={"office": "East"}))
    assert got["office"] == "East"
    _refused(
        co.put(f"{API}/deals/{other}", json={"commission_from_trust": 5}),
        409,
        "Reopen it",
    )


def test_the_bank_register_names_and_links_an_entry(co, deal):
    account = _trust(co)
    _ok(_enter(co, deal, account))
    row = _ok(co.get(f"/api/banking/check-register?account_id={account}"))["entries"][0]
    assert row["source_link"] == f"/#/brokerage/deals/{deal}"
    assert "Blair Buyer" in row["payee"]


def test_trust_tables_are_an_administrators():
    from app.main import _ADMIN_ONLY_PREFIXES
    from app.services.audit_redaction import HR_TABLES

    assert {t.__tablename__ for t in TRUST_TABLES} <= HR_TABLES
    assert "/api/reports/brokerage-agents".startswith(_ADMIN_ONLY_PREFIXES)


def test_no_account_is_marked_by_the_program(client, db_session, seed_accounts):
    for table in TRUST_TABLES:
        assert db_session.query(table).count() == 0
    assert db_session.query(Account).filter_by(name=HELD).count() == 0
