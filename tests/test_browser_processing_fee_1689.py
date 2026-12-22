"""A processing fee, in playwright's Chromium on the bakery's books (#1689):
a $97 bank line pays a $100 invoice in full with the $3 fee typed beside it,
and Make Deposits takes a fee off the payments ticked.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def test_a_bank_line_less_its_fee_pays_the_invoice_in_full(browser, company, books):
    customer = _ok(company.post("/api/customers", json={"name": "Corner Deli 1689"}))
    invoice = _ok(
        company.post(
            "/api/invoices",
            json={
                "customer_id": customer["id"],
                "date": "2026-09-01",
                "lines": [{"description": "Rolls", "quantity": 1, "rate": 100}],
            },
        )
    )
    _ok(
        company.post(
            f"/api/bank-import/import-csv/{books['bank']}",
            files={
                "file": (
                    "deposit.csv",
                    b'Date,Description,Amount\n09/28/2026,CARD SETTLEMENT 1689,"97.00"\n',
                    "text/csv",
                )
            },
        )
    )
    line = next(
        t
        for t in _ok(
            company.get(f"/api/banking/transactions?bank_account_id={books['bank']}")
        )
        if t["payee"] == "CARD SETTLEMENT 1689"
    )
    page, handled = _open_at(browser, company, f"#/banking/{books['checking']}")
    settle(page, handled)
    try:
        page.click(f"tr[data-review-line='{line['id']}'] button:text-is('Match')")
        # with nothing to match, the panel opens by itself
        page.wait_for_selector("#feed-pay-party")
        page.select_option("#feed-pay-party", str(customer["id"]))
        box = f"#feed-pay-docs input[data-doc='{invoice['id']}']"
        page.wait_for_selector(box)
        assert page.input_value(box) == "97.00"
        page.get_by_label("Processing fee taken out (optional)").fill("3")
        assert page.input_value(box) == "100.00"
        assert "plus the $3.00 fee" in page.inner_text("#feed-pay-sum")
        page.click("#feed-pay-submit")
        page.wait_for_selector(
            "#toast-container .toast:has-text('received and matched')"
        )
        settle(page, handled)
        inv = _ok(company.get(f"/api/invoices/{invoice['id']}"))
        assert float(inv["balance_due"]) == 0.0
        paid = next(
            p
            for p in _ok(company.get(f"/api/payments?customer_id={customer['id']}"))
            if float(p["amount"]) == 100.0
        )
        page.evaluate(f"() => PaymentsPage.view({paid['id']})")
        page.wait_for_selector("#modal-body:has-text('Processing fee:')")
        shown = page.inner_text("#modal-body")
        assert "$3.00 to Merchant Account Fees" in shown
        assert "Received after the fee: $97.00" in shown
    finally:
        page.close()


def test_make_deposits_takes_a_fee_off(browser, company, books):
    customer = _ok(company.post("/api/customers", json={"name": "Lunch Cart 1689"}))
    paid = _ok(
        company.post(
            "/api/payments",
            json={
                "customer_id": customer["id"],
                "date": "2026-09-20",
                "amount": "200.00",
                "method": "Credit Card",
                "allocations": [],
            },
        )
    )
    line = next(
        p["transaction_line_id"]
        for p in _ok(company.get("/api/deposits/pending"))
        if p["payment_id"] == paid["id"]
    )
    page, handled = _open_at(browser, company, "#/deposits")
    settle(page, handled)
    try:
        page.check(f".dep-check[data-lineid='{line}']")
        page.fill("#dep-fee-amount", "200")
        page.click("button:text-is('Make Deposit')")
        # said at the box, and nothing is sent
        page.wait_for_selector("#dep-other .amount-problem")
        assert "nothing would reach the bank" in page.inner_text("#dep-other")
        page.fill("#dep-fee-amount", "6")
        assert "Less fee: $6.00 · Deposit total: $194.00" in page.inner_text(
            "#deposit-total"
        )
        page.click("button:text-is('Make Deposit')")
        page.wait_for_selector("#toast-container .toast:has-text('Deposited $194.00')")
        settle(page, handled)
    finally:
        page.close()
    made = _ok(company.get("/api/deposits?limit=50"))
    assert any(float(d["amount"]) == 194.0 for d in made)
