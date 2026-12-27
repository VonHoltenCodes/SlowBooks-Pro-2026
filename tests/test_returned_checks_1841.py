"""A customer's payment the bank returned (#1841).

The return is its own entry on the day the bank took the money back: Accounts
Receivable is owed again and the bank account the money went into goes down,
by the payment's amount and by the bank's fee. The cash-basis income comes
out on that day. The payment and its deposit keep their lines. After it, and
after its void, the customer's balance, the aging, the statement and Books
Check agree with the ledger.
"""

from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.invoices import Invoice
from app.models.items import Item
from app.models.payments import Payment
from app.models.transactions import (
    BASIS_BOTH,
    BASIS_CASH,
    Transaction,
    TransactionLine,
)
from tests.test_accountant_role import ROLE_ACCOUNTANT, _login_as, _mk_user
from tests.test_cash_basis import _invoice
from tests.test_customer_refunds_1840 import _lines, _pay, _picture, _refund, _report

# every figure stored is its definition at the end of each test (#1843)
pytestmark = pytest.mark.usefixtures("figures_agree")

D = Decimal


def _return(client, pay, day="2026-03-20", **extra):
    return client.post(f"/api/payments/{pay['id']}/return", json={"date": day, **extra})


def _void_return(client, pay):
    return client.post(f"/api/payments/{pay['id']}/return/void")


def _ok(r, code=201):
    assert r.status_code == code, r.text
    return r.json()


def _bank_balance(db, account):
    db.expire_all()
    return sum(
        (
            D(ln.debit) - D(ln.credit)
            for ln in db.query(TransactionLine).filter_by(account_id=account.id)
        ),
        D(0),
    )


def _deposit(client, db, account, pays, day="2026-03-12"):
    ids = [
        ln.id
        for p in pays
        for ln in db.get(Payment, p["id"]).transaction.lines
        if ln.debit > 0
    ]
    return _ok(
        client.post(
            "/api/deposits",
            json={
                "deposit_to_account_id": account.id,
                "date": day,
                "line_ids": ids,
            },
        ),
        200,
    )


def _held(client, cid, amount, allocations=(), **extra):
    """A payment waiting in Undeposited Funds."""
    return _pay(client, cid, amount, allocations, **extra)


def _to_bank(client, cid, amount, bank, allocations=(), **extra):
    return _pay(
        client, cid, amount, allocations, deposit_to_account_id=bank.id, **extra
    )


def test_a_returned_check_is_owed_again(
    client, db_session, seed_accounts, seed_customer
):
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    pay = _to_bank(client, cid, 150, bank, [(inv["id"], 100)], check_number="1042")
    before = _picture(client, db_session, cid)
    entry = _lines(db_session, db_session.get(Payment, pay["id"]).transaction_id)
    assert before["balance"] == -50 and before["net"] == {"accrual": 100, "cash": 150}

    expense = seed_accounts["6000"]
    got = _ok(
        _return(
            client,
            pay,
            bank_fee=12,
            bank_fee_account_id=expense.id,
        )
    )
    assert D(got["unapplied"]) == 0 and got["is_voided"] is False
    back = got["returned"]
    assert back["date"] == "2026-03-20" and back["account_name"] == bank.name
    assert D(back["amount"]) == 150 and D(back["bank_fee"]) == 12
    assert back["fee_invoice_id"] is None
    assert _lines(db_session, back["id"]) == {
        BASIS_BOTH: sorted(
            [
                (bank.account_number, 0, 150),
                (bank.account_number, 0, 12),
                ("1100", 150, 0),
                (expense.account_number, 12, 0),
            ]
        ),
        BASIS_CASH: sorted(
            [("1100", 0, 150), ("4000", 100, 0), ("4950", 50, 0)],
        ),
    }
    # the payment's own entry is what it was
    txn_id = db_session.get(Payment, pay["id"]).transaction_id
    assert _lines(db_session, txn_id) == entry
    assert _bank_balance(db_session, bank) == -12

    invoice = client.get(f"/api/invoices/{inv['id']}").json()
    assert D(invoice["balance_due"]) == 100 and D(invoice["amount_paid"]) == 0
    assert invoice["status"] == "sent"
    assert [
        (m["kind"], m["id"], m["date"], D(m["amount"]))
        for m in invoice["applied_money"]
    ] == [
        ("payment", pay["id"], "2026-03-10", 100),
        ("returned", pay["id"], "2026-03-20", -100),
    ]
    after = _picture(client, db_session, cid)
    assert after["balance"] == 100
    assert after["net"] == {"accrual": 88, "cash": -12}
    assert after["cash_items"] == after["cash_customers"] == 0
    assert after["statement"] == before["statement"] + [
        ("2026-03-20", "Returned Check", D(150))
    ]
    credits = client.get(f"/api/customers/{cid}/credits").json()
    assert credits["credits"] == []

    # the void puts everything back exactly
    got = _ok(_void_return(client, pay), 200)
    assert got["returned"] is None and D(got["unapplied"]) == 50
    assert _picture(client, db_session, cid) == before
    assert _bank_balance(db_session, bank) == 150
    invoice = client.get(f"/api/invoices/{inv['id']}").json()
    assert invoice["status"] == "paid" and D(invoice["balance_due"]) == 0
    r = _void_return(client, pay)
    assert r.status_code == 400 and "no return to void" in r.json()["detail"]
    # and it can be returned, or voided, as before
    _ok(_return(client, pay))
    _ok(_void_return(client, pay), 200)
    _ok(client.post(f"/api/payments/{pay['id']}/void"), 200)
    assert _picture(client, db_session, cid)["balance"] == 100


def test_the_money_leaves_the_account_its_deposit_went_to(
    client, db_session, seed_accounts, seed_customer
):
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    pay = _held(client, cid, 100, [(inv["id"], 100)])
    other = _held(client, cid, 40)
    r = _return(client, pay)
    assert r.status_code == 400
    assert "still in Undeposited Funds" in r.json()["detail"]
    assert "Void the payment instead" in r.json()["detail"]

    dep_id = _deposit(client, db_session, bank, [pay, other])["transaction_id"]
    deposit = _lines(db_session, dep_id)
    r = _return(client, pay, day="2026-03-11")
    assert r.status_code == 400 and "deposited on 2026-03-12" in r.json()["detail"]

    before = _picture(client, db_session, cid)
    back = _ok(_return(client, pay))["returned"]
    assert back["account_id"] == bank.id
    assert _lines(db_session, dep_id) == deposit
    assert _bank_balance(db_session, bank) == 40
    assert _bank_balance(db_session, seed_accounts["1200"]) == 0
    _picture(client, db_session, cid)

    # the deposit can't drop the payment, move past the return or be voided
    line = {
        p["id"]: next(
            ln.id
            for ln in db_session.get(Payment, p["id"]).transaction.lines
            if ln.debit > 0
        )
        for p in (pay, other)
    }
    for change in ({"line_ids": [line[other["id"]]]}, {"date": "2026-03-21"}):
        r = client.put(f"/api/deposits/{dep_id}", json=change)
        assert r.status_code == 409 and "returned" in r.json()["detail"], r.text
    r = client.post(f"/api/deposits/{dep_id}/void")
    assert r.status_code == 409 and "Void the return" in r.json()["detail"]
    assert client.put(
        f"/api/deposits/{dep_id}", json={"line_ids": [line[pay["id"]]]}
    ).is_success

    assert client.put(
        f"/api/deposits/{dep_id}", json={"line_ids": list(line.values())}
    ).is_success
    _ok(_void_return(client, pay), 200)
    assert _picture(client, db_session, cid) == before


def test_a_deposit_that_names_no_payments_asks_for_the_account(
    client, db_session, seed_accounts, seed_customer
):
    bank = seed_accounts["1000"]
    pay = _held(client, seed_customer.id, 100)
    _ok(
        client.post(
            "/api/deposits",
            json={
                "deposit_to_account_id": bank.id,
                "date": "2026-03-12",
                "total": 100,
            },
        ),
        200,
    )
    r = _return(client, pay)
    assert r.status_code == 400 and "Choose the bank account" in r.json()["detail"]
    r = _return(client, pay, bank_account_id=seed_accounts["4000"].id)
    assert r.status_code == 400 and "bank account" in r.json()["detail"]
    back = _ok(_return(client, pay, bank_account_id=bank.id))["returned"]
    assert back["account_id"] == bank.id
    assert _bank_balance(db_session, bank) == 0
    _picture(client, db_session, seed_customer.id)


def test_the_customers_fee_is_a_new_invoice(
    client, db_session, seed_accounts, seed_customer
):
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    pay = _to_bank(client, cid, 100, bank, [(inv["id"], 100)], check_number="1042")
    seed_customer.credit_limit = 10  # the return is a fact; no limit stops it
    db_session.commit()
    before = _picture(client, db_session, cid)

    # on the app's usual income account
    back = _ok(_return(client, pay, customer_fee=25))["returned"]
    fee = client.get(f"/api/invoices/{back['fee_invoice_id']}").json()
    assert fee["invoice_number"] == back["fee_invoice_number"]
    assert fee["date"] == "2026-03-20" and D(fee["total"]) == 25
    assert D(fee["tax_amount"]) == 0
    assert fee["lines"][0]["description"] == (
        "Returned check fee, payment of 2026-03-10 (check 1042)"
    )
    assert _lines(
        db_session, db_session.get(Invoice, back["fee_invoice_id"]).transaction_id
    )["accrual"] == [("1100", 25, 0), ("4000", 0, 25)]
    assert _picture(client, db_session, cid)["balance"] == 125
    # voiding the return takes an unpaid fee with it
    got = _ok(_void_return(client, pay), 200)
    assert "was voided" in got["notice"]
    assert client.get(f"/api/invoices/{fee['id']}").json()["status"] == "void"
    after = _picture(client, db_session, cid)
    assert after["balance"] == before["balance"] and after["net"] == before["net"]

    # on an income account that was picked, twice: one item carries it
    income = db_session.query(Account).filter_by(account_number="4800").first()
    if income is None:
        from app.models.accounts import AccountType

        income = Account(
            account_number="4800", name="Late Fees", account_type=AccountType.INCOME
        )
        db_session.add(income)
        db_session.commit()
    for _ in range(2):
        back = _ok(
            _return(client, pay, customer_fee=30, customer_fee_account_id=income.id)
        )["returned"]
        txn_id = db_session.get(Invoice, back["fee_invoice_id"]).transaction_id
        assert ("4800", 0, 30) in _lines(db_session, txn_id)["accrual"]
        last = _ok(_void_return(client, pay), 200)
    assert last["notice"]
    assert db_session.query(Item).filter(Item.name.like("Returned check%")).count() == 1

    # one that was paid since is left, and said
    back = _ok(_return(client, pay, customer_fee=25))["returned"]
    _to_bank(client, cid, 25, bank, [(back["fee_invoice_id"], 25)], day="2026-03-22")
    got = _ok(_void_return(client, pay), 200)
    assert "left as it is" in got["notice"]
    assert _picture(client, db_session, cid)["balance"] == 0


def test_the_cash_basis_takes_the_income_and_tax_back_on_the_day(
    client, db_session, seed_accounts, seed_customer
):
    """Three part payments, the middle one returned a month later: each month
    of the report and of the ledger agree, and what is paid again afterwards
    adds up to the invoice to the cent."""
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}], tax_rate=0.07)
    _to_bank(client, cid, 33.33, bank, [(inv["id"], 33.33)], day="2026-03-05")
    pay = _to_bank(client, cid, 33.34, bank, [(inv["id"], 33.34)], day="2026-03-06")
    before = _picture(client, db_session, cid)
    _ok(_return(client, pay, day="2026-04-10"))
    after = _picture(client, db_session, cid)
    assert after["balance"] == D("73.67")
    assert after["net"] == {"accrual": 100, "cash": D("31.15")}

    def month(name, first, last):
        dates = f"start_date=2026-{first}&end_date=2026-{last}"
        tax = _report(client, f"sales-tax?{dates}&basis=cash")
        assert tax["ledger"]["difference"] == 0, tax["ledger"]
        net = _report(client, f"profit-loss?{dates}&basis=cash")["net_income"]
        assert D(str(tax["total_sales"])) == D(str(net)), name
        return D(str(net)), D(str(tax["total_tax"]))

    march = month("march", "03-01", "03-31")
    april = month("april", "04-01", "04-30")
    assert april[0] < 0 and march[0] + april[0] == D("31.15")
    assert march[1] + april[1] == after["cash_tax"]

    # paid again, whole
    _to_bank(client, cid, 73.67, bank, [(inv["id"], 73.67)], day="2026-05-02")
    may = month("may", "05-01", "05-31")
    assert march[0] + april[0] + may[0] == 100
    assert march[1] + april[1] + may[1] == 7
    assert _picture(client, db_session, cid)["balance"] == 0
    # so the return can't be undone under it
    r = _void_return(client, pay)
    assert r.status_code == 409 and "Void what was paid" in r.json()["detail"]
    again = client.get("/api/payments").json()
    paid = next(p for p in again if p["date"] == "2026-05-02")
    _ok(client.post(f"/api/payments/{paid['id']}/void"), 200)
    _ok(_void_return(client, pay), 200)
    end = _picture(client, db_session, cid)
    assert end["net"] == before["net"] and end["cash_tax"] == before["cash_tax"]
    assert end["balance"] == before["balance"]


def test_the_balance_is_right_on_each_side_of_the_returns_date(
    client, db_session, seed_accounts, seed_customer
):
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    pay = _to_bank(client, cid, 130, bank, [(inv["id"], 100)])
    _ok(_return(client, pay))
    for as_of, owed in (
        ("2026-03-09", 100),
        ("2026-03-10", -30),
        ("2026-03-19", -30),
        ("2026-03-20", 100),
    ):
        assert _picture(client, db_session, cid, as_of)["balance"] == owed
    # the invoice voided after the return: the payment was a credit until then
    _ok(client.post(f"/api/invoices/{inv['id']}/void"), 200)
    assert _picture(client, db_session, cid)["balance"] == 0
    r = _void_return(client, pay)
    assert r.status_code == 409 and "has been voided since" in r.json()["detail"]


def test_a_returned_payment_is_spent(client, db_session, seed_accounts, seed_customer):
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    pay = _to_bank(client, cid, 100, bank)
    # a refund given from it stands in the way
    _ok(_refund(client, pay, bank, 10))
    r = _return(client, pay)
    assert r.status_code == 409 and "Void the refund first" in r.json()["detail"]
    refund_id = client.get(f"/api/payments/{pay['id']}").json()["refunds"][0]["id"]
    _ok(client.post(f"/api/payments/{pay['id']}/refunds/{refund_id}/void"), 200)

    _ok(_return(client, pay))
    before = _picture(client, db_session, cid)
    tries = {
        "return": {"date": "2026-03-21"},
        "refund": {"date": "2026-03-21", "account_id": bank.id},
        "apply": {"allocations": [{"invoice_id": inv["id"], "amount": 5}]},
        "void": {},
        "replace": {
            "customer_id": cid,
            "date": "2026-03-10",
            "amount": 90,
            "allocations": [],
        },
    }
    for action, body in tries.items():
        r = client.post(f"/api/payments/{pay['id']}/{action}", json=body)
        assert r.status_code == 409, (action, r.text)
        assert "returned this payment on 2026-03-20" in str(r.json()["detail"]), action
    assert _picture(client, db_session, cid) == before


def test_what_a_return_refuses(client, db_session, seed_accounts, seed_customer):
    bank, cid = seed_accounts["1000"], seed_customer.id
    expense, income = seed_accounts["6000"], seed_accounts["4000"]
    pay = _to_bank(client, cid, 100, bank)
    count = db_session.query(Transaction).count()
    for body, words in (
        ({"day": "2026-03-09"}, "dated 2026-03-10"),
        ({"bank_fee": 5}, "Choose the expense account"),
        ({"bank_fee": 5, "bank_fee_account_id": income.id}, "not an expense"),
        ({"bank_fee_account_id": expense.id}, "Enter the bank's fee"),
        ({"customer_fee": 5, "customer_fee_account_id": bank.id}, "not an income"),
        ({"customer_fee_account_id": income.id}, "Enter the fee"),
        # nothing of the fee's invoice stays behind a refusal after it
        ({"customer_fee": 5, "bank_fee": 5}, "Choose the expense account"),
        ({"bank_account_id": seed_accounts["1200"].id}, "went into"),
    ):
        r = _return(client, pay, **body)
        assert r.status_code == 400 and words in r.json()["detail"], (body, r.text)
    for body in ({"bank_fee": 1.005}, {"customer_fee": -1}, {"bogus": 1}):
        assert _return(client, pay, **body).status_code == 422, body
    db_session.expire_all()
    assert db_session.query(Transaction).count() == count
    assert db_session.query(Invoice).count() == 0
    assert _return(client, {"id": 999}).status_code == 404

    gone = _to_bank(client, cid, 20, bank)
    _ok(client.post(f"/api/payments/{gone['id']}/void"), 200)
    r = _return(client, gone)
    assert r.status_code == 400 and "void" in r.json()["detail"]


def test_the_closing_date_is_held_to_the_return_not_the_payment(
    client, db_session, seed_accounts, seed_customer
):
    pay = _to_bank(client, seed_customer.id, 100, seed_accounts["1000"])
    assert client.put("/api/settings", json={"closing_date": "2026-03-31"}).is_success
    assert _return(client, pay).status_code == 403
    _ok(_return(client, pay, day="2026-04-02"))
    assert client.put("/api/settings", json={"closing_date": "2026-04-30"}).is_success
    assert _void_return(client, pay).status_code == 403


def test_a_reconciled_payment_can_still_be_returned(
    client, db_session, seed_accounts, seed_customer
):
    from datetime import date

    from app.models.banking import Reconciliation, ReconciliationStatus

    bank = seed_accounts["1000"]
    pay = _to_bank(client, seed_customer.id, 100, bank)

    def reconcile(txn_id, day):
        recon = Reconciliation(
            account_id=bank.id,
            statement_date=day,
            statement_balance=0,
            status=ReconciliationStatus.COMPLETED,
        )
        db_session.add(recon)
        db_session.flush()
        for ln in db_session.get(Transaction, txn_id).lines:
            if ln.account_id == bank.id:
                ln.reconciliation_id = recon.id
                ln.cleared = True
        db_session.commit()

    reconcile(db_session.get(Payment, pay["id"]).transaction_id, date(2026, 3, 15))
    r = client.post(f"/api/payments/{pay['id']}/void")
    assert r.status_code == 400 and "use Returned Check" in r.json()["detail"]
    back = _ok(_return(client, pay))["returned"]
    # the return is on a statement of its own next month, and stays then
    reconcile(back["id"], date(2026, 4, 15))
    r = _void_return(client, pay)
    assert r.status_code == 400 and "reconciliation" in r.json()["detail"]


def test_where_a_return_is_shown(client, db_session, seed_accounts, seed_customer):
    from app.models.contacts import Customer
    from app.routes.reports.receivables import statement_activity
    from datetime import date

    bank, cid = seed_accounts["1000"], seed_customer.id
    name = seed_customer.name
    pay = _to_bank(client, cid, 100, bank, check_number="1042")
    back = _ok(
        _return(client, pay, bank_fee=12, bank_fee_account_id=seed_accounts["6000"].id)
    )["returned"]
    register = client.get(f"/api/banking/check-register?account_id={bank.id}").json()
    rows = [
        r
        for r in (register["entries"] if isinstance(register, dict) else register)
        if r.get("transaction_id") == back["id"]
    ]
    assert rows and all("Returned check" in str(r) and name in str(r) for r in rows)
    assert f"/#/payments/{pay['id']}" in str(rows)
    shown = next(p for p in client.get("/api/payments").json() if p["id"] == pay["id"])
    assert shown["returned"]["id"] == back["id"]

    activity = statement_activity(
        db_session, db_session.get(Customer, cid), date(2026, 12, 31)
    )
    (line,) = [ln for ln in activity["lines"] if ln["type"] == "Returned Check"]
    assert line["number"] == "1042" and activity["total_returned"] == 100
    assert "returned by the bank" in line["description"]
    pdf = client.get(f"/api/reports/customer-statement/{cid}/pdf?as_of_date=2026-12-31")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"


def test_the_same_request_sent_twice_is_one_return(
    client, db_session, seed_accounts, seed_customer
):
    pay = _to_bank(client, seed_customer.id, 100, seed_accounts["1000"])
    ids = set()
    for _ in range(2):
        r = client.post(
            f"/api/payments/{pay['id']}/return",
            json={"date": "2026-03-20", "customer_fee": 25},
            headers={"Idempotency-Key": "return-once"},
        )
        ids.add(_ok(r)["returned"]["id"])
    assert len(ids) == 1 and db_session.query(Invoice).count() == 1


@pytest.mark.parametrize(
    "role,code",
    [("bookkeeper", 201), ("readonly", 403), (ROLE_ACCOUNTANT, 403)],
)
def test_who_may_record_a_return(
    client, db_session, seed_accounts, seed_customer, role, code
):
    """The sign-ins and API tokens that may record a payment, no others."""
    pay = _to_bank(client, seed_customer.id, 100, seed_accounts["1000"])
    token = client.post("/api/tokens", json={"label": "t", "role": role}).json()
    _mk_user(db_session, "someone", "long-enough-" + role, role)
    for signed_in in (True, False):
        if signed_in:
            _login_as(client, "someone", "long-enough-" + role)
        else:
            client.post("/api/auth/logout")
            client.headers["Authorization"] = f"Bearer {token['token']}"
        assert _return(client, pay).status_code == code
        assert _void_return(client, pay).status_code == (200 if code == 201 else code)
    del client.headers["Authorization"]
    assert _return(client, pay).status_code == 401


def test_a_fee_the_processor_kept_stays_spent(
    client, db_session, seed_accounts, seed_customer
):
    from app.routes.payments import create_payment
    from app.schemas.payments import PaymentCreate
    from app.services.processing_fees import Fee, taking_fee

    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    fee = Fee(D(3), seed_accounts["6000"].id)
    with taking_fee(fee):
        made = create_payment(
            PaymentCreate(
                customer_id=cid,
                date="2026-03-10",
                amount=100,
                deposit_to_account_id=bank.id,
                allocations=[{"invoice_id": inv["id"], "amount": 100}],
            ),
            db=db_session,
        )
    pay = {"id": made.id}
    assert _bank_balance(db_session, bank) == 97
    _ok(_return(client, pay))
    assert _bank_balance(db_session, bank) == -3
    after = _picture(client, db_session, cid)
    assert after["balance"] == 100 and after["net"] == {"accrual": 97, "cash": -3}


def test_a_parents_payment_of_a_sub_customers_invoice(
    client, db_session, seed_accounts, seed_customer
):
    """The parent paid its own invoice and one of its sub-customer's."""
    from datetime import date

    from app.models.contacts import Customer
    from app.routes.reports.receivables import statement_activity

    bank, parent = seed_accounts["1000"], seed_customer.id
    sub = _ok(
        client.post(
            "/api/customers",
            json={
                "name": "Unit 1",
                "parent_customer_id": parent,
                "bill_with_parent": True,
            },
        )
    )["id"]
    own = _invoice(client, parent, "2026-03-01", [{"rate": 100}])
    subs = _invoice(client, sub, "2026-03-01", [{"rate": 60}])
    pay = _to_bank(client, parent, 170, bank, [(own["id"], 100), (subs["id"], 60)])

    def due():
        db_session.expire_all()
        return [
            statement_activity(
                db_session, db_session.get(Customer, c), date(2026, 12, 31)
            )["balance_due"]
            for c in (parent, sub)
        ]

    before = due()
    _ok(_return(client, pay))
    aging = _report(client, "ar-aging?as_of_date=2026-12-31")
    assert D(str(aging["totals"]["total"])) == 160
    # the parent's statement carries what it is billed for its sub-customer
    assert due()[0] == 160
    assert _report(client, "books-check?as_of=2026-12-31")["differences"] == 0
    _ok(_void_return(client, pay), 200)
    assert due() == before


def test_a_discount_taken_with_it_can_then_be_voided(
    client, db_session, seed_accounts, seed_customer
):
    """The credit memo of an early-payment discount goes with its payment;
    once the bank returned that, it is the person's to keep or take back."""
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 100}])
    pay = _ok(
        client.post(
            "/api/payments",
            json={
                "customer_id": cid,
                "date": "2026-03-05",
                "amount": 98,
                "deposit_to_account_id": bank.id,
                "discount_account_id": seed_accounts["4000"].id,
                "allow_discount_override": True,
                "allocations": [{"invoice_id": inv["id"], "amount": 98, "discount": 2}],
            },
        )
    )
    memo = pay["discounts"][0]["credit_memo_id"]
    assert client.post(f"/api/credit-memos/{memo}/void").status_code >= 400
    _ok(_return(client, pay))
    assert _picture(client, db_session, cid)["balance"] == 98
    _ok(client.post(f"/api/credit-memos/{memo}/void"), 200)
    assert _picture(client, db_session, cid)["balance"] == 100


def test_the_check_that_paid_a_sales_receipt(
    client, db_session, seed_accounts, seed_customer
):
    """The sale stands and is owed, until it is paid again."""
    bank, cid = seed_accounts["1000"], seed_customer.id
    _ok(
        client.post(
            "/api/sales-receipts",
            json={
                "customer_id": cid,
                "date": "2026-03-10",
                "method": "Check",
                "deposit_to_account_id": bank.id,
                "tax_rate": 0,
                "lines": [{"description": "Sale", "quantity": 1, "rate": 80}],
            },
        )
    )
    before = _picture(client, db_session, cid)
    pay = client.get("/api/payments").json()[0]
    _ok(_return(client, pay))
    assert _picture(client, db_session, cid)["balance"] == 80
    (receipt,) = client.get("/api/invoices?is_sales_receipt=true").json()
    assert receipt["status"] == "sent" and D(receipt["balance_due"]) == 80
    _to_bank(client, cid, 80, bank, [(receipt["id"], 80)], day="2026-03-25")
    after = _picture(client, db_session, cid)
    assert after["balance"] == before["balance"] and after["net"] == before["net"]


def test_an_invoice_edited_while_the_payment_was_off_it(
    client, db_session, seed_accounts, seed_customer
):
    """The sales tax was put right between the return and its void: the cash
    basis reads the invoice as it is now, as it does when a paid one is
    edited."""
    bank, cid = seed_accounts["1000"], seed_customer.id
    inv = _invoice(client, cid, "2026-03-01", [{"rate": 107}])
    pay = _to_bank(client, cid, 107, bank, [(inv["id"], 107)])
    _ok(_return(client, pay))
    r = client.put(
        f"/api/invoices/{inv['id']}",
        json={
            "tax_rate": 0.07,
            "lines": [{"description": "Sale", "quantity": 1, "rate": 100}],
        },
    )
    _ok(r, 200)
    assert D(r.json()["total"]) == 107
    assert _picture(client, db_session, cid)["net"] == {"accrual": 100, "cash": 0}
    _ok(_void_return(client, pay), 200)
    after = _picture(client, db_session, cid)
    assert after["net"] == {"accrual": 100, "cash": 100}
    assert after["cash_tax"] == 7 and after["balance"] == 0
