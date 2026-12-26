"""An expense entered for a 1099 vendor (Enter Expense) is on the vendor's
1099 (#1814). The totals added up bill payments and register entries (#590)
only, so a contractor paid from Checking with Enter Expense showed $0. The
paid-from account decides, as for a bill payment (#1756): a card is out."""

# ruff: noqa: F811  (the imported fixtures are the tests' arguments)

import pytest

from app.models.accounts import Account, AccountType
from tests.test_1099_card_payments_1756 import (  # noqa: F401  (the fixtures)
    BANK,
    CARD,
    _on_the_forms,
    pay,
    plumber,
)


@pytest.fixture
def spend(client, seed_accounts, plumber):
    """Enter an expense for the plumber."""

    def _spend(amount, account=BANK, day="2026-06-01", **more):
        body = {
            "date": day,
            "vendor_id": plumber,
            "paid_from_account_id": seed_accounts[account].id,
            "amount": amount,
            **more,
        }
        if "lines" not in body:
            body["expense_account_id"] = seed_accounts["6000"].id
        r = client.post("/api/expenses", json=body)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return _spend


def test_an_expense_paid_from_the_bank_counts(client, plumber, spend):
    spend(2600)
    assert _on_the_forms(client, plumber) == (2600, True)


def test_an_expense_on_a_card_does_not(client, plumber, spend):
    spend(2600, CARD)
    assert _on_the_forms(client, plumber) == (0, False)


def test_it_adds_to_the_bill_payments(client, plumber, spend, pay):
    pay(1500, BANK)
    assert _on_the_forms(client, plumber) == (1500, False)
    spend(600)
    assert _on_the_forms(client, plumber) == (2100, True)


def test_petty_cash_counts(client, db_session, seed_accounts, plumber, spend):
    # an account with no bank kind: not a card, so no 1099-K covers it
    cash = Account(
        name="Petty Cash", account_number="1090", account_type=AccountType.ASSET
    )
    db_session.add(cash)
    db_session.commit()
    seed_accounts["1090"] = cash
    spend(2600, "1090")
    assert _on_the_forms(client, plumber) == (2600, True)


def test_only_the_expense_lines_count(client, seed_accounts, plumber, spend):
    # as a register entry's: the sales tax paid with it is not income to them
    tax = next(
        a
        for a in seed_accounts.values()
        if a.account_type == AccountType.LIABILITY and a.name.startswith("Sales Tax")
    )
    lines = [
        {"account_id": seed_accounts["6000"].id, "amount": 2100},
        {"account_id": tax.id, "amount": 400},
    ]
    spend(2500, lines=lines)
    assert _on_the_forms(client, plumber) == (2100, True)


def test_a_voided_expense_does_not_count(client, plumber, spend):
    spend(500)
    gone = spend(2600)
    assert client.post(f"/api/expenses/{gone}/void").status_code == 200
    assert _on_the_forms(client, plumber) == (500, False)


def test_a_changed_expense_counts_once(client, seed_accounts, plumber, spend):
    first = spend(2600)
    r = client.post(
        f"/api/expenses/{first}/replace",
        json={
            "date": "2026-06-01",
            "vendor_id": plumber,
            "expense_account_id": seed_accounts["6000"].id,
            "paid_from_account_id": seed_accounts[BANK].id,
            "amount": 2700,
        },
    )
    assert r.status_code in (200, 201), r.text
    assert _on_the_forms(client, plumber) == (2700, True)


def test_the_year_is_the_expenses_date(client, plumber, spend):
    spend(2600, day="2025-12-31")
    spend(700, day="2026-12-31")
    assert _on_the_forms(client, plumber) == (700, False)


def test_an_expense_with_only_a_payee_is_no_vendors(client, plumber, spend):
    spend(2600, vendor_id=None, payee="Somebody Else")
    assert _on_the_forms(client, plumber) == (0, False)
