"""Earnings types (#1690) in playwright's Chromium: a type is set up on its
form, a pay run is made with lines of two types, the run's window and the
payroll register show them. Every name and number is made up. Skipped where
playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_earnings_types_1690 import kind  # noqa: E402
from tests.test_earnings_types_unchanged_1690 import _emp, _ok  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)

# The register's Total row ends above the bottom of its box's inside, with
# nothing left to scroll to.
TOTAL_SHOWN = """() => {
    const box = document.querySelector('.list-scroll');
    const foot = box.querySelector('tfoot').getBoundingClientRect();
    return foot.bottom <= box.getBoundingClientRect().top + box.clientTop + box.clientHeight
        && box.scrollHeight <= box.clientHeight; }"""


def test_a_type_is_set_up_and_paid(browser, client, seed_accounts):
    hal = _emp(client, "Hal")
    kind(client, "Commission", "typed")
    page, handled = _open_at(browser, client, "#/hr/earnings-types")
    try:
        _visit(page, handled, "#/hr/earnings-types")
        page.get_by_role("button", name="+ Add Earnings Type").click()
        form = page.locator("form:has(#et-name)")
        form.get_by_label("Name on the pay stub *").fill("Call-In")
        # only the fields the calculation uses are shown
        expect(page.locator("#et-multiplier")).to_be_hidden()
        page.locator("#et-calc").select_option("typed")
        overtime = form.get_by_label("Hours count toward overtime", exact=True)
        expect(overtime).to_be_hidden()
        page.locator("#et-calc").select_option("hours_multiplier")
        expect(overtime).to_be_visible()
        page.locator("#et-multiplier").fill("1.5")
        form.get_by_label("Social Security").uncheck()
        form.get_by_role("button", name="Save Earnings Type").click()
        row = page.locator("tr[data-id]", has_text="Call-In")
        expect(row).to_contain_text("Hours × rate × 1.5")
        expect(row).to_contain_text("Not subject to: Social Security")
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
        run.locator(".pr-hours").fill("40")
        add = run.get_by_role("button", name="+ Add Earnings")
        for n, (type_, box, value) in enumerate(
            [("Call-In", "Hours", "2"), ("Commission", "Amount", "100")], 1
        ):
            add.click()
            page.get_by_label(f"Earnings type, line {n}").select_option(label=type_)
            page.get_by_label(f"{box}, earnings line {n}").fill(value)
        expect(page.get_by_label("Amount, earnings line 1")).to_be_hidden()
        run.get_by_role("button", name="Calculate Payroll").click()
        page.wait_for_selector("tr[data-id] >> text=$960.00")
        settle(page, handled)

        made = _ok(client.get("/api/payroll"))[0]
        lines = made["stubs"][0]["earnings"]
        assert [(e["name"], e["amount"]) for e in lines] == [
            ("Call-In", 60),
            ("Commission", 100),
        ]
        assert made["stubs"][0]["employee_id"] == hal
        page.get_by_role("button", name="View", exact=True).click()
        card = page.locator('section[aria-label="Other earnings"]')
        expect(card).to_contain_text("$20.00 × 1.5")
        page.keyboard.press("Escape")

        _ok(client.post(f"/api/payroll/{made['id']}/process"))
        _visit(page, handled, "#/payroll/register")
        page.locator("#reg-start").fill("2026-01-01")
        page.locator("#reg-end").fill("2026-12-31")
        page.get_by_role("button", name="Show", exact=True).click()
        heads = page.locator("table thead th")
        expect(heads.filter(has_text="Call-In Hours")).to_have_count(1)
        expect(page.locator("tfoot")).to_contain_text("$960.00")
        # PM3-9: while the table is wider than its box the sideways bar is
        # always there, so every engine counts it in the box's height, and
        # the Total row is whole above it; a table that fits has no bar (the
        # page's width cap is off here, so that it can)
        page.add_style_tag(content="#page-content { max-width: none !important; }")
        for view in ("By Employee", "By Pay Run"):
            page.get_by_role("button", name=view).click()
            settle(page, handled)
            for width, overflow in ((1000, "scroll"), (2400, "auto")):
                page.set_viewport_size({"width": width, "height": 900})
                page.wait_for_function(
                    "want => getComputedStyle(document.querySelector("
                    "'.list-scroll')).overflowX === want",
                    arg=overflow,
                )
                assert page.evaluate(TOTAL_SHOWN), (view, width)
        page.set_viewport_size({"width": 1500, "height": 980})
        page.get_by_role("button", name="By Paycheck").click()
        expect(page.locator("tbody tr")).to_contain_text(["Hal Example"])
        settle(page, handled)
    finally:
        page.close()
