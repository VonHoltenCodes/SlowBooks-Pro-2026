"""Settings → Company → Features (#1320) in playwright's Chromium, on the
bakery's books, as an administrator uses it: untick Estimates and the page
says what stays before the save; saved, the Estimates entry leaves the
sidebar, its address says the area is turned off, the Report Center has no
Estimate Closing Rate and the Fast Rack offers no New Estimate; ticked
again, all of it is back. Payroll & HR off takes its sidebar entries and the
payroll sections of Settings with it, and Tax Forms stays; Foreign
currencies off takes the Currency and Exchange Rate fields off the invoice
form. The pure rules are tests/js/features_1320.test.cjs; the API is
tests/test_features_1320.py. Skipped where playwright or its Chromium is
not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)

SIDEBAR_HIDDEN = """(pages) => pages.filter(p => {
    const a = document.querySelector(`#sidebar .nav-link[data-page="${p}"]`);
    return a && a.closest('li').hidden; })"""


def _company_group(page, handled):
    _visit(page, handled, "#/settings")
    page.click("#settings-tab-company")
    page.wait_for_selector("#feature-estimates")
    # the notes come from the server after the page is drawn
    page.wait_for_function(
        "() => SettingsPage._featureStatus && SettingsPage._featureStatus.estimates"
    )


def _save(page, handled):
    page.click("#settings-save-btn")
    page.wait_for_function(
        "() => !document.getElementById('settings-save-btn').disabled"
    )
    settle(page, handled)


def test_estimates_off_and_on_again(browser, company, books):
    assert company.get("/api/estimates").json(), "the bakery has estimates"
    page, handled = _open_at(browser, company, "#/settings")
    try:
        _company_group(page, handled)
        note = page.locator("#feature-estimates-note")
        assert note.is_hidden()
        page.uncheck("#feature-estimates")
        # before the save: what stays
        assert note.is_visible()
        assert note.inner_text().startswith("1 estimate stays as entered")
        assert page.evaluate(SIDEBAR_HIDDEN, ["estimates"]) == []
        _save(page, handled)
        assert company.get("/api/settings").json()["feature_estimates"] == "false"
        assert page.evaluate(SIDEBAR_HIDDEN, ["estimates", "invoices"]) == ["estimates"]
        assert (
            page.evaluate("() => FastRack.allowed(FastRack.byId('new_estimate'))")
            is False
        )

        _visit(page, handled, "#/estimates")
        heading = page.locator("#page-content h3").first.inner_text()
        assert heading == "Create Estimates is turned off for this company"
        _visit(page, handled, "#/reports")
        page.evaluate(
            "() => { const b = document.getElementById('all-reports-toggle');"
            " if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); }"
        )
        reports = page.locator("#page-content").inner_text().lower()
        assert "estimate closing rate" not in reports
        assert "purchases by item" in reports
        # the records are all there for the API
        assert company.get("/api/estimates").json()

        # ticked again: everything back
        _company_group(page, handled)
        page.check("#feature-estimates")
        _save(page, handled)
        assert page.evaluate(SIDEBAR_HIDDEN, ["estimates"]) == []
        _visit(page, handled, "#/estimates")
        assert "turned off" not in page.locator("#page-content").inner_text()
    finally:
        page.close()


def test_payroll_and_foreign_currencies_off(browser, company, books):
    r = company.put(
        "/api/settings",
        json={"feature_payroll": "false", "feature_foreign_currency": "false"},
    )
    assert r.status_code == 200, r.text
    page, handled = _open_at(browser, company, "#/")
    try:
        hr = ["employees", "payroll", "hr-onboarding", "hr-time-entries", "hr-pto"]
        assert page.evaluate(SIDEBAR_HIDDEN, hr + ["hr-tax-forms"]) == hr
        # Tax Forms keeps the year-end forms and vendors' 1099s
        _visit(page, handled, "#/hr/tax-forms")
        assert "turned off" not in page.locator("#page-content").inner_text()
        # the Payroll page, by its address, says it is turned off
        _visit(page, handled, "#/payroll")
        assert (
            "turned off for this company" in page.locator("#page-content").inner_text()
        )

        _visit(page, handled, "#/settings")
        page.click("#settings-tab-payroll")
        settle(page, handled)
        assert page.locator("#settings-h-check-printing").is_visible()
        for h in (
            "settings-h-direct-deposit",
            "settings-h-payroll-accounts",
            "settings-h-leave-employer-share",
        ):
            assert page.locator(f"#{h}").is_hidden(), h

        _visit(page, handled, "#/invoices")
        page.evaluate("() => InvoicesPage.showForm()")
        page.wait_for_selector("#modal-body form")
        settle(page, handled)
        form = page.locator("#modal-body form").first
        assert form.locator("select[name=currency]").count() == 0
        assert form.locator("input[type=hidden][name=currency]").count() == 1
        assert "Exchange Rate" not in form.inner_text()
    finally:
        page.close()
