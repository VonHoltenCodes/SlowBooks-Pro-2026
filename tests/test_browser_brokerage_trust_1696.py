"""Earnest money and the Brokerage reports (#1696) in playwright's Chromium,
as an administrator uses them: a bank account is marked as a trust account,
money is received on a deal, part of it paid out and the payment voided, a
payment past the ledger is refused, the deal closes with its commission from
trust and the commission is moved, someone else's holding is recorded, and
every report opens from the Report Center. The pages' logic is
tests/js/brokerage_trust_1696.test.cjs. Every name and figure is made up.
Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_brokerage_1696 import API, _agent, _deal, _ok, _plan  # noqa: E402
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
)

REPORTS = {
    "brokerage-agents": "Agent Production",
    "brokerage-pending": "Pending Closings",
    "brokerage-sources": "Commission by Lead Source or Office",
    "brokerage-agent-statement": "Agent Statement",
    "brokerage-earnest-money": "Earnest Money by Holder",
    "brokerage-trust-balances": "Trust Balances by Deal",
    "brokerage-trust-ledger": "Trust Ledger",
    "brokerage-trust-reconciliation": "Three-Way Reconciliation",
}


# OK on the app's own question (askConfirm): never the browser's dialog
OK = "[role='alertdialog'] button:text-is('OK')"


def test_earnest_money_from_receipt_to_commission(browser, client, seed_accounts):
    _ok(
        client.put(
            "/api/settings",
            json={"company_type": "real_estate", "feature_brokerage": "true"},
        )
    )
    bank = {"name": "Trust Checking", "account_type": "asset", "bank_kind": "bank"}
    _ok(client.post("/api/accounts", json=bank))
    deal = _deal(
        client,
        [_agent(client, plan=_plan(client))],
        closing_company="Test Title Co",
        commission_from_trust=5000,
    )
    page, _handled = _open_at(browser, client, "#/brokerage/trust")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    form = page.locator("#brokerage-trust-form")

    def enter(button, amount, on, **fields):
        page.get_by_role("button", name=button, exact=True).click()
        form.wait_for()
        for name, value in fields.items():
            box = form.locator(f"[name={name}]")
            if box.evaluate("el => el.tagName") == "SELECT":
                box.select_option(label=value)
            else:
                box.fill(value)
        form.locator("[name=date]").fill(on)
        form.locator("[name=amount]").fill(amount)
        form.locator("[type=submit]").click()

    try:
        page.wait_for_selector("text=No trust accounts")
        page.locator("#brk-mark-account").select_option(label="Trust Checking")
        page.get_by_role("button", name="Mark Account").click()
        page.wait_for_selector("#brokerage-trust-list-view tr:has-text('Trust')")

        page.evaluate(f"location.hash = '#/brokerage/deals/{deal}'")
        page.wait_for_selector("text=Held by you, in trust: $0.00")
        enter("Receive Money", "9000", "2026-05-01", party="Blair Buyer")
        page.wait_for_selector("text=Held by you, in trust: $9,000.00")
        # paid back, then found to be a mistake
        enter(
            "Pay Out", "1000", "2026-05-05", kind="Back to the buyer", party="B Buyer"
        )
        page.wait_for_selector("text=Held by you, in trust: $8,000.00")
        page.get_by_role("button", name="Void: Returned to the buyer").click()
        # the app's own question, over the page
        page.locator(OK).click()
        page.wait_for_selector("text=Held by you, in trust: $9,000.00")
        assert page.locator("tr.row--dim .badge-void").count() == 1
        # more than the deal has: said, and nothing posted
        enter("Pay Out", "9000.01", "2026-05-06")
        page.wait_for_selector("text=This deal has $9,000.00 in Trust Checking")
        form.get_by_role("button", name="Cancel").click()

        page.get_by_role("button", name="Add Holder").click()
        held = page.locator("#brokerage-held-form")
        assert held.locator("[name=holder_name]").input_value() == "Test Title Co"
        held.locator("[name=amount]").fill("2500")
        held.locator("[name=delivered_date]").fill("2026-05-02")
        held.locator("[type=submit]").click()
        page.wait_for_selector("text=still held")

        _ok(client.post(f"{API}/deals/{deal}/close", json={"date": "2026-06-15"}))
        page.evaluate("location.hash = '#/brokerage/trust'")
        page.wait_for_selector("#brokerage-trust-list-view")
        page.evaluate(f"location.hash = '#/brokerage/deals/{deal}'")
        page.wait_for_selector("text=$5,000.00 of your commission on this deal")
        enter("Move Commission", "5000", "2026-06-16", to_account_id="Checking")
        page.wait_for_selector("text=$4,000.00 is still held in trust for this deal")

        for view, title in REPORTS.items():
            page.evaluate(f"location.hash = '#/reports/{view}'")
            page.wait_for_selector(f"#modal-title:has-text('{title}')")
            page.wait_for_selector("#report-content table")
            assert "Loading" not in page.locator("#report-content").inner_text()
            page.evaluate("closeModal()")
        page.evaluate("location.hash = '#/reports/brokerage-trust-ledger'")
        page.wait_for_selector("#report-content table")
        said = page.locator("#report-content").inner_text()
        assert "Commission to the brokerage" in said and "$4,000.00" in said
        # at a width of 800 the page itself does not scroll sideways
        page.evaluate("closeModal()")
        page.set_viewport_size({"width": 800, "height": 600})
        page.evaluate(f"location.hash = '#/brokerage/deals/{deal}'")
        page.wait_for_selector("text=Held by you, in trust: $4,000.00")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        assert not errors, errors
    finally:
        page.close()
