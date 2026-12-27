"""Closing a period says what it leaves on the cash basis's unapplied accounts (#1843).

A period is filed, on the cash basis, as it reads on the day it is closed.
Money received and not applied to an invoice by then is income of that period
(Unapplied Cash Payment Income), money paid and not applied to a bill is
expense of it (Unapplied Cash Bill Payment Expense), and both stay there once
it is closed. The Settings page asks this before saving a later closing date.
"""

from decimal import Decimal

from tests.test_cash_basis import (
    _account_id,
    _amount,
    _bill,
    _bill_payment,
    _invoice,
    _payment,
    _pl,
    _vendor,
)

D = Decimal


def _ask(client, through):
    r = client.get(f"/api/settings/closing-date/unapplied?through={through}")
    assert r.status_code == 200, r.text
    return r.json()


def test_books_with_nothing_unapplied_say_nothing(client, seed_accounts, seed_customer):
    inv = _invoice(client, seed_customer.id, "2026-06-10", [{"rate": 400}])
    _payment(client, seed_customer.id, "2026-06-12", 400, [(inv["id"], 400)])
    got = _ask(client, "2026-06-30")
    assert (got["through"], got["after"]) == ("2026-06-30", None)
    assert (got["received"], got["paid"]) == ("0.00", "0.00")


def test_a_prepayment_and_an_overpaid_vendor_are_what_the_cash_reports_show(
    client, seed_accounts, seed_customer
):
    _payment(client, seed_customer.id, "2026-06-01", 400)
    vendor = _vendor(client)
    _bill_payment(client, vendor["id"], "2026-06-25", 40)
    got = _ask(client, "2026-06-30")
    assert (got["received"], got["paid"]) == ("400.00", "40.00")
    june = _pl(client, "2026-06-01", "2026-06-30", basis="cash")
    assert _amount(june, "4950") == D(got["received"])
    assert _amount(june, "6990") == D(got["paid"])
    # the accounts are named as the chart names them
    names = {a["account_number"]: a["name"] for a in client.get("/api/accounts").json()}
    assert got["received_account"] == names["4950"]
    assert got["paid_account"] == names["6990"]


def test_only_what_is_dated_on_or_before_the_date_counts(
    client, seed_accounts, seed_customer
):
    _payment(client, seed_customer.id, "2026-06-01", 400)
    _payment(client, seed_customer.id, "2026-07-02", 150)
    assert _ask(client, "2026-05-31")["received"] == "0.00"
    assert _ask(client, "2026-06-30")["received"] == "400.00"
    assert _ask(client, "2026-07-31")["received"] == "550.00"


def test_what_was_applied_by_the_date_is_not_counted(
    client, seed_accounts, seed_customer
):
    cust = seed_customer.id
    pay = _payment(client, cust, "2026-06-01", 400)
    inv = _invoice(client, cust, "2026-06-10", [{"rate": 250}])
    r = client.post(
        f"/api/payments/{pay['id']}/apply",
        json={"allocations": [{"invoice_id": inv["id"], "amount": 250}]},
    )
    assert r.status_code == 200, r.text
    assert _ask(client, "2026-06-30")["received"] == "150.00"

    vendor = _vendor(client)
    bill = _bill(
        client,
        vendor["id"],
        "2026-06-05",
        [{"rate": 60, "account_id": _account_id(client, "6000")}],
    )
    _bill_payment(client, vendor["id"], "2026-06-25", 100, [(bill["id"], 60)])
    assert _ask(client, "2026-06-30")["paid"] == "40.00"


def test_a_period_already_closed_is_not_asked_about_again(
    client, seed_accounts, seed_customer
):
    _payment(client, seed_customer.id, "2026-06-01", 400)
    _payment(client, seed_customer.id, "2026-07-02", 150)
    r = client.put("/api/settings", json={"closing_date": "2026-06-30"})
    assert r.status_code == 200, r.text
    # the date in force, or an earlier one, closes nothing new
    for through in ("2026-06-30", "2026-05-31"):
        got = _ask(client, through)
        assert (got["after"], got["received"], got["paid"]) == (
            "2026-06-30",
            "0.00",
            "0.00",
        )
    # a later one answers for the dates after the one in force
    got = _ask(client, "2026-07-31")
    assert (got["after"], got["received"]) == ("2026-06-30", "150.00")


def test_the_question_changes_nothing(client, db_session, seed_accounts, seed_customer):
    from app.models.accounts import Account
    from app.models.transactions import Transaction

    before = (db_session.query(Account).count(), db_session.query(Transaction).count())
    _ask(client, "2026-06-30")
    db_session.expire_all()
    after = (db_session.query(Account).count(), db_session.query(Transaction).count())
    assert before == after


def test_a_date_that_is_not_one_is_refused(client, seed_accounts):
    assert (
        client.get("/api/settings/closing-date/unapplied?through=soon").status_code
        == 422
    )
