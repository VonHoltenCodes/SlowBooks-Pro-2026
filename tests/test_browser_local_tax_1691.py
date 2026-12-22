"""Local Taxes (#1691) in playwright's Chromium, as an administrator uses it:
a jurisdiction is added and chosen on an employee, whose form then says the
one rate is not used; the quarter's report is shown and billed. The page's
logic is tests/js/local_tax_1691.test.cjs; the API is
tests/test_local_tax_1691.py. Every name, code and rate is made up. Skipped
where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_local_tax_1691 import (  # noqa: E402
    _employee,
    _ok,
    _run,
    _worker,
    setup as _setup,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
)

setup = _setup  # the fixture


def test_a_jurisdiction_is_added_chosen_reported_and_billed(browser, client, setup):
    worker = _worker(client, setup)
    _run(client, [worker["id"]])
    flat = _employee(client, "Blake")
    page, _handled = _open_at(browser, client, "#/hr/local-taxes")
    try:
        page.wait_for_selector("#local-tax-list-view")
        delete = page.get_by_role("button", name="Delete Work Borough")
        assert delete.get_attribute("aria-disabled") == "true"

        page.get_by_role("button", name="+ Add Jurisdiction").click()
        form = page.locator("#local-tax-form")
        form.locator("[name=name]").fill("New Township")
        form.locator("[name=code]").fill("999970")
        form.locator("[name=resident_rate]").fill("1.25")
        form.locator("[name=lst_annual]").fill("10")
        form.locator("[type=submit]").click()
        page.wait_for_selector("#local-tax-list-view tr:has-text('New Township')")

        page.evaluate(f"EmployeesPage.showForm({flat['id']})")
        page.wait_for_selector("#emp-work-tax")
        note = page.locator("#emp-local-note")
        assert note.inner_text().startswith("Used only while")
        page.select_option("#emp-work-tax", label="New Township, PA, 999970")
        assert note.inner_text().startswith("Not used:")
        assert page.locator("#emp-lst-reason").is_disabled()
        page.locator("#emp-lst-exempt").check()
        assert page.locator("#emp-lst-reason").is_enabled()
        page.locator("#modal-overlay form [type=submit]").first.click()
        page.wait_for_function("location.hash === '#/employees'")
        saved = _ok(client.get(f"/api/employees/{flat['id']}"))
        assert saved["work_tax_jurisdiction_id"] is not None
        assert saved["lst_exempt_reason"] == "low_income"

        page.evaluate("location.hash = '#/hr/local-taxes'")
        page.wait_for_selector("#ltr-form")
        page.fill("#ltr-year", "2026")
        page.select_option("#ltr-quarter", "1")
        page.click("#ltr-form [type=submit]")
        page.wait_for_selector(".ltr-report")
        assert "$42.00 withheld" in page.locator(".ltr-report").inner_text()
        page.on("dialog", lambda d: d.accept())
        page.get_by_role("button", name="Make Bill to Test Tax Bureau").click()
        page.wait_for_selector("text=Already billed")
        again = page.get_by_role("button", name="Make Bill to Test Tax Bureau")
        assert again.get_attribute("aria-disabled") == "true"
    finally:
        page.close()
