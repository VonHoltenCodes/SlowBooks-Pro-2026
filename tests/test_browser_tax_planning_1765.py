"""Exercise the real planner page and its API through the browser harness."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401
    browser_fixture,
    company_fixture,
)


def test_compare_and_export(browser, company):
    page, handled = _open_at(browser, company, "#/tax/planning")
    try:
        page.locator("#tp-form").wait_for()
        page.locator("[name=business]").select_option("farm")
        for year, receipts, expenses, cash in (
            (2026, 200000, 80000, 120000),
            (2027, 120000, 80000, 40000),
        ):
            section = page.locator(f'.tp-year[data-year="{year}"]')
            for name, amount in (
                ("gross_receipts", receipts),
                ("deductible_expenses", expenses),
                ("cash_before_tax", cash),
            ):
                section.locator(f"[name={name}]").fill(str(amount))
        for name, kind, amount in (
            ("Defer grain", "commodity", 40000),
            ("Delay expense", "expense", 10000),
        ):
            page.get_by_role("button", name="Add scenario", exact=True).click()
            scenario = page.locator(".tp-scenario").last
            scenario.locator("[name=scenario_name]").fill(name)
            scenario.locator("[name=kind]").select_option(kind)
            scenario.locator(".tp-change [name=amount]").fill(str(amount))
            scenario.locator(".tp-change [name=eligibility_confirmed]").check()
        page.get_by_role("button", name="Compare scenarios").click()
        page.get_by_role("heading", name="Scenario comparison", exact=True).wait_for()
        result = page.locator("#tp-result")
        assert result.locator(".tp-plot").count() == 2
        assert "$40,000.00" in result.inner_text()
        assert "$10,000.00" in result.inner_text()
        assert (
            "Defer grain" in result.inner_text()
            and "Delay expense" in result.inner_text()
        )
        with page.expect_download() as download:
            page.locator("#tp-export").click()
        assert download.value.suggested_filename == "tax_planning_cpa_review.csv"
        assert "/api/tax/planning/report" in handled
        page.locator(".tp-change [name=amount]").last.fill("15000")
        assert page.locator("#tp-export").is_disabled()
        assert "Inputs changed" in page.locator("#tp-message").inner_text()
    finally:
        page.close()
