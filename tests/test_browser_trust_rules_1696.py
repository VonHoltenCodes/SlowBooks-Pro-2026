"""A state's trust account rule (#1696) in playwright's Chromium, as an
administrator uses it: the state is chosen, the page lists what is still to
do, a cash receipt is taken and its deposit entered, a dispute is marked and
Pay Out warns without refusing, the account's bank and the brokerage's own
funds are entered, a statement's dates are saved, and each record opens. The
pages' logic is tests/js/trust_rules_1696.test.cjs. Every name and figure is
made up. Skipped where playwright or its Chromium is not installed."""

import random
from datetime import date

import pytest

pytest.importorskip("playwright.sync_api")

from app.services import trust_rules  # noqa: E402
from app.services.trust_rules.base import Context  # noqa: E402
from tests.test_brokerage_1696 import _agent, _deal, _ok, _plan  # noqa: E402
from tests.test_brokerage_trust_1696 import _trust  # noqa: E402
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
)

RECORDS = {
    "journal": "Escrow Journal",
    "ledgers": "Escrow Ledgers",
    "reconciliation": "Monthly Reconciliation Statement",
    "log": "Master Escrow Account Log",
}


def test_an_illinois_brokerage_keeps_its_escrow_records(
    browser, client, seed_accounts, monkeypatch
):
    was = trust_rules.context
    monkeypatch.setattr(
        trust_rules, "context", lambda db: Context(date(2026, 6, 15), was(db).days)
    )
    company = {"company_type": "real_estate", "feature_brokerage": "true"}
    _ok(client.put("/api/settings", json={**company, "company_state": "OH"}))
    _trust(client)
    deal = _deal(
        client, [_agent(client, plan=_plan(client))], contract_date="2026-05-01"
    )
    page, _handled = _open_at(browser, client, "#/brokerage/trust")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())

    def fill(form, **fields):
        form.wait_for()
        for name, value in fields.items():
            box = form.locator(f"[name={name}]")
            if box.evaluate("el => el.tagName") == "SELECT":
                box.select_option(label=value)
            else:
                box.fill(value)
        form.locator("[type=submit]").click()
        form.wait_for(state="hidden")

    def press(name):
        page.get_by_role("button", name=name, exact=True).click()

    try:
        page.wait_for_selector("text=Ohio's trust account due dates")
        assert (
            "Illinois, 68" not in page.locator("main, #page-content").first.inner_text()
        )
        page.locator("#brk-rule-state").select_option(label="Illinois")
        page.wait_for_selector("text=as amended effective July 7, 2025")

        page.evaluate(f"location.hash = '#/brokerage/deals/{deal}'")
        page.wait_for_selector("text=Held by you, in trust: $0.00")
        press("Receive Money")
        fill(
            page.locator("#brokerage-trust-form"),
            party="Blair Buyer",
            date="2026-05-01",
            amount="5000",
            paid_by="Cash",
        )
        late = "text=Depositing the $5,000.00 received from Blair Buyer"
        page.wait_for_selector(late)
        page.wait_for_selector("text=Give the payer a receipt")
        page.get_by_role("button", name="Deposit details: Received").click()
        fill(
            page.locator("#brokerage-receipt-form"),
            deposited_date="2026-05-04",
            receipt_given_date="2026-05-01",
        )
        page.wait_for_selector(late, state="detached")
        press("Escrow Record")
        fill(
            page.locator("#brokerage-escrow-form"),
            seller_names="Sam Seller",
            buyer_names="Blair Buyer",
            disputed_date="2026-06-01",
        )
        page.wait_for_selector("text=Hold the $5,000.00")
        press("Pay Out")
        form = page.locator("#brokerage-trust-form")
        form.locator("[role=note]:has-text('This money is in dispute')").wait_for()
        fill(form, party="Blair Buyer", date="2026-06-02", amount="1000")
        page.wait_for_selector("text=Held by you, in trust: $4,000.00")
        page.wait_for_selector("text=while the money was in dispute")

        page.evaluate("location.hash = '#/brokerage/trust'")
        page.wait_for_selector("table[aria-label='Still to do']")
        page.locator("#brokerage-trust-list-view a:has-text('Trust')").first.click()
        page.wait_for_selector("text=The Brokerage's Own Funds: $0.00")
        press("Edit")
        number = "".join(random.choices("123456789", k=9))
        fill(
            page.locator("#brokerage-trust-details"),
            bank_name="Test Bank",
            bank_address="5 Test Plaza",
            account_number=number,
            own_minimum="100",
            own_minimum_proof="Fee schedule",
        )
        page.wait_for_selector(f"text=ends in {number[-4:]}")
        assert number not in page.content()
        press("Put Money In")
        fill(
            page.locator("#brokerage-own-form"),
            date="2026-05-05",
            amount="150",
            other_account_id="Checking",
        )
        page.wait_for_selector("text=$50.00 more than the $100.00")
        page.get_by_role("button", name="Enter dates for May 2026").click()
        fill(
            page.locator("#brokerage-statement-form"),
            received_date="2026-06-03",
            reconciled_date="2026-06-10",
        )
        page.wait_for_selector("table[aria-label='Monthly statements'] :text('2031')")

        for record, title in RECORDS.items():
            view = f"#/reports/brokerage-state-record?record={record}"
            page.evaluate(f"location.hash = '{view}&as_of=2026-06-15'")
            page.wait_for_selector(f"#report-content :text('{title}')")
            page.wait_for_selector("#report-content table")
            page.evaluate("closeModal()")
        # at a width of 800 the page itself does not scroll sideways
        page.set_viewport_size({"width": 800, "height": 600})
        page.evaluate("location.hash = '#/brokerage/trust'")
        page.wait_for_selector("text=What to keep yourself")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        assert not errors, errors
    finally:
        page.close()
