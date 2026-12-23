"""Wages not paid in cash (#1729) in playwright's Chromium: the employee is
marked, the ready-made type is added from its button, a pay run is made with
a line of it, and a benefit code shows its employer-side taxes only when
ticked. Every name and number is made up. Skipped where playwright or its
Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_earnings_types_unchanged_1690 import _emp, _ok  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)


def test_the_premium_is_set_up_and_run(browser, client, seed_accounts):
    lena = _emp(client, "Lena", pay_type="salary", pay_rate=52000)
    page, handled = _open_at(browser, client, "#/employees")
    try:
        page.evaluate(f"() => EmployeesPage.showForm({lena})")
        page.get_by_label("More than 2% S corporation shareholder", exact=True).check()
        page.get_by_role("button", name="Save Employee").click()
        settle(page, handled)
        assert _ok(client.get(f"/api/employees/{lena}"))["scorp_shareholder"] is True

        _visit(page, handled, "#/hr/earnings-types")
        page.get_by_role("button", name="Add 2% Shareholder Health").click()
        form = page.locator("form:has(#et-name)")
        expect(page.locator("#et-account")).to_be_hidden()
        expect(form).to_contain_text("States differ")
        # hours can't be chosen while it is not cash; the account is back after
        hours = page.locator("#et-calc option[value=hours_rate]")
        expect(hours).to_be_disabled()
        cash = page.locator("#et-non-cash")
        cash.uncheck()
        expect(page.locator("#et-account")).to_be_visible()
        expect(hours).to_be_enabled()
        cash.check()
        form.get_by_role("button", name="Save Earnings Type").click()
        row = page.locator("tr[data-id]", has_text="2% Shareholder Health")
        expect(row).to_contain_text("Not paid in cash · 2% shareholders only")
        expect(
            page.get_by_role("button", name="Add 2% Shareholder Health")
        ).to_have_count(0)
        settle(page, handled)

        _visit(page, handled, "#/payroll")
        page.get_by_role("button", name="+ New Pay Run").click()
        run = page.locator("form:has(#pr-error)")
        for field, day in (
            ("period_start", "2026-07-01"),
            ("period_end", "2026-07-14"),
            ("pay_date", "2026-07-20"),
        ):
            run.locator(f"[name={field}]").fill(day)
        run.get_by_role("button", name="+ Add Earnings").click()
        page.get_by_label("Earnings type, line 1").select_option(
            label="2% Shareholder Health (not paid in cash)"
        )
        page.get_by_label("Amount, earnings line 1").fill("1000")
        run.get_by_role("button", name="Calculate Payroll").click()
        page.wait_for_selector("tr[data-id] >> text=$2,000.00")
        page.get_by_role("button", name="View", exact=True).click()
        card = page.locator('section[aria-label="Taxable, not paid in cash"]')
        expect(card).to_contain_text("$1,000.00")
        page.keyboard.press("Escape")
        settle(page, handled)

        _visit(page, handled, "#/hr/benefits")
        page.evaluate("() => BenefitsPage.showCodeForm()")
        side = page.locator("#ben-employer-tax")
        expect(side).to_be_hidden()
        page.locator("[name=employer_taxable]").check()
        expect(side).to_be_visible()
        page.locator("[name=employer_box14_label]").fill("GTL")
        page.locator("[name=employer_subject_state]").uncheck()
        page.locator("[name=code]").fill("GTLX")
        page.locator("form:has(#ben-employer-tax) [name=name]").fill("Group Life")
        page.get_by_role("button", name="Save Benefit Code").click()
        settle(page, handled)
        code = _ok(client.get("/api/benefits/codes"))[0]
        assert code["employer_taxable"] and code["employer_box14_label"] == "GTL"
        assert code["employer_subject_ss"] and not code["employer_subject_state"]
    finally:
        page.close()
