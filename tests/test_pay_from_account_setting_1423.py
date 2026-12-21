"""Pay Bills' default pay-from account (#1423, #1457).

Paying bills, the person chose the account to pay from every time, and a
run paid from the wrong one had to be voided and entered again. "Default
pay-from account" (default_pay_from_account_id) under Settings → Connections
→ Bill Payments is the account Pay Bills opens on, as the default deposit
account (#734) is for Make Deposits. It is a company setting saved through
PUT /api/settings like the rest: an administrator's to change, in the audit
log, and only an account Pay Bills itself offers (the chart's active bank
and credit card accounts). Enter Expense opens its Paid From on it too, and
a bill payment sent through the API without an account pays from it; with
none, or one made inactive or deleted since, they fall back as before (the
API to Checking) and a payment already saved keeps its own account.
tests/js/pay_from_account_1423.test.cjs draws Pay Bills, Enter Expense and
the Settings picker.
"""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog


def _settings(client):
    r = client.get("/api/settings")
    assert r.status_code == 200, r.text
    return r.json()


def _put(client, **fields):
    return client.put("/api/settings", json=fields)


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
    r = client.post(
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
    assert r.status_code == 201, r.text
    return r.json()


def _balance(client, account_id):
    rows = client.get("/api/accounts?bank=1").json()
    return float(next(a for a in rows if a["id"] == account_id)["balance"])


# --- the setting --------------------------------------------------------------


def test_the_default_pay_from_account_is_blank_until_chosen(client, seed_accounts):
    assert _settings(client)["default_pay_from_account_id"] == ""


def test_a_bank_account_saves_as_the_default_and_blank_clears_it(client, seed_accounts):
    savings = seed_accounts["1010"].id
    r = _put(client, default_pay_from_account_id=str(savings))
    assert r.status_code == 200, r.text
    assert _settings(client)["default_pay_from_account_id"] == str(savings)
    # a number from the API is stored the same way
    r = _put(client, default_pay_from_account_id=savings)
    assert r.status_code == 200, r.text
    assert _settings(client)["default_pay_from_account_id"] == str(savings)
    r = _put(client, default_pay_from_account_id="")
    assert r.status_code == 200, r.text
    assert _settings(client)["default_pay_from_account_id"] == ""


def test_a_credit_card_account_pay_bills_offers_saves_as_the_default(
    client, seed_accounts
):
    card = seed_accounts["2100"]
    assert card.bank_kind == "credit_card"
    r = _put(client, default_pay_from_account_id=str(card.id))
    assert r.status_code == 200, r.text
    assert _settings(client)["default_pay_from_account_id"] == str(card.id)


@pytest.mark.parametrize("number", ["1200", "1100", "2000", "4000", "6000"])
def test_an_account_pay_bills_does_not_offer_is_refused(client, seed_accounts, number):
    acct = seed_accounts[number]
    r = _put(client, default_pay_from_account_id=str(acct.id))
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        f"Default pay-from account must be a bank or credit card account; "
        f"{acct.name} is not one. Nothing was saved."
    )
    assert _settings(client)["default_pay_from_account_id"] == ""


@pytest.mark.parametrize("bad", ["99999", "abc", "1.5"])
def test_an_id_not_in_the_chart_is_refused(client, seed_accounts, bad):
    r = _put(client, default_pay_from_account_id=bad)
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        f"Default pay-from account: no account {bad} in the chart. Nothing was saved."
    )
    assert _settings(client)["default_pay_from_account_id"] == ""


def test_an_inactive_account_is_refused(client, seed_accounts, db_session):
    savings = seed_accounts["1010"]
    savings.is_active = False
    db_session.commit()
    r = _put(client, default_pay_from_account_id=str(savings.id))
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        "Default pay-from account: Savings is inactive. Nothing was saved."
    )


def test_a_refused_default_saves_nothing_else(client, seed_accounts):
    before = _settings(client)["invoice_notes"]
    r = _put(
        client,
        invoice_notes="Changed",
        default_pay_from_account_id=str(seed_accounts["1200"].id),
    )
    assert r.status_code == 422, r.text
    assert _settings(client)["invoice_notes"] == before


def test_the_two_defaults_are_separate(client, seed_accounts):
    checking = seed_accounts["1000"].id
    card = seed_accounts["2100"].id
    r = _put(
        client,
        default_deposit_account_id=str(checking),
        default_pay_from_account_id=str(card),
    )
    assert r.status_code == 200, r.text
    s = _settings(client)
    assert s["default_deposit_account_id"] == str(checking)
    assert s["default_pay_from_account_id"] == str(card)
    # a credit card is never a deposit destination, whatever Pay Bills uses
    r = _put(client, default_deposit_account_id=str(card))
    assert r.status_code == 422, r.text


def test_the_change_is_in_the_audit_log(client, seed_accounts, db_session):
    db_session.query(AuditLog).filter(AuditLog.table_name == "settings").delete()
    db_session.commit()
    savings = seed_accounts["1010"].id
    assert _put(client, default_pay_from_account_id=str(savings)).status_code == 200
    rows = db_session.query(AuditLog).filter(AuditLog.table_name == "settings").all()
    saved = [
        r.new_values
        for r in rows
        if r.new_values and r.new_values.get("key") == "default_pay_from_account_id"
    ]
    assert saved and saved[-1].get("value") == str(savings)


def _bearer(client, label, role):
    r = client.post("/api/tokens", json={"label": label, "role": role})
    assert r.status_code == 201, r.text
    other = TestClient(app)
    other.headers["Authorization"] = "Bearer " + r.json()["token"]
    return other


def test_only_an_administrator_changes_it(client, seed_accounts):
    savings = {"default_pay_from_account_id": str(seed_accounts["1010"].id)}
    keeper = _bearer(client, "keeper-bot", "bookkeeper")
    reader = _bearer(client, "read-bot", "readonly")
    assert keeper.put("/api/settings", json=savings).status_code == 403
    assert reader.put("/api/settings", json=savings).status_code == 403
    assert _settings(client)["default_pay_from_account_id"] == ""
    # signed in, with no API token, is an administrator (#434)
    assert client.put("/api/settings", json=savings).status_code == 200


# --- where the money comes from ---------------------------------------------


def test_with_no_setting_a_payment_without_an_account_pays_from_checking(
    client, seed_accounts, vendor
):
    checking = seed_accounts["1000"].id
    bill = _bill(client, seed_accounts, vendor, "HS-1")
    before = _balance(client, checking)
    paid = _pay(client, vendor, bill)
    assert paid["pay_from_account_id"] is None
    assert _balance(client, checking) == pytest.approx(before - 100.0)


def test_a_payment_sent_to_the_api_without_an_account_pays_from_the_default(
    client, seed_accounts, vendor
):
    checking = seed_accounts["1000"].id
    savings = seed_accounts["1010"].id
    assert _put(client, default_pay_from_account_id=str(savings)).status_code == 200
    bill = _bill(client, seed_accounts, vendor, "HS-2")
    before_checking = _balance(client, checking)
    before_savings = _balance(client, savings)
    paid = _pay(client, vendor, bill)
    assert paid["pay_from_account_id"] == savings
    assert _balance(client, checking) == pytest.approx(before_checking)
    assert _balance(client, savings) == pytest.approx(before_savings - 100.0)


def test_a_default_made_inactive_since_falls_back_to_checking_for_the_api(
    client, seed_accounts, vendor, db_session
):
    checking = seed_accounts["1000"].id
    savings = seed_accounts["1010"]
    assert _put(client, default_pay_from_account_id=str(savings.id)).status_code == 200
    savings.is_active = False
    db_session.commit()
    bill = _bill(client, seed_accounts, vendor, "HS-2B")
    before_checking = _balance(client, checking)
    paid = _pay(client, vendor, bill)
    assert paid["pay_from_account_id"] is None
    assert _balance(client, checking) == pytest.approx(before_checking - 100.0)


def test_a_payment_naming_an_account_pays_from_that_one(client, seed_accounts, vendor):
    checking = seed_accounts["1000"].id
    savings = seed_accounts["1010"].id
    assert _put(client, default_pay_from_account_id=str(savings)).status_code == 200
    bill = _bill(client, seed_accounts, vendor, "HS-4")
    before_savings = _balance(client, savings)
    paid = _pay(client, vendor, bill, pay_from_account_id=checking)
    assert paid["pay_from_account_id"] == checking
    assert _balance(client, savings) == pytest.approx(before_savings)


def test_a_payment_that_used_the_default_keeps_it_when_the_default_changes(
    client, seed_accounts, vendor
):
    checking = seed_accounts["1000"].id
    savings = seed_accounts["1010"].id
    assert _put(client, default_pay_from_account_id=str(savings)).status_code == 200
    bill = _bill(client, seed_accounts, vendor, "HS-2C")
    paid = _pay(client, vendor, bill)
    assert _put(client, default_pay_from_account_id=str(checking)).status_code == 200
    after = client.get(f"/api/bill-payments/{paid['id']}").json()
    assert after["pay_from_account_id"] == savings


def test_a_saved_payment_keeps_its_account_when_the_default_changes(
    client, seed_accounts, vendor
):
    checking = seed_accounts["1000"].id
    savings = seed_accounts["1010"].id
    bill = _bill(client, seed_accounts, vendor, "HS-3")
    paid = _pay(client, vendor, bill, pay_from_account_id=checking)
    assert _put(client, default_pay_from_account_id=str(savings)).status_code == 200
    after = client.get(f"/api/bill-payments/{paid['id']}").json()
    assert after["pay_from_account_id"] == checking


def test_a_default_made_inactive_since_leaves_the_other_settings_saveable(
    client, seed_accounts, db_session
):
    # the stored value is not re-checked when another setting is saved
    # without it; the Settings page names it (unavailable) until changed
    savings = seed_accounts["1010"]
    assert _put(client, default_pay_from_account_id=str(savings.id)).status_code == 200
    savings.is_active = False
    db_session.commit()
    r = _put(client, invoice_notes="Thank you")
    assert r.status_code == 200, r.text
    assert _settings(client)["default_pay_from_account_id"] == str(savings.id)


# --- #1449: a default made inactive since does not refuse the page --------


def test_an_unchanged_default_made_inactive_since_is_left_as_it_was(
    client, seed_accounts, db_session
):
    # the Settings page sends every field back, the "(unavailable)" default
    # with them: the other settings save, the default stays as it was (not
    # dropped, not saved again) and the answer says it needs a new choice
    savings = seed_accounts["1010"]
    assert _put(client, default_pay_from_account_id=str(savings.id)).status_code == 200
    savings.is_active = False
    db_session.query(AuditLog).filter(AuditLog.table_name == "settings").delete()
    db_session.commit()
    r = _put(
        client,
        invoice_notes="Thank you",
        default_pay_from_account_id=str(savings.id),
    )
    assert r.status_code == 200, r.text
    assert r.json()["account_notes"] == [
        "Default pay-from account: Savings is inactive, so it was left as it "
        "was. Choose another account, or None."
    ]
    s = _settings(client)
    assert s["invoice_notes"] == "Thank you"
    assert s["default_pay_from_account_id"] == str(savings.id)
    rows = db_session.query(AuditLog).filter(AuditLog.table_name == "settings").all()
    assert not [
        row
        for row in rows
        if row.new_values and row.new_values.get("key") == "default_pay_from_account_id"
    ]


def test_a_new_choice_replaces_a_default_made_inactive_since(
    client, seed_accounts, db_session
):
    savings = seed_accounts["1010"]
    assert _put(client, default_pay_from_account_id=str(savings.id)).status_code == 200
    savings.is_active = False
    db_session.commit()
    checking = seed_accounts["1000"].id
    r = _put(client, default_pay_from_account_id=str(checking))
    assert r.status_code == 200, r.text
    assert "account_notes" not in r.json()
    assert _settings(client)["default_pay_from_account_id"] == str(checking)
    r = _put(client, default_pay_from_account_id="")
    assert r.status_code == 200, r.text
    assert _settings(client)["default_pay_from_account_id"] == ""


def test_an_inactive_account_newly_chosen_is_still_refused(
    client, seed_accounts, db_session
):
    # another default is saved; choosing the inactive one is a new choice
    checking = seed_accounts["1000"].id
    assert _put(client, default_pay_from_account_id=str(checking)).status_code == 200
    savings = seed_accounts["1010"]
    savings.is_active = False
    db_session.commit()
    r = _put(
        client,
        invoice_notes="Changed",
        default_pay_from_account_id=str(savings.id),
    )
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == (
        "Default pay-from account: Savings is inactive. Nothing was saved."
    )
    s = _settings(client)
    assert s["default_pay_from_account_id"] == str(checking)
    assert s["invoice_notes"] != "Changed"


# --- the assistant's Enter Expense suggestion follows it too ----------------


class _ChartClient:
    def __init__(self, settings, accounts):
        self.settings = settings
        self.accounts = accounts

    def get(self, path):
        if path == "/api/accounts":
            return self.accounts
        if path == "/api/settings":
            return self.settings
        raise AssertionError(path)


def test_the_assistant_suggests_the_default_pay_from_account_for_an_expense():
    from app.switchboard.tools import default_paid_from

    accounts = [
        {
            "id": 1,
            "account_number": "1000",
            "name": "Checking",
            "bank_kind": "bank",
            "is_active": True,
        },
        {
            "id": 2,
            "account_number": "1010",
            "name": "Savings",
            "bank_kind": "bank",
            "is_active": True,
        },
    ]
    client = _ChartClient(
        {"default_pay_from_account_id": "2", "default_deposit_account_id": "1"},
        accounts,
    )
    assert default_paid_from(client)["id"] == 2
    # an inactive or gone default pay-from falls back to the default deposit
    accounts[1]["is_active"] = False
    assert default_paid_from(client)["id"] == 1


def test_the_ai_assistants_note_says_the_default_was_used():
    """The AI assistant's answer to a bill payment says where the money came
    from (#1457): the default pay-from account when none was named."""
    from app.switchboard.tools import money_went

    class Chart:
        def get(self, path):
            assert path == "/api/accounts"
            return [
                {"id": 1, "name": "Checking", "account_number": "1000"},
                {"id": 2, "name": "Savings", "account_number": "1010"},
            ]

    route = "/api/bill-payments"
    used = money_went(Chart(), route, {"id": 9, "pay_from_account_id": 2}, {})
    assert used["money_to"] == {"account_id": 2, "account": used["money_to"]["account"]}
    assert "default pay-from account" in used["money_note"]
    assert "Savings" in used["money_note"]
    named = money_went(
        Chart(), route, {"id": 9, "pay_from_account_id": 2}, {"pay_from_account_id": 2}
    )
    assert named["money_note"].startswith("The payment was paid from")
    none = money_went(Chart(), route, {"id": 9, "pay_from_account_id": None}, {})
    assert "Checking" in none["money_note"]
    assert "default pay-from" not in none["money_note"]
