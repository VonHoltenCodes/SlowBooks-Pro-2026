"""A customer's credit paid back to them (#1840).

A payment's unapplied part and an open credit memo's balance are refunded
from a bank or card account: Accounts Receivable is debited and the bank
credited on the refund's date. On the cash basis an unapplied payment's
income is taken back, and a credit memo's sale and tax are, in the part
refunded. After any of it, and after its void, the customer's balance, the
aging, the statement and Books Check agree with the ledger.
"""

import threading
from datetime import date
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.models.accounts import Account
from app.models.contacts import Customer
from app.models.credit_memos import CreditMemo
from app.models.items import Item, ItemType
from app.models.payments import Payment
from app.models.transactions import (
    BASIS_BOTH,
    BASIS_CASH,
    Transaction,
    TransactionLine,
)
from app.schemas.customer_refunds import CreditRefundCreate
from app.services import customer_refunds as cr
from app.services.accounting import all_lines
from app.services.cash_basis import reading
from app.services.contact_balances import customer_balances
from tests.test_accountant_role import ROLE_ACCOUNTANT, _login_as, _mk_user
from tests.test_cash_basis import _invoice

# every figure stored is its definition at the end of each test (#1843)
pytestmark = pytest.mark.usefixtures("figures_agree")

D = Decimal
YEAR = "start_date=2026-01-01&end_date=2026-12-31"


def _pay(client, cid, amount, allocations=(), day="2026-03-10", **extra):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": cid,
            "date": day,
            "amount": amount,
            "method": "Check",
            "allocations": [{"invoice_id": i, "amount": a} for i, a in allocations],
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _memo(client, cid, amount, day="2026-03-12", tax_rate=0, item_id=None, qty=1):
    line = {"description": "Returned", "quantity": qty, "rate": amount}
    if item_id:
        line["item_id"] = item_id
    r = client.post(
        "/api/credit-memos",
        json={"customer_id": cid, "date": day, "tax_rate": tax_rate, "lines": [line]},
    )
    assert r.status_code == 201, r.text
    return r.json()


def _refund(client, doc, account, amount=None, day="2026-03-20", query="", **extra):
    kind = "credit-memos" if "memo_number" in doc else "payments"
    body = {"date": day, "account_id": account.id, **extra}
    if amount is not None:
        body["amount"] = amount
    return client.post(f"/api/{kind}/{doc['id']}/refund{query}", json=body)


def _void(client, doc, refund_id):
    kind = "credit-memos" if "memo_number" in doc else "payments"
    return client.post(f"/api/{kind}/{doc['id']}/refunds/{refund_id}/void")


def _lines(db, txn_id):
    """{basis: [(account number, debit, credit)]} of an entry: what it posted
    and what it reads on the cash basis"""
    recognized = (
        db.query(TransactionLine)
        .filter(
            TransactionLine.transaction_id == txn_id,
            TransactionLine.basis == BASIS_CASH,
        )
        .execution_options(**reading("cash"))
    )
    out = {}
    for ln in [*all_lines(db, txn_id), *recognized]:
        number = db.get(Account, ln.account_id).account_number
        out.setdefault(ln.basis, []).append((number, D(ln.debit), D(ln.credit)))
    return {basis: sorted(rows) for basis, rows in out.items()}


def _report(client, path):
    r = client.get(f"/api/reports/{path}")
    assert r.status_code == 200, r.text
    return r.json()


def _picture(client, db, cid, as_of="2026-12-31"):
    """Every figure a refund moves, the ones that must agree held to agree."""
    from app.routes.reports.receivables import statement_activity

    db.expire_all()
    aging = D(str(_report(client, f"ar-aging?as_of_date={as_of}")["totals"]["total"]))
    accrual = _report(client, f"balance-sheet?as_of_date={as_of}&basis=accrual")
    receivable = sum(
        (
            D(str(a["amount"]))
            for a in accrual["assets"]
            if a["account_number"] == "1100"
        ),
        D(0),
    )
    day = date.fromisoformat(as_of)
    balance = customer_balances(db, [cid], as_of=day).get(cid, D(0))
    if as_of == "2026-12-31":
        assert balance == D(str(client.get(f"/api/customers/{cid}").json()["balance"]))
    activity = statement_activity(db, db.get(Customer, cid), day)
    assert aging == receivable == balance == activity["balance_due"]
    checks = _report(client, f"books-check?as_of={as_of}")
    assert checks["differences"] == 0, [r for r in checks["rows"] if not r["ok"]]
    net = {
        basis: D(
            str(_report(client, f"profit-loss?{YEAR}&basis={basis}")["net_income"])
        )
        for basis in ("accrual", "cash")
    }
    by_item = _report(client, f"sales-by-item?{YEAR}&basis=cash")
    by_customer = _report(client, f"income-by-customer?{YEAR}&basis=cash")
    tax = _report(client, f"sales-tax?{YEAR}&basis=cash")
    return {
        "balance": balance,
        "net": net,
        "cash_items": D(str(by_item["total_amount"])),
        "cash_customers": D(str(by_customer["total_sales"])),
        "cash_tax": D(str(tax["total_tax"])),
        "statement": [
            (str(ln["date"]), ln["type"], D(ln["amount"])) for ln in activity["lines"]
        ],
    }


# ── the payment's credit ────────────────────────────────────────────────────


def test_a_payments_credit_is_paid_back(
    client, db_session, seed_accounts, seed_customer
):
    bank = seed_accounts["1000"]
    inv = _invoice(client, seed_customer.id, "2026-03-01", [{"rate": 100}])
    pay = _pay(client, seed_customer.id, 150, [(inv["id"], 100)])
    before = _picture(client, db_session, seed_customer.id)
    assert before["balance"] == -50 and before["net"] == {"accrual": 100, "cash": 150}

    r = _refund(client, pay, bank, 30, reference="2001")
    assert r.status_code == 201, r.text
    got = r.json()
    assert D(got["unapplied"]) == 20 and D(got["refunded"]) == 30
    (refund,) = got["refunds"]
    assert refund["reference"] == "2001" and refund["printable"] is True
    assert refund["account_name"] == bank.name
    assert _lines(db_session, refund["id"]) == {
        BASIS_BOTH: [(bank.account_number, 0, 30), ("1100", 30, 0)],
        BASIS_CASH: [("1100", 0, 30), ("4950", 30, 0)],
    }
    after = _picture(client, db_session, seed_customer.id)
    assert after["balance"] == -20
    assert after["net"] == {"accrual": 100, "cash": 120}
    assert after["cash_items"] == after["cash_customers"] == 120
    assert ("2026-03-20", "Refund", D(30)) in after["statement"]
    assert [x for x in after["statement"] if x[1] != "Refund"] == before["statement"]

    # the rest, with no amount given: all that is left
    got = _refund(client, pay, bank).json()
    assert D(got["unapplied"]) == 0 and D(got["refunded"]) == 50
    assert _picture(client, db_session, seed_customer.id)["balance"] == 0
    credits = client.get(f"/api/customers/{seed_customer.id}/credits").json()
    assert credits["credits"] == []

    # the voids put everything back exactly
    for refund in got["refunds"]:
        assert _void(client, pay, refund["id"]).status_code == 200
    assert _picture(client, db_session, seed_customer.id) == before
    r = _void(client, pay, refund["id"])
    assert r.status_code == 400 and "already void" in r.json()["detail"]


def test_the_balance_is_right_on_each_side_of_the_refunds_date(
    client, db_session, seed_accounts, seed_customer
):
    pay = _pay(client, seed_customer.id, 80)
    memo = _memo(client, seed_customer.id, 40)
    assert _refund(client, pay, seed_accounts["1000"]).status_code == 201
    assert _refund(client, memo, seed_accounts["1000"], 15).status_code == 201
    for as_of, owed in (("2026-03-19", -120), ("2026-03-20", -25)):
        assert _picture(client, db_session, seed_customer.id, as_of)["balance"] == owed


def test_what_was_refunded_can_not_be_used_again(
    client, db_session, seed_accounts, seed_customer
):
    bank = seed_accounts["1000"]
    pay = _pay(client, seed_customer.id, 100)
    memo = _memo(client, seed_customer.id, 100)
    inv = _invoice(client, seed_customer.id, "2026-03-15", [{"rate": 100}])
    for doc in (pay, memo):
        r = _refund(client, doc, bank, 100.01)
        assert r.status_code == 400 and "$100.00 left" in r.json()["detail"]
        assert _refund(client, doc, bank, 60).status_code == 201
        assert _refund(client, doc, bank, 40.01).status_code == 400
    r = client.post(
        f"/api/payments/{pay['id']}/apply",
        json={"allocations": [{"invoice_id": inv["id"], "amount": 41}]},
    )
    assert r.status_code == 400, r.text
    r = client.post(
        f"/api/credit-memos/{memo['id']}/apply",
        json={"invoice_id": inv["id"], "amount": 41},
    )
    assert r.status_code == 400, r.text
    for doc, kind in ((pay, "payments"), (memo, "credit-memos")):
        # neither is voided from under its refund
        r = client.post(f"/api/{kind}/{doc['id']}/void")
        assert r.status_code == 409 and "Void the refund first" in r.json()["detail"]
        assert _refund(client, doc, bank, 40).status_code == 201
        r = _refund(client, doc, bank, 1)
        assert r.status_code == 400 and "Nothing is left" in r.json()["detail"]
    _picture(client, db_session, seed_customer.id)


def test_two_refunds_at_once_spend_the_credit_once(tmp_path):
    """Two connections to one company file: the second waits for the first
    and reads what it left."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.database import Base, enable_sqlite_tuning
    from app.models.accounts import AccountType

    engine = create_engine(
        f"sqlite:///{tmp_path / 'books.db'}", connect_args={"check_same_thread": False}
    )
    enable_sqlite_tuning(engine)
    Base.metadata.create_all(engine)
    Local = sessionmaker(bind=engine)
    with Local() as db:
        bank = Account(
            account_number="1000",
            name="Checking",
            account_type=AccountType.ASSET,
            bank_kind="bank",
        )
        db.add_all(
            [
                bank,
                Account(
                    account_number="1100",
                    name="Accounts Receivable",
                    account_type=AccountType.ASSET,
                ),
                Customer(id=1, name="Test Customer"),
                Payment(id=1, customer_id=1, date=date(2026, 3, 10), amount=100),
            ]
        )
        db.commit()
        data = CreditRefundCreate(
            date=date(2026, 3, 20), amount="100", account_id=bank.id
        )
    together = threading.Barrier(2)
    results = []

    def refund():
        with Local() as db:
            # this request has already read the payment, whole
            assert cr.payment_credit(db, db.get(Payment, 1)) == 100
            db.rollback()
            together.wait(10)
            try:
                cr.post_refund(db, cr.PAYMENT_REFUND, 1, data)
                db.commit()
                results.append(201)
            except HTTPException as exc:
                results.append(exc.status_code)

    threads = [threading.Thread(target=refund) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == [201, 400]
    with Local() as db:
        assert cr.refunded_amount(db, cr.PAYMENT_REFUND, 1) == 100
    engine.dispose()


def test_the_same_request_sent_twice_is_one_refund(
    client, db_session, seed_accounts, seed_customer
):
    pay = _pay(client, seed_customer.id, 100)
    memo = _memo(client, seed_customer.id, 100)
    for path in (f"payments/{pay['id']}", f"credit-memos/{memo['id']}"):
        body = {"date": "2026-03-20", "account_id": seed_accounts["1000"].id}
        body["amount"] = 25
        for _ in range(2):
            r = client.post(
                f"/api/{path}/refund",
                json=body,
                headers={"Idempotency-Key": f"refund-{path.replace('/', '-')}"},
            )
            assert r.status_code == 201, r.text
            assert len(r.json()["refunds"]) == 1


# ── the credit memo's balance ───────────────────────────────────────────────


def test_a_credit_memo_is_paid_back_in_parts(
    client, db_session, seed_accounts, seed_customer
):
    """The cash basis takes back the memo's own sale and tax, in parts that
    add up to them to the cent."""
    bank = seed_accounts["1000"]
    inv = _invoice(
        client, seed_customer.id, "2026-03-01", [{"rate": 200}], tax_rate=0.07
    )
    _pay(client, seed_customer.id, 214, [(inv["id"], 214)])
    memo = _memo(client, seed_customer.id, 100, tax_rate=0.07)
    before = _picture(client, db_session, seed_customer.id)
    assert before["balance"] == -107 and before["net"] == {"accrual": 100, "cash": 200}

    ids = []
    for amount in (33.33, 33.33, 40.34):
        r = _refund(client, memo, bank, amount)
        assert r.status_code == 201, r.text
        ids.append(r.json()["refunds"][-1]["id"])
        _picture(client, db_session, seed_customer.id)
    got = r.json()
    assert got["status"] == "applied" and D(str(got["balance_remaining"])) == 0
    assert D(str(got["amount_refunded"])) == 107
    assert D(str(got["amount_applied"])) == 0
    first = _lines(db_session, ids[0])
    assert first[BASIS_BOTH] == [
        (bank.account_number, 0, D("33.33")),
        ("1100", D("33.33"), 0),
    ]
    assert first[BASIS_CASH] == [
        ("1100", 0, D("33.33")),
        ("2200", D("2.18"), 0),
        ("4000", D("31.15"), 0),
    ]
    taken = {}
    for i in ids:
        for number, debit, credit in _lines(db_session, i)[BASIS_CASH]:
            taken[number] = taken.get(number, 0) + debit - credit
    assert taken == {"1100": -107, "2200": 7, "4000": 100}

    after = _picture(client, db_session, seed_customer.id)
    assert after["balance"] == 0 and after["net"] == {"accrual": 100, "cash": 100}
    assert after["cash_items"] == after["cash_customers"] == 100
    assert after["cash_tax"] == 7  # what 2200 holds on both bases now
    rows = _report(client, f"income-by-customer?{YEAR}&basis=accrual")["items"]
    assert [D(str(r["total_balance"])) for r in rows] == [0]

    html = client.get(f"/api/credit-memos/{memo['id']}/print-preview").text
    assert "Refunded" in html and "$107.00" in html
    for i in ids:
        got = _void(client, memo, i).json()
    assert got["status"] == "issued" and D(str(got["balance_remaining"])) == 107
    assert _picture(client, db_session, seed_customer.id) == before
    html = client.get(f"/api/credit-memos/{memo['id']}/print-preview").text
    assert "Refunded" not in html


def test_a_returned_stock_items_cost_comes_back_with_its_sale(
    client, db_session, seed_accounts, seed_customer
):
    from tests.test_inventory import _create_bill_for_inventory, _seed_vendor

    item = Item(
        name="Widget",
        item_type=ItemType.PRODUCT,
        rate=D("50"),
        track_inventory=True,
        income_account_id=seed_accounts["4000"].id,
        asset_account_id=seed_accounts["1300"].id,
        expense_account_id=seed_accounts["5000"].id,
    )
    db_session.add(item)
    db_session.commit()
    vendor = _seed_vendor(db_session)
    _create_bill_for_inventory(client, vendor.id, item.id, 10, 20)
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-10-10",
            "tax_rate": 0,
            "lines": [
                {
                    "item_id": item.id,
                    "description": "Widget",
                    "quantity": 4,
                    "rate": 50,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    _pay(client, seed_customer.id, 200, [(r.json()["id"], 200)], day="2026-10-11")
    memo = _memo(client, seed_customer.id, 50, day="2026-10-12", item_id=item.id, qty=2)
    assert _refund(client, memo, seed_accounts["1000"], day="2026-10-13").is_success
    pl = _report(client, f"profit-loss?{YEAR}&basis=cash")
    by_item = _report(client, f"sales-by-item?{YEAR}&basis=cash")
    (row,) = by_item["items"]
    assert (row["quantity"], row["amount"]) == (2, 100)
    assert D(str(by_item["total_cogs"])) == D(str(pl["total_cogs"])) == 40
    lines = _report(client, f"sales-by-item/lines?{YEAR}&basis=cash&item_id={item.id}")
    assert {(x["doc_type"], x["amount"]) for x in lines["lines"]} == {
        ("Invoice", 200.0),
        ("Credit Memo", -100.0),
    }


# ── the rules ───────────────────────────────────────────────────────────────


def test_what_a_refund_refuses(client, db_session, seed_accounts, seed_customer):
    bank = seed_accounts["1000"]
    pay = _pay(client, seed_customer.id, 100)
    memo = _memo(client, seed_customer.id, 100)
    for doc in (pay, memo):
        # not a bank or card account
        assert _refund(client, doc, seed_accounts["4000"], 5).status_code == 400
        for amount in (0, -5):
            assert _refund(client, doc, bank, amount).status_code in (400, 422)
        assert _refund(client, doc, bank, 5.005).status_code == 422
        r = _refund(client, doc, bank, 5, day="2026-03-01")
        assert r.status_code == 400 and "before that" in r.json()["detail"]
    for path in ("payments", "credit-memos"):
        r = client.post(
            f"/api/{path}/99999/refund",
            json={"date": "2026-03-20", "account_id": bank.id},
        )
        assert r.status_code == 404
    # a refund is voided on its own document only
    refund = _refund(client, pay, bank, 5).json()["refunds"][0]
    assert _void(client, memo, refund["id"]).status_code == 404
    own_entry = db_session.get(Payment, pay["id"]).transaction_id
    assert _void(client, pay, own_entry).status_code == 404
    assert (
        client.post(f"/api/payments/{pay['id']}/refunds/99999/void").status_code == 404
    )
    # a void document has nothing to refund
    gone = _pay(client, seed_customer.id, 10)
    client.post(f"/api/payments/{gone['id']}/void")
    r = _refund(client, gone, bank)
    assert r.status_code == 400 and "void" in r.json()["detail"]
    # a closed period, to post into or to void in
    assert client.put("/api/settings", json={"closing_date": "2026-03-31"}).is_success
    assert _refund(client, pay, bank, 5).status_code == 403
    assert _refund(client, memo, bank, 5).status_code == 403
    assert _void(client, pay, refund["id"]).status_code == 403
    assert _refund(client, pay, bank, 5, day="2026-04-01").status_code == 201


def test_a_negative_payment_points_at_refund(client, seed_accounts, seed_customer):
    r = client.post(
        "/api/payments",
        json={"customer_id": seed_customer.id, "date": "2026-03-10", "amount": -5},
    )
    assert r.status_code in (400, 422)
    assert "choose Refund" in r.text


def test_a_reconciled_refund_is_not_voided(
    client, db_session, seed_accounts, seed_customer
):
    from app.models.banking import Reconciliation

    pay = _pay(client, seed_customer.id, 100)
    refund = _refund(client, pay, seed_accounts["1000"]).json()["refunds"][0]
    rec = Reconciliation(
        account_id=seed_accounts["1000"].id,
        statement_date=date(2026, 3, 31),
        statement_balance=0,
    )
    db_session.add(rec)
    db_session.flush()
    txn = db_session.get(Transaction, refund["id"])
    for line in txn.lines:
        if line.account_id == seed_accounts["1000"].id:
            line.reconciliation_id = rec.id
    db_session.commit()
    r = _void(client, pay, refund["id"])
    assert r.status_code == 400 and "reconcil" in r.json()["detail"].lower()


def test_the_register_names_it_and_prints_its_check(
    client, db_session, seed_accounts, seed_customer
):
    bank, card = seed_accounts["1000"], seed_accounts["2100"]
    seed_customer.bill_address1 = "12 Example Road"
    db_session.commit()
    pay = _pay(client, seed_customer.id, 100)
    memo = _memo(client, seed_customer.id, 100)
    ids = [
        _refund(client, doc, bank, 40, reference=ref).json()["refunds"][0]["id"]
        for doc, ref in ((pay, "3001"), (memo, "3002"))
    ]
    rows = {
        e["transaction_id"]: e
        for e in client.get(f"/api/banking/check-register?account_id={bank.id}").json()[
            "entries"
        ]
    }
    for i in ids:
        row = rows[i]
        assert row["payee"] == "Test Customer" and row["payment"] == 40
        assert row["printable"] is True and row["voidable"] is False
        assert "Refund" in str(row)
    from app.routes.checks import register_check_data

    data = register_check_data(db_session, ids[1])
    assert data["payee"] == "Test Customer" and data["amount"] == 40
    assert data["payee_address"] == ["Test Customer", "12 Example Road"]
    assert [d["amount"] for d in data["details"]] == [40]
    assert "Receivable" not in data["details"][0]["description"]
    r = client.get(f"/api/checks/print?transaction_id={ids[0]}")
    assert r.status_code == 200
    # the journal sends the person to the payment to void it
    r = client.post(f"/api/journal/{ids[0]}/void")
    assert r.status_code == 400, r.text
    # one paid by card has no check
    r = _refund(client, pay, card, 10)
    assert r.status_code == 201, r.text
    assert r.json()["refunds"][-1]["printable"] is False
    # a number already used is asked about, when the company wants that
    client.put("/api/settings", json={"warn_duplicate_check_number": "true"})
    assert _refund(client, pay, bank, 5, reference="3002").status_code == 409
    r = _refund(
        client,
        pay,
        bank,
        5,
        reference="3002",
        query="?allow_duplicate_check_number=true",
    )
    assert r.status_code == 201


def test_the_customers_statement_prints_the_refund(
    client, db_session, seed_accounts, seed_customer
):
    from app.routes.reports.receivables import statement_activity
    from app.services.pdf_service import _render

    pay = _pay(client, seed_customer.id, 100)
    before = statement_activity(db_session, seed_customer, date(2026, 12, 31))
    assert before["total_refunds"] == 0
    page = dict(customer=seed_customer, as_of_date=date(2026, 12, 31))
    assert "Refund" not in _render("statement_pdf.html", {}, activity=before, **page)
    _refund(client, pay, seed_accounts["1000"], 60, reference="3001")
    db_session.expire_all()
    after = statement_activity(db_session, seed_customer, date(2026, 12, 31))
    assert after["total_refunds"] == 60 and after["balance_due"] == -40
    html = _render("statement_pdf.html", {}, activity=after, **page)
    assert "Total Refunds" in html and "3001" in html


@pytest.mark.parametrize(
    "role, code", [("bookkeeper", 201), ("readonly", 403), (ROLE_ACCOUNTANT, 403)]
)
def test_who_may_refund(client, db_session, seed_accounts, seed_customer, role, code):
    """The sign-ins and API tokens that may record a payment, no others."""
    bank = seed_accounts["1000"]
    pay = _pay(client, seed_customer.id, 100)
    memo = _memo(client, seed_customer.id, 100)
    token = client.post("/api/tokens", json={"label": "t", "role": role}).json()
    _mk_user(db_session, "someone", "long-enough-" + role, role)
    void_code = 200 if code == 201 else code
    for signed_in in (True, False):
        if signed_in:
            _login_as(client, "someone", "long-enough-" + role)
        else:
            client.post("/api/auth/logout")
            client.headers["Authorization"] = f"Bearer {token['token']}"
        for doc in (pay, memo):
            r = _refund(client, doc, bank, 5)
            assert r.status_code == code, r.text
            refund_id = r.json()["refunds"][0]["id"] if code == 201 else 1
            assert _void(client, doc, refund_id).status_code == void_code
    del client.headers["Authorization"]
    assert _refund(client, pay, bank, 5).status_code == 401
    assert db_session.query(CreditMemo).count() == 1
