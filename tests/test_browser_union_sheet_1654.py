"""The union rate sheet editor (#1654) in playwright's Chromium, as an
administrator uses it: with Union Payroll turned on, a small sheet is typed
into the grid from the keyboard (classifications down, funds across, wages
first), saved, opened again with every value in place and the foreman's
wage worked out, then copied forward to the next year's date. The page's
logic is tests/js/union_payroll_1654.test.cjs; the API is
tests/test_union_rate_sheets_1654.py. Every name and number is made up.
Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _local(client):
    assert _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    loc = _ok(client.post("/api/union/locals", json={"name": "Carpenters Local 100"}))
    lid = loc["id"]
    jm = _ok(
        client.post(
            f"/api/union/locals/{lid}/classifications",
            json={"name": "Journeyman", "sort_order": 10},
        )
    )
    fm = _ok(
        client.post(
            f"/api/union/locals/{lid}/classifications",
            json={"name": "Foreman", "kind": "foreman", "sort_order": 20},
        )
    )
    fund = _ok(
        client.post(f"/api/union/locals/{lid}/funds", json={"name": "Test Fund"})
    )
    sheet = _ok(
        client.post(
            f"/api/union/locals/{lid}/sheets",
            json={"label": "June 2027", "effective_from": "2027-06-01"},
        )
    )
    return lid, jm, fm, fund, sheet


def test_a_sheet_is_typed_saved_reopened_and_copied_forward(
    browser, client, seed_accounts
):
    lid, jm, fm, fund, sheet = _local(client)
    page, handled = _open_at(browser, client, f"#/hr/union/sheets/{sheet['id']}")
    try:
        _visit(page, handled, f"#/hr/union/sheets/{sheet['id']}")
        page.wait_for_selector("#union-grid-form")
        # the sidebar shows the page with the switch on
        assert page.locator('#sidebar .nav-link[data-page="hr-union"]').is_visible()

        # the sheet takes the wide page, and with no apprentice step on the
        # local the next-step columns are off it until their box is ticked
        assert page.locator("#page-content.page-content--wide").count() == 1
        step = page.get_by_label("Journeyman: hours to the next step")
        assert step.is_hidden()
        page.get_by_label("Show the apprentice columns").check()
        assert step.is_visible()
        page.get_by_label("Show the apprentice columns").uncheck()
        assert step.is_hidden()
        # typed from the keyboard, by the fields' own names
        page.get_by_label("Journeyman wage (dollars)").fill("40.00")
        page.get_by_label("Journeyman wage (dollars)").press("Tab")
        assert page.evaluate("document.activeElement.getAttribute('aria-label')") == (
            "Journeyman shift or off-hours wage"
        )
        page.keyboard.type("44")
        page.get_by_label("Foreman wage: how it is figured").select_option(
            "dollars_over"
        )
        assert page.get_by_label("Foreman wage: figured from").is_visible()
        page.get_by_label("Foreman wage: figured from").select_option(str(jm["id"]))
        page.get_by_label("Foreman wage (dollars)").fill("3")
        page.get_by_label("Test Fund rate, every classification ($/hour)").fill("10.25")
        page.get_by_label("Test Fund rate, Foreman ($/hour)").fill("12")
        page.get_by_role("button", name="Save Rates").click()
        page.wait_for_function(
            "() => App._navSeq > 0 && document.querySelector('.union-resolved')"
        )
        settle(page, handled)

        saved = _ok(client.get(f"/api/union/sheets/{sheet['id']}"))
        wages = {w["classification_id"]: w for w in saved["wages"]}
        assert (
            wages[jm["id"]]["value"] == 40.0 and wages[jm["id"]]["second_wage"] == 44.0
        )
        assert wages[fm["id"]]["method"] == "dollars_over"
        assert wages[fm["id"]]["base_classification_id"] == jm["id"]
        cells = {c["classification_id"]: c["rate"] for c in saved["cells"]}
        assert cells == {None: 10.25, fm["id"]: 12.0}

        # opened again: every value in place, the foreman's dollars shown
        _visit(page, handled, f"#/hr/union/{lid}")
        page.get_by_role("link", name="June 2027").click()
        page.wait_for_selector("#union-grid-form")
        settle(page, handled)
        assert page.get_by_label("Journeyman wage (dollars)").input_value() == "40"
        assert page.get_by_label("Foreman wage: figured from").input_value() == str(
            jm["id"]
        )
        assert page.locator(".union-resolved").inner_text() == "= $43.00"
        assert (
            page.get_by_label(
                "Test Fund rate, every classification ($/hour)"
            ).input_value()
            == "10.25"
        )

        # copy forward to next year
        page.get_by_role("button", name="Copy Forward").first.click()
        page.wait_for_selector("#union-copy-forward")
        page.fill("#ucf-from", "2028-06-01")
        page.fill("#ucf-label", "June 2028")
        page.locator("#union-copy-forward button[type=submit]").click()
        page.wait_for_function(
            "() => /#\\/hr\\/union\\/sheets\\/\\d+$/.test(location.hash) "
            f"&& !location.hash.endsWith('/{sheet['id']}')"
        )
        page.wait_for_selector("#union-grid-form")
        settle(page, handled)
        assert page.locator("h2").first.inner_text() == "June 2028"
        assert page.get_by_label("Foreman wage (dollars)").input_value() == "3"
        assert (
            page.get_by_label("Test Fund rate, Foreman ($/hour)").input_value() == "12"
        )
        old = _ok(client.get(f"/api/union/sheets/{sheet['id']}"))
        assert old["effective_to"] == "2028-05-31"
    finally:
        page.close()


def test_the_page_is_off_until_union_payroll_is_turned_on(
    browser, client, seed_accounts
):
    page, handled = _open_at(browser, client, "#/hr/union")
    try:
        _visit(page, handled, "#/hr/union")
        heading = page.locator("#page-content h3").first.inner_text()
        assert heading == "Union Payroll is turned off for this company"
        assert page.locator('#sidebar .nav-link[data-page="hr-union"]').is_hidden()
    finally:
        page.close()
