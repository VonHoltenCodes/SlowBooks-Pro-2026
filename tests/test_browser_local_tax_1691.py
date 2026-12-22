"""Local Taxes (#1691) in playwright's Chromium, as an administrator uses it:
a jurisdiction is added and chosen on an employee, whose form then says the
one rate is not used; the quarter's report is shown and billed. The page's
logic is tests/js/local_tax_1691.test.cjs; the API is
tests/test_local_tax_1691.py. Every name, code and rate is made up. Skipped
where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.app_questions import on_question
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_local_tax_1691 import (  # noqa: E402
    _employee,
    _ok,
    _run,
    _worker,
)
from tests.test_local_tax_1691 import (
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
        # the checkbox's hint stands beside its label, not on a line under it
        # (2.33.2 round 3)
        beside = page.evaluate("""() => {
            const label = document.querySelector('label[for=emp-lst-exempt]');
            const hint = label.nextElementSibling;
            const a = label.getBoundingClientRect(), b = hint.getBoundingClientRect();
            return [hint.tagName, getComputedStyle(label).display,
                getComputedStyle(label.parentElement).display,
                Math.round(a.top), Math.round(a.bottom), Math.round(b.top), Math.round(b.bottom),
                b.top < a.bottom && b.left >= a.right - 1]; }""")
        assert beside[-1], beside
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
        on_question(page, lambda d: d.accept())
        page.get_by_role("button", name="Make Bill to Test Tax Bureau").click()
        page.wait_for_selector("text=Already billed")
        again = page.get_by_role("button", name="Make Bill to Test Tax Bureau")
        assert again.get_attribute("aria-disabled") == "true"
    finally:
        page.close()


def test_a_pennsylvania_municipality_is_found_in_the_register(browser, client, setup):
    """Find it in Pennsylvania's register fills the form from the state's own
    figures (these are the published ones), says where they came from, and
    the jurisdiction saves; its Rates can be filled the same way."""
    page, _handled = _open_at(browser, client, "#/hr/local-taxes")
    try:
        page.wait_for_selector("#local-tax-list-view")
        page.get_by_role("button", name="+ Add Jurisdiction").click()
        form = page.locator("#local-tax-form")
        find = page.get_by_label("Find it in Pennsylvania's register")
        find.fill("no such place anywhere")
        find.press("Enter")  # Enter searches; it does not send the form
        page.wait_for_selector("#lt-find-results:has-text('Nothing in the register')")
        assert form.is_visible()

        find.fill("scranton city")
        page.get_by_role("button", name="Find", exact=True).click()
        line = page.get_by_role(
            "button", name="Scranton City · Lackawanna County · Scranton S D · 350901"
        )
        line.click()
        value = lambda name: form.locator(f"[name={name}]").input_value()  # noqa: E731
        assert (value("name"), value("state"), value("code")) == (
            "Scranton City",
            "PA",
            "350901",
        )
        assert (value("resident_rate"), value("nonresident_rate")) == ("3.4", "1")
        assert (value("lst_annual"), value("lst_exempt_under")) == ("156", "15600")
        assert value("effective_date") == "2027-01-01"
        note = page.locator("#lt-find-results").inner_text()
        assert "Filled from EIT / PIT / LST Tax Registers (Official) for 2027" in note
        assert "Earned income tax collector in the register:" in note

        form.locator("[type=submit]").click()
        page.wait_for_selector("#local-tax-list-view tr:has-text('Scranton City')")
        made = [
            j
            for j in _ok(client.get("/api/payroll/local-tax/jurisdictions"))
            if j["code"] == "350901"
        ][0]
        assert made["rates"][0]["lst_annual"] == 156
        assert made["rates"][0]["lst_exempt_under"] == 15600

        page.get_by_role("button", name="Rates of Scranton City").click()
        rates = page.locator("#local-tax-rate-form")
        rates.locator("[name=resident_rate]").fill("9")
        page.get_by_role("button", name="Fill from Pennsylvania's register").click()
        page.wait_for_selector("#lt-find-results:has-text('Filled from')")
        assert rates.locator("[name=resident_rate]").input_value() == "3.4"
        assert rates.locator("[name=effective_date]").input_value() == "2027-01-01"
    finally:
        page.close()
