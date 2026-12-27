"""A bill paid from a credit card is not on the vendor's 1099 (#1756): the
card processor reports it on a 1099-K. A register entry on a card was left
out already (#590), and a bill payment was never checked for the account it
was paid from. The account decides, not the Method."""

import pytest

from app.services.form_1099 import compute_1099_data

BANK, SAVINGS, CARD = "1000", "1010", "2100"


@pytest.fixture
def plumber(client, seed_accounts):
    assert seed_accounts[CARD].bank_kind == "credit_card"
    r = client.post(
        "/api/vendors",
        json={
            "name": "Example Plumber",
            "is_1099_vendor": True,
            "vendor_1099_type": "NEC",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture
def pay(client, seed_accounts, plumber):
    """Enter a bill from the plumber and pay it in full."""

    def _pay(amount, account=None, method=None):
        bill = client.post(
            "/api/bills",
            json={
                "vendor_id": plumber,
                "bill_number": f"EP-{amount}",
                "date": "2026-05-01",
                "lines": [
                    {
                        "account_id": seed_accounts["6000"].id,
                        "description": "Repairs",
                        "quantity": 1,
                        "rate": amount,
                    }
                ],
            },
        )
        assert bill.status_code == 201, bill.text
        body = {
            "vendor_id": plumber,
            "date": "2026-05-01",
            "amount": amount,
            "allocations": [{"bill_id": bill.json()["id"], "amount": amount}],
        }
        if account:
            body["pay_from_account_id"] = seed_accounts[account].id
        if method:
            body["method"] = method
        r = client.post("/api/bill-payments", json=body)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return _pay


def _on_the_forms(client, vendor_id):
    """What the 1099 Summary shows, checked against the 1099-NEC and 1096."""
    summary = client.get("/api/reports/1099-summary?year=2026").json()
    [row] = [i for i in summary["items"] if i["vendor_id"] == vendor_id]
    forms = client.get("/api/tax-forms/1099?year=2026").json()
    nec = next((v for v in forms["vendors"] if v["vendor_id"] == vendor_id), None)
    assert (nec["total_paid"] if nec else 0) == row["total_paid"]
    assert bool(nec and nec["reportable"]) == row["above_threshold"]
    assert forms["transmittal"]["form_count"] == int(row["above_threshold"])
    return row["total_paid"], row["above_threshold"]


def test_a_bill_paid_from_a_card_is_on_no_1099(client, plumber, pay):
    pay(3000, CARD, "credit_card")
    assert _on_the_forms(client, plumber) == (0, False)
    # no form to file: off the list, and counted with the unpaid (#813)
    forms = client.get("/api/tax-forms/1099?year=2026").json()
    assert forms["vendors"] == [] and forms["unpaid"] == 1
    assert forms["transmittal"]["total_amount"] == 0


def test_only_what_the_bank_paid_counts_toward_the_threshold(client, plumber, pay):
    pay(1900, BANK)
    pay(3000, CARD)
    assert _on_the_forms(client, plumber) == (1900, False)
    pay(150, SAVINGS)
    assert _on_the_forms(client, plumber) == (2050, True)


@pytest.mark.parametrize(
    "account, method, counted",
    [
        (BANK, "credit_card", 2500),
        (None, "credit_card", 2500),  # Pay From left blank: Checking
        (None, None, 2500),
        (CARD, "check", 0),
    ],
)
def test_the_account_decides_not_the_method(
    client, plumber, pay, account, method, counted
):
    pay(2500, account, method)
    assert _on_the_forms(client, plumber)[0] == counted


def test_a_voided_card_payment_changes_nothing(client, plumber, pay):
    pay(2100, BANK)
    card = pay(500, CARD)
    r = client.post(f"/api/bill-payments/{card}/void")
    assert r.status_code == 200, r.text
    assert _on_the_forms(client, plumber) == (2100, True)


def test_the_payment_history_still_lists_and_counts_it(
    client, db_session, plumber, pay
):
    pay(1000, BANK)
    pay(3000, CARD)
    h = client.get(
        f"/api/vendors/{plumber}/payment-history",
        params={"start_date": "2026-01-01", "end_date": "2026-12-31"},
    ).json()
    assert sorted(r["amount"] for r in h["rows"]) == ["1000.00", "3000.00"]
    assert h["totals"]["bill_payment"] == "4000.00" and h["total"] == "4000.00"
    [nec] = compute_1099_data(db_session, 2026)
    assert nec["total_paid"] == 1000


def test_the_1099_pdf_leaves_it_out(client, plumber, pay, monkeypatch):
    from app.services import form_1099

    monkeypatch.setattr(form_1099, "render_pdf", lambda html, **kw: html.encode())
    pay(2222, BANK)
    pay(3000, CARD)
    text = client.get(f"/api/tax-forms/1099/{plumber}/pdf?year=2026").text
    assert "2,222.00" in text and "5,222.00" not in text
