"""The certified payroll page (#1654, piece 5) in playwright's Chromium, as
an administrator uses it: with Union Payroll on, a job with a processed
week opens from the Union Payroll page's Certified Payroll section, shows
the week in the wide frozen table with the employee's name as the row
header, and the Statement of Compliance is filled by its fields' names
and saved. The page's logic is tests/js/certified_payroll_1654.test.cjs;
the API is tests/test_certified_payroll_1654.py. Every name and number is
made up. Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_certified_payroll_1654 import WEEK, _ned, _report  # noqa: E402
from tests.test_prevailing_wage_1654 import book  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)


def test_a_week_is_shown_and_its_statement_saved(browser, client, seed_accounts):
    b = book(client)
    _ned(client, b)
    page, handled = _open_at(browser, client, "#/hr/union")
    try:
        _visit(page, handled, "#/hr/union")
        page.wait_for_selector("#cp-h")
        page.get_by_role("link", name="Test Owner: Test School").click()
        page.wait_for_selector("table.table--frozen")
        settle(page, handled)
        # the newest week with time is shown first: choose the report week
        page.get_by_label("Week ending", exact=True).fill(WEEK)
        page.get_by_role("button", name="Show Report").click()
        page.wait_for_function(
            "() => document.querySelector('#cp-out') && "
            "document.querySelector('#cp-out').textContent.includes('Payroll no. 2')"
        )
        settle(page, handled)
        assert page.locator("#page-content.page-content--wide").count() == 1
        rows = page.locator("table.table--frozen tbody th[scope=row]")
        assert rows.count() == 2
        assert rows.first.inner_text() == "Example, Ned"
        assert "Left off" in page.locator("#cp-out").inner_text()

        page.get_by_label("Signer's name").fill("Sam Example")
        page.get_by_label("Signer's title").fill("Payroll Manager")
        page.get_by_label("Exceptions (list them below)").check()
        page.get_by_label("Exception 1: classification").fill("Operator")
        page.get_by_label("Exception 1: explanation").fill("Test plan pays part")
        page.get_by_role("button", name="Save Statement").click()
        page.wait_for_function(
            "() => !document.querySelector('#cp-out').textContent.includes('Not saved yet')"
        )
        settle(page, handled)
        st = _report(client, b["school"]).json()["statement"]
        assert (st["signer_name"], st["signer_title"], st["fringe_choice"]) == (
            "Sam Example",
            "Payroll Manager",
            "exceptions",
        )
        assert st["exceptions"] == [
            {"classification": "Operator", "explanation": "Test plan pays part"}
        ]
    finally:
        page.close()
