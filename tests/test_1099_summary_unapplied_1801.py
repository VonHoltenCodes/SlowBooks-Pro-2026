"""The 1099 Summary and the 1099-NEC agree on a payment with an unapplied
part (#1801).

The summary added up what each bill payment was applied to bills; the form
adds up the payments. A $3,000 payment with $1,000 applied to a bill and
$2,000 left as a prepayment showed $1,000 on the summary, under the 2026
threshold, and $3,000 on the form, over it. A 1099 reports what was paid to
the vendor in the year, applied to a bill or not, so the form was right and
the summary now reads the same total."""

import pytest

from tests.test_1099_card_payments_1756 import (  # noqa: F401  (the fixture)
    BANK,
    CARD,
    _on_the_forms,
    plumber,
)


@pytest.fixture
def pay_some(client, seed_accounts, plumber):  # noqa: F811
    """A bill from the plumber, and a payment of `amount` with `applied` of
    it on the bill; the rest is a prepayment."""

    def _pay(amount, applied, bill_total=1000, account=BANK):
        body = {
            "vendor_id": plumber,
            "date": "2026-05-01",
            "amount": amount,
            "pay_from_account_id": seed_accounts[account].id,
            "allocations": [],
        }
        if applied:
            bill = client.post(
                "/api/bills",
                json={
                    "vendor_id": plumber,
                    "bill_number": f"EP-{amount}-{applied}",
                    "date": "2026-05-01",
                    "lines": [
                        {
                            "account_id": seed_accounts["6000"].id,
                            "description": "Repairs",
                            "quantity": 1,
                            "rate": bill_total,
                        }
                    ],
                },
            )
            assert bill.status_code == 201, bill.text
            body["allocations"] = [{"bill_id": bill.json()["id"], "amount": applied}]
        r = client.post("/api/bill-payments", json=body)
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return _pay


def test_a_payment_partly_unapplied_counts_in_full_on_both(
    client, plumber, pay_some  # noqa: F811
):
    pay_some(3000, 1000)
    assert _on_the_forms(client, plumber) == (3000.0, True)


def test_a_payment_wholly_unapplied_counts_on_both(
    client, plumber, pay_some  # noqa: F811
):
    pay_some(3000, 0)
    assert _on_the_forms(client, plumber) == (3000.0, True)


def test_a_payment_applied_in_full_reads_as_before(
    client, plumber, pay_some  # noqa: F811
):
    pay_some(3000, 3000, bill_total=3000)
    assert _on_the_forms(client, plumber) == (3000.0, True)


def test_a_prepayment_from_a_card_is_still_on_neither(
    client, plumber, pay_some  # noqa: F811
):
    # the card processor reports it (#1756), applied to a bill or not
    pay_some(3000, 1000, account=CARD)
    assert _on_the_forms(client, plumber) == (0, False)


def test_a_voided_prepayment_is_not_money_paid(client, plumber, pay_some):  # noqa: F811
    payment = pay_some(3000, 1000)
    r = client.post(f"/api/bill-payments/{payment}/void")
    assert r.status_code == 200, r.text
    assert _on_the_forms(client, plumber) == (0, False)


def test_the_summarys_total_and_count_follow(client, plumber, pay_some):  # noqa: F811
    pay_some(1500, 1000)
    pay_some(900, 0)
    summary = client.get("/api/reports/1099-summary?year=2026").json()
    assert summary["total"] == 2400.0
    assert summary["vendors_above_threshold"] == 1  # $2,000 from 2026
    assert _on_the_forms(client, plumber) == (2400.0, True)
