"""The labor rate sheet (#1654, piece 4) in playwright's Chromium: on the
Union Payroll page the Labor Rate Sheet section takes the local's sheet in
force today and the default setup, ticks the classifications with a wage,
and Show Sheet draws the totals and a table per classification; a new
setup saved from its form becomes a choice. The page's logic is
tests/js/union_labor_rate_1654.test.cjs; the figuring is
tests/test_union_labor_rate_1654.py. Every name and number is made up.
Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)
from tests.test_union_labor_rate_1654 import (  # noqa: E402
    BASE,
    _ok,
    book,
    setup_body,
)


def test_the_sheet_is_shown_and_a_setup_added(browser, client):
    b = book(client)
    _ok(client.post(f"{BASE}/setups", json=setup_body(b)))
    page, handled = _open_at(browser, client, "#/hr/union")
    try:
        _visit(page, handled, "#/hr/union")
        page.get_by_role("heading", name="Labor Rate Sheet").wait_for()
        page.wait_for_selector(
            f"#lr-sheet option[value='{b['sheet']}']", state="attached"
        )
        boxes = page.locator("#lr-classes input[name='lr-class']")
        boxes.first.wait_for()
        assert boxes.count() == 3
        assert page.get_by_role("checkbox", name="Journeyman").is_checked()
        page.wait_for_selector(
            "#lr-setup option[value]:not([value=''])", state="attached"
        )
        page.get_by_label("Project").fill("Example Library Addition")
        page.get_by_role("button", name="Show Sheet").click()
        jm = page.get_by_role("table", name="Labor rate, Journeyman")
        jm.wait_for()
        settle(page, handled)
        text = jm.inner_text()
        assert "$84.23" in text and "$114.48" in text and "$144.71" in text
        assert "Vacation" in text and "Dues" not in text
        summary = page.get_by_role("table", name="Hourly rates by classification")
        assert summary.get_by_role("rowheader", name="Apprentice").count() == 1
        out = page.locator("#lr-out")
        assert "Assessment: $25.00 a month" in out.inner_text()
        assert "Project: Example Library Addition" in out.inner_text()

        page.get_by_role("button", name="+ New Setup").click()
        page.get_by_label("Name *").fill("Test Contractor B")
        page.get_by_label("Overhead (%)").fill("15")
        page.get_by_role("button", name="Save Setup").click()
        page.wait_for_selector(
            "#lr-setup option:has-text('Test Contractor B')", state="attached"
        )
        names = [s["name"] for s in _ok(client.get(f"{BASE}/setups"))]
        assert names == ["Test Contractor A", "Test Contractor B"]
    finally:
        page.close()
