"""Brokerage (#1696) in playwright's Chromium, as an administrator uses it:
the company becomes a real estate company and turns Brokerage on, a plan, an
agent, a charge and a deal are entered, and the deal is closed from its
statement and reopened. The pages' logic is tests/js/brokerage_1696.test.cjs;
the API is tests/test_brokerage_1696.py. Every name and figure is made up.
Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_brokerage_1696 import API, _agent, _customer, _ok  # noqa: E402
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
)

LINKS = "#sidebar a[data-page^='brokerage-']"


# OK on the app's own question (askConfirm): never the browser's dialog
OK = "[role='alertdialog'] button:text-is('OK')"


def test_another_company_sees_none_of_it(browser, client, seed_accounts):
    page, _handled = _open_at(browser, client, "#/brokerage/deals")
    try:
        page.wait_for_selector("text=Deals is for real estate companies")
        assert page.locator(LINKS).count() == 4
        assert not any(a.is_visible() for a in page.locator(LINKS).all())
        assert not page.locator(
            "#sidebar .nav-section", has_text="Brokerage"
        ).count() or (
            not page.locator("#sidebar .nav-section", has_text="Brokerage").is_visible()
        )
        page.evaluate("location.hash = '#/settings'")
        page.wait_for_selector("#feature-budgets", state="attached")
        assert page.locator("#feature-brokerage").count() == 0
    finally:
        page.close()


def test_a_real_estate_company_turns_it_on(browser, client, seed_accounts):
    _ok(client.put("/api/settings", json={"company_type": "real_estate"}))
    page, _handled = _open_at(browser, client, "#/brokerage/deals")
    try:
        page.wait_for_selector("text=Deals is turned off for this company")
        page.evaluate("location.hash = '#/settings'")
        page.wait_for_selector("#feature-brokerage", state="attached")
        assert not page.locator("#feature-brokerage").is_checked()
        assert page.locator("#company-type").input_value() == "real_estate"
    finally:
        page.close()


def test_a_deal_is_entered_closed_and_reopened(browser, client, seed_accounts):
    _ok(
        client.put(
            "/api/settings",
            json={"company_type": "real_estate", "feature_brokerage": "true"},
        )
    )
    _customer(client, "Sample Seller")
    page, _handled = _open_at(browser, client, "#/brokerage/plans")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.wait_for_selector("text=No commission plans yet")
        assert all(a.is_visible() for a in page.locator(LINKS).all())

        page.get_by_role("button", name="+ Add Plan").click()
        form = page.locator("#brokerage-plan-form")
        form.locator("[name=name]").fill("Seventy")
        form.locator("[name=agent_percent]").fill("70")
        page.get_by_role("button", name="+ Add Fee").click()
        form.locator("[data-field=fee_name]").fill("File fee")
        form.locator("[data-field=amount]").fill("500")
        page.get_by_role("button", name="+ Add Tier").click()
        form.locator("[data-field=threshold]").fill("100000")
        form.locator("[data-field=tier_percent]").fill("80")
        form.locator("[type=submit]").click()
        page.wait_for_selector("#brokerage-plan-list-view tr:has-text('Seventy')")
        row = page.locator("#brokerage-plan-list-view tr", has_text="Seventy")
        assert "80% from $100,000.00" in row.inner_text()
        assert "File fee, $500.00" in row.inner_text()

        page.evaluate("location.hash = '#/brokerage/agents'")
        page.wait_for_selector("text=No agents yet")
        page.get_by_role("button", name="+ Add Agent").click()
        form = page.locator("#brokerage-agent-form")
        form.locator("[name=name]").fill("Avery Agent")
        form.locator("[name=plan_id]").select_option(label="Seventy")
        form.locator("[type=submit]").click()
        page.wait_for_selector("#brokerage-agent-list-view tr:has-text('Avery Agent')")
        page.get_by_role("button", name="Charges of Avery Agent").click()
        form = page.locator("#brokerage-charge-form")
        form.locator("[name=date]").fill("2026-01-05")
        form.locator("[name=description]").fill("Desk fee")
        form.locator("[name=amount]").fill("50")
        form.locator("[type=submit]").click()
        page.wait_for_selector("#modal-body >> text=$50.00 owed.")
        page.locator("#brokerage-charge-form button", has_text="Close").click()

        page.evaluate("location.hash = '#/brokerage/deals'")
        page.wait_for_selector("text=No deals yet")
        page.get_by_role("button", name="+ New Deal").click()
        form = page.locator("#brokerage-deal-form")
        form.locator("[name=property_address]").fill("1 Test Lane")
        form.locator("[name=customer_id]").select_option(label="Sample Seller")
        form.locator("[name=price]").fill("400000")
        form.locator("[name=commission_percent]").fill("3")
        form.locator("[name=expected_closing_date]").fill("2026-06-30")
        # the only agent is on it already, for all of the commission
        assert form.locator("[data-field=share_percent]").input_value() == "100"
        form.locator("[type=submit]").click()

        page.wait_for_selector(".brokerage-statement")
        said = page.locator("#page-content").inner_text()
        assert "Nothing is posted yet" in said
        # 12,000 less the 500 fee is 11,500: 70% is 8,050, less the 50 owed
        assert "$12,000.00" in said and "$8,000.00" in said

        page.get_by_role("button", name="Close Deal", exact=True).click()
        page.wait_for_selector("#brokerage-close-form .brokerage-statement")
        page.fill("#brk-close-date", "2026-06-15")
        page.locator("#brk-close-date").dispatch_event("change")
        page.wait_for_function(
            "!document.querySelector('#brokerage-close-form [type=submit]').disabled"
        )
        page.locator("#brokerage-close-form [type=submit]").click()
        page.wait_for_selector("text=This is what was posted")
        page.wait_for_selector("text=Bills this deal made")
        deal = _ok(client.get(f"{API}/deals"))[0]
        assert (deal["status"], deal["closed_date"]) == ("closed", "2026-06-15")

        page.get_by_role("button", name="Reopen", exact=True).click()
        # the app's own question, over the page
        page.locator(OK).click()
        page.wait_for_selector("text=Nothing is posted yet")
        assert _ok(client.get(f"{API}/deals"))[0]["status"] == "pending"

        page.get_by_role("button", name="Edit", exact=True).click()
        form = page.locator("#brokerage-deal-form")
        form.locator("[name=price]").fill("500000")
        form.locator("[type=submit]").click()
        page.wait_for_selector("text=$15,000.00")
        assert not errors, errors
    finally:
        page.close()


def test_a_refused_figure_is_said_on_its_box(browser, client, seed_accounts):
    _ok(
        client.put(
            "/api/settings",
            json={"company_type": "real_estate", "feature_brokerage": "true"},
        )
    )
    _agent(client)
    page, _handled = _open_at(browser, client, "#/brokerage/agents")
    try:
        page.get_by_role("button", name="Charges of Avery Agent").click()
        form = page.locator("#brokerage-charge-form")
        form.locator("[name=description]").fill("Desk fee")
        form.locator("[name=amount]").fill("-5")
        form.locator("[type=submit]").click()
        page.wait_for_selector(".amount-problem:has-text('must be more than 0')")
    finally:
        page.close()
