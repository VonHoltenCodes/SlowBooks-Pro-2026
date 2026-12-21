"""Settings → Company → Features (#1320) in playwright's Chromium, on the
bakery's books, as an administrator uses it: untick Estimates and the page
says what stays before the save; saved, the Estimates entry leaves the
sidebar, its address says the area is turned off, the Report Center has no
Estimate Closing Rate and the Fast Rack offers no New Estimate; ticked
again, all of it is back. Payroll & HR off takes its sidebar entries and the
payroll sections of Settings with it, and Tax Forms stays; Foreign
currencies off takes the Currency and Exchange Rate fields off the invoice
form. Email Reminders (#1648) is locked while the app sends reminders
itself, says what stays once that is off, and saved off takes Collections
from the sidebar and a customer's reminder box from its form; Online
Payments off takes the Online Payments section of Settings, an invoice's
Copy Payment Link and its No online payment box (kept, unseen) away.
Classes (#1648) is locked while a class is active, says what stays once the
classes are archived, and saved off takes the Classes sidebar entry, the
Classes section of Settings, the P&L by Class card, the invoice form's
Class (an edited invoice keeps its class, unseen; a new one sends none),
the register's class filter and the General Ledger's Class column and
filter away. The pure rules are tests/js/features_1320.test.cjs; the API is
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


def test_email_reminders_locked_then_off(browser, company, books):
    r = company.post(
        "/api/collections/rules",
        json={"days_from_due": 7, "subject": "A reminder", "body": "Still open."},
    )
    assert r.status_code == 201, r.text
    assert (
        company.put(
            "/api/settings", json={"invoice_reminders_auto": "true"}
        ).status_code
        == 200
    )
    page, handled = _open_at(browser, company, "#/settings")
    try:
        _company_group(page, handled)
        box = page.locator("#feature-email_reminders")
        note = page.locator("#feature-email_reminders-note")
        # sending by itself: ticked, locked, and the reason under it
        assert box.is_checked() and box.is_disabled()
        assert note.inner_text().startswith(
            "Email Reminders stays on while SlowBooks Pro sends reminders itself"
        )

        assert (
            company.put(
                "/api/settings", json={"invoice_reminders_auto": "false"}
            ).status_code
            == 200
        )
        _company_group(page, handled)
        assert box.is_enabled()
        page.uncheck("#feature-email_reminders")
        assert note.inner_text().startswith("1 reminder rule stays as entered")
        _save(page, handled)
        assert company.get("/api/settings").json()["feature_email_reminders"] == (
            "false"
        )
        assert page.evaluate(SIDEBAR_HIDDEN, ["collections", "invoices"]) == [
            "collections"
        ]
        assert (
            page.evaluate("() => FastRack.allowed(FastRack.byId('collections'))")
            is False
        )
        page.click("#settings-tab-sales")
        settle(page, handled)
        assert page.locator("#settings-collections").is_hidden()

        _visit(page, handled, "#/collections")
        assert (
            "turned off for this company" in page.locator("#page-content").inner_text()
        )
        # a customer's form keeps its choice, unseen
        cust = company.get("/api/customers").json()[0]["id"]
        _visit(page, handled, "#/customers")
        page.evaluate("(id) => CustomersPage.showForm(id)", cust)
        page.wait_for_selector("#modal-body form")
        settle(page, handled)
        form = page.locator("#modal-body form").first
        assert "reminders" not in form.inner_text()
        kept = form.locator("input[name=invoice_reminders_enabled]")
        assert kept.count() == 1 and kept.is_hidden()
        # the rules are all there for the API
        assert len(company.get("/api/collections/rules").json()) == 1
    finally:
        page.close()


def test_online_payments_off(browser, company, books):
    inv = company.get("/api/invoices").json()[0]["id"]
    assert (
        company.put(
            "/api/settings", json={"feature_online_payments": "false"}
        ).status_code
        == 200
    )
    page, handled = _open_at(browser, company, "#/settings")
    try:
        page.click("#settings-tab-connections")
        settle(page, handled)
        assert page.locator("#settings-h-online-payments").is_hidden()
        assert page.locator("#settings-h-bill-payments").is_visible()

        _visit(page, handled, f"#/invoices/{inv}")
        assert page.get_by_role("button", name="Copy Payment Link").count() == 0
        assert page.get_by_role("button", name="Save PDF").count() == 1

        _visit(page, handled, "#/invoices")
        page.evaluate("(id) => InvoicesPage.showForm(id)", inv)
        page.wait_for_selector("#modal-body form")
        settle(page, handled)
        form = page.locator("#modal-body form").first
        assert "Online payment" not in form.inner_text()
        kept = form.locator("input[name=no_online_payment]")
        assert kept.count() == 1 and kept.is_hidden()
        # the API still reads the pay link
        assert company.get(f"/api/payments/payment-link/{inv}").status_code == 200
    finally:
        page.close()


def test_classes_locked_then_off(browser, company, books):
    def ok(r):
        assert r.status_code in (200, 201), r.text
        return r.json()

    retail = ok(company.post("/api/classes", json={"name": "Retail"}))["id"]
    wholesale = ok(company.post("/api/classes", json={"name": "Wholesale"}))["id"]
    cust = company.get("/api/customers").json()[0]["id"]
    inv = ok(
        company.post(
            "/api/invoices",
            json={
                "customer_id": cust,
                "date": "2026-09-14",
                "class_id": retail,
                "lines": [{"description": "Wedding cake", "quantity": 1, "rate": 240}],
            },
        )
    )["id"]
    gl = "#/reports/general-ledger?start_date=2026-09-01&end_date=2026-09-30"
    page, handled = _open_at(browser, company, "#/settings")
    try:
        # on: the register's and the ledger's class filters are there
        _visit(page, handled, f"#/banking/{books['checking']}")
        page.wait_for_selector("#reg-filters")
        assert page.locator("#reg-class").count() == 1
        _visit(page, handled, gl)
        page.wait_for_selector("#report-content table")
        assert page.locator("#gl-class").count() == 1

        # two active classes: the box is locked, and says what to do first
        _company_group(page, handled)
        box = page.locator("#feature-classes")
        assert box.is_checked() and box.is_disabled()
        note = page.locator("#feature-classes-note")
        assert note.is_visible()
        assert note.inner_text().startswith(
            "Classes stays on while 2 classes besides Uncategorized are active:"
        )
        assert note.inner_text().endswith(
            "Archive them under Settings → Classes first."
        )

        for cid in (retail, wholesale):
            ok(company.put(f"/api/classes/{cid}", json={"is_archived": True}))
        _company_group(page, handled)
        assert page.locator("#feature-classes").is_enabled()
        assert page.locator("#feature-classes-note").is_hidden()
        page.uncheck("#feature-classes")
        note = page.locator("#feature-classes-note")
        assert note.is_visible()
        assert note.inner_text().startswith(
            "2 archived classes stay as entered, and every transaction keeps"
        )
        _save(page, handled)
        assert company.get("/api/settings").json()["feature_classes"] == "false"
        assert page.evaluate(SIDEBAR_HIDDEN, ["classes", "accounts"]) == ["classes"]
        assert (
            page.evaluate("() => FastRack.allowed(FastRack.byId('classes'))") is False
        )
        page.click("#settings-tab-lists")
        settle(page, handled)
        assert page.locator("#settings-h-classes").is_hidden()
        assert page.locator("#settings-h-cost-types").is_visible()

        _visit(page, handled, "#/classes")
        assert (
            "turned off for this company" in page.locator("#page-content").inner_text()
        )
        _visit(page, handled, "#/reports")
        page.evaluate(
            "() => { const b = document.getElementById('all-reports-toggle');"
            " if (b && b.getAttribute('aria-expanded') !== 'true') b.click(); }"
        )
        center = page.locator("#page-content").inner_text().lower()
        for card in ("p&l by class", "p&l unclassified", "reclassify transactions"):
            assert card not in center, card
        assert "general ledger" in center

        # the invoice keeps its class, unseen; a new one sends none
        _visit(page, handled, "#/invoices")
        for which, want in ((inv, str(retail)), (None, "")):
            if which:
                page.evaluate("(id) => InvoicesPage.showForm(id)", which)
            else:
                page.evaluate("() => InvoicesPage.showForm()")
            page.wait_for_selector("#modal-body form")
            settle(page, handled)
            form = page.locator("#modal-body form").first
            assert form.locator("select[name=class_id]").count() == 0
            kept = form.locator("input[type=hidden][name=class_id]")
            assert kept.count() == 1 and kept.input_value() == want, which
            heads = form.locator("thead th:visible").all_inner_texts()
            assert "Class" not in [h.strip() for h in heads], heads
            assert "Class" not in form.inner_text().split()
            page.keyboard.press("Escape")
            settle(page, handled)

        # the register and the ledger: no class filter, no Class column
        _visit(page, handled, f"#/banking/{books['checking']}")
        page.wait_for_selector("#reg-filters")
        assert page.locator("#reg-class").count() == 0
        _visit(page, handled, gl)
        page.wait_for_selector("#report-content table")
        assert page.locator("#gl-class").count() == 0
        heads = page.evaluate(
            "() => [...document.querySelector('#report-content table thead')"
            ".querySelectorAll('th')].map(t => t.textContent.trim())"
        )
        assert heads == [
            "Date",
            "Description",
            "Reference",
            "Source",
            "Debit",
            "Credit",
            "Balance",
        ]
        # the API answers as before: the invoice's class, the report by class
        assert company.get(f"/api/invoices/{inv}").json()["class_id"] == retail
        assert (
            company.get(
                "/api/reports/profit-loss-by-class",
                params={"start_date": "2026-09-01", "end_date": "2026-09-30"},
            ).status_code
            == 200
        )
    finally:
        page.close()
