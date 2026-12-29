"""A bill payment that names no account is never paid from an inactive
Checking (#1906).

A bill payment sent through the API without pay_from_account_id pays from
the company's default pay-from account (#1457), and with none, or one made
inactive since, from Checking (1000). The fallback found Checking by its
number and did not look at whether it was active, so a company that had
made Checking inactive still had the payment posted to it. Now that
payment is refused with a sentence that says what to send or where to
choose the default, and nothing is saved. With Checking active the
fallback is what it was. A credit card charge that names no card is
refused the same way when Credit Card (2100) is inactive.
"""

import pytest

from app.models.bills import BillPayment
from app.models.transactions import Transaction

SETTING_PLACE = "Settings → Connections → Bill Payments → Default pay-from account"


@pytest.fixture
def vendor(client, seed_accounts):
    r = client.post("/api/vendors", json={"name": "Harbor Supply"})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _bill(client, seed_accounts, vendor_id, number, amount="100.00"):
    r = client.post(
        "/api/bills",
        json={
            "vendor_id": vendor_id,
            "bill_number": number,
            "date": "2026-12-01",
            "lines": [
                {
                    "description": "Supplies",
                    "amount": amount,
                    "account_id": seed_accounts["6000"].id,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _pay(client, vendor_id, bill, **extra):
    amount = float(bill["total"])
    return client.post(
        "/api/bill-payments",
        json={
            "vendor_id": vendor_id,
            "date": "2026-12-05",
            "amount": amount,
            "method": "ach",
            "allocations": [{"bill_id": bill["id"], "amount": amount}],
            **extra,
        },
    )


def _balance(client, account_id):
    rows = client.get("/api/accounts").json()
    return float(next(a for a in rows if a["id"] == account_id)["balance"])


def _deactivate(db_session, account):
    account.is_active = False
    db_session.commit()


def _nothing_saved(client, db_session, bill, journals_before):
    db_session.expire_all()
    assert db_session.query(BillPayment).count() == 0
    assert db_session.query(Transaction).count() == journals_before
    again = client.get(f"/api/bills/{bill['id']}").json()
    assert float(again["balance_due"]) == pytest.approx(float(bill["total"]))


# --- refused -------------------------------------------------------------------


def test_no_account_no_default_and_inactive_checking_is_refused(
    client, seed_accounts, vendor, db_session
):
    checking = seed_accounts["1000"]
    bill = _bill(client, seed_accounts, vendor, "HS-1")
    journals = db_session.query(Transaction).count()
    _deactivate(db_session, checking)
    before = _balance(client, checking.id)

    r = _pay(client, vendor, bill)

    assert r.status_code == 400, r.text
    detail = r.json()["detail"]
    assert detail == (
        "No pay-from account was named, the company has no active default "
        "pay-from account, and 1000 Checking is inactive. Send "
        "pay_from_account_id with an active bank or credit card account, or "
        f"choose one under {SETTING_PLACE}. Nothing was saved."
    )
    _nothing_saved(client, db_session, bill, journals)
    assert _balance(client, checking.id) == pytest.approx(before)


def test_an_inactive_default_and_inactive_checking_is_refused(
    client, seed_accounts, vendor, db_session
):
    checking, savings = seed_accounts["1000"], seed_accounts["1010"]
    r = client.put(
        "/api/settings", json={"default_pay_from_account_id": str(savings.id)}
    )
    assert r.status_code == 200, r.text
    bill = _bill(client, seed_accounts, vendor, "HS-2")
    journals = db_session.query(Transaction).count()
    _deactivate(db_session, savings)
    _deactivate(db_session, checking)

    r = _pay(client, vendor, bill)

    assert r.status_code == 400, r.text
    assert "1000 Checking is inactive" in r.json()["detail"]
    assert SETTING_PLACE in r.json()["detail"]
    _nothing_saved(client, db_session, bill, journals)
    for acct in (checking, savings):
        assert _balance(client, acct.id) == pytest.approx(0.0)


def test_the_refused_payment_can_be_sent_again_with_an_account(
    client, seed_accounts, vendor, db_session
):
    """The refusal leaves nothing behind that stops the corrected payment."""
    savings = seed_accounts["1010"]
    bill = _bill(client, seed_accounts, vendor, "HS-3")
    _deactivate(db_session, seed_accounts["1000"])
    assert _pay(client, vendor, bill).status_code == 400

    r = _pay(client, vendor, bill, pay_from_account_id=savings.id)

    assert r.status_code == 201, r.text
    assert r.json()["pay_from_account_id"] == savings.id
    assert _balance(client, savings.id) == pytest.approx(-100.0)


# --- still paid ----------------------------------------------------------------


def test_an_active_default_pays_though_checking_is_inactive(
    client, seed_accounts, vendor, db_session
):
    checking, savings = seed_accounts["1000"], seed_accounts["1010"]
    r = client.put(
        "/api/settings", json={"default_pay_from_account_id": str(savings.id)}
    )
    assert r.status_code == 200, r.text
    _deactivate(db_session, checking)
    bill = _bill(client, seed_accounts, vendor, "HS-4")

    r = _pay(client, vendor, bill)

    assert r.status_code == 201, r.text
    assert r.json()["pay_from_account_id"] == savings.id
    assert _balance(client, savings.id) == pytest.approx(-100.0)
    assert _balance(client, checking.id) == pytest.approx(0.0)


def test_no_default_and_an_active_checking_pays_from_checking(
    client, seed_accounts, vendor
):
    checking = seed_accounts["1000"].id
    bill = _bill(client, seed_accounts, vendor, "HS-5")

    r = _pay(client, vendor, bill)

    assert r.status_code == 201, r.text
    assert r.json()["pay_from_account_id"] is None
    assert _balance(client, checking) == pytest.approx(-100.0)


def test_an_inactive_default_and_an_active_checking_pays_from_checking(
    client, seed_accounts, vendor, db_session
):
    checking, savings = seed_accounts["1000"], seed_accounts["1010"]
    r = client.put(
        "/api/settings", json={"default_pay_from_account_id": str(savings.id)}
    )
    assert r.status_code == 200, r.text
    _deactivate(db_session, savings)
    bill = _bill(client, seed_accounts, vendor, "HS-6")

    r = _pay(client, vendor, bill)

    assert r.status_code == 201, r.text
    assert r.json()["pay_from_account_id"] is None
    assert _balance(client, checking.id) == pytest.approx(-100.0)
    assert _balance(client, savings.id) == pytest.approx(0.0)


def test_a_chart_without_checking_is_the_409_it_was(
    client, seed_accounts, vendor, db_session
):
    bill = _bill(client, seed_accounts, vendor, "HS-7")
    db_session.delete(seed_accounts["1000"])
    db_session.commit()

    r = _pay(client, vendor, bill)

    assert r.status_code == 409, r.text
    assert "1000 Checking" in r.json()["detail"]
    assert db_session.query(BillPayment).count() == 0


# --- a card charge that names no card ---------------------------------------------


def _charge(client, seed_accounts, **extra):
    return client.post(
        "/api/cc-charges",
        json={
            "date": "2026-12-05",
            "payee": "Harbor Supply",
            "account_id": seed_accounts["6000"].id,
            "amount": 40.0,
            **extra,
        },
    )


def test_a_charge_naming_no_card_is_refused_when_credit_card_is_inactive(
    client, seed_accounts, db_session
):
    card = seed_accounts["2100"]
    _deactivate(db_session, card)
    journals = db_session.query(Transaction).count()

    r = _charge(client, seed_accounts)

    assert r.status_code == 400, r.text
    assert r.json()["detail"] == (
        "No card account was named, and 2100 Credit Card is inactive. Send "
        "card_account_id with an active credit card account, or make that "
        "account active again in the Chart of Accounts. Nothing was saved."
    )
    db_session.expire_all()
    assert db_session.query(Transaction).count() == journals
    assert _balance(client, card.id) == pytest.approx(0.0)


def test_a_charge_naming_no_card_goes_on_an_active_credit_card(client, seed_accounts):
    r = _charge(client, seed_accounts)

    assert r.status_code == 201, r.text
    assert _balance(client, seed_accounts["2100"].id) == pytest.approx(40.0)
