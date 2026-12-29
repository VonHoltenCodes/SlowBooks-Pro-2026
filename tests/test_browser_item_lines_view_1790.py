"""An item's lines are a report view with an address (#1790's check of the
other reports), in playwright's Chromium on the bakery's books
(tests/bakery_books.py).

Sales by Item and Purchases by Item open the documents behind a row. That
was a plain dialog drawn over the report: the toolbar's Back did nothing
over it, Close left the report along with the lines, and Back from a
document opened from a line returned to the report, not the lines. The
lines are a view now (#/reports/item-lines?kind=sales&item_id=3&…): Back
and "Back to Sales by Item" return to the report and to the row left, and
Back from a line's document returns to the lines.

Skipped where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import TITLE, _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

YEAR = "start_date=2026-01-01&end_date=2026-12-31"

STATE = """() => {
    const b = document.getElementById('back-btn'), r = b.getBoundingClientRect();
    const m = document.getElementById('modal'), a = document.activeElement;
    return { shown: !document.getElementById('modal-overlay').classList.contains('hidden'),
        title: document.getElementById('modal-title').textContent,
        hash: location.hash, mark: m.dataset.address || null, allowed: App.backAllowed(),
        on_top: document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === b,
        fill: !!document.getElementById('report-fill-btn'),
        back_to: [...m.querySelectorAll('[data-back-to]')].map(x => x.textContent.trim()),
        focus: a ? (a.dataset.rowKey || a.id || a.tagName) : null }; }"""


def _report(browser, company, view):
    page, handled = _open_at(browser, company, "#/reports")
    page.evaluate(f"location.hash = '#/reports/{view}?{YEAR}'")
    page.wait_for_selector("#report-content a[data-row-key^='item:']")
    settle(page, handled)
    return page, handled


def _open_lines(page, handled, key):
    name = page.inner_text(f"#report-content a[data-row-key='{key}']").strip()
    page.click(f"#report-content a[data-row-key='{key}']")
    page.wait_for_function("() => location.hash.startsWith('#/reports/item-lines?')")
    page.wait_for_function(f"(n) => ({TITLE})() === n", arg=name)
    settle(page, handled)
    return name


def test_back_is_live_over_an_items_lines_and_returns_to_its_row(
    browser, company, books
):
    page, handled = _report(browser, company, "sales-by-item")
    try:
        key = f"item:{books['service']}"
        _open_lines(page, handled, key)
        over = page.evaluate(STATE)
        assert over["hash"] == (
            f"#/reports/item-lines?kind=sales&item_id={books['service']}&{YEAR}"
        )
        assert over["mark"] == over["hash"] and over["allowed"] and over["on_top"]
        assert over["fill"] and over["back_to"] == ["Back to Sales by Item"]
        # the lines are the item's documents, each a link
        assert page.locator("#modal-body a[data-row-key^='line:']").count() >= 1
        page.click("#back-btn")
        page.wait_for_function(f"() => ({TITLE})() === 'Sales by Item'")
        page.wait_for_selector(f"#report-content a[data-row-key='{key}']")
        settle(page, handled)
        back = page.evaluate(STATE)
        assert back["hash"].startswith("#/reports/sales-by-item?")
        assert back["mark"] == back["hash"] and back["allowed"]
        assert back["focus"] == key
    finally:
        page.close()


def test_the_back_to_button_is_the_same_step(browser, company, books):
    page, handled = _report(browser, company, "sales-by-item")
    try:
        _open_lines(page, handled, f"item:{books['service']}")
        page.click("#modal-body [data-back-to='sales-by-item']")
        page.wait_for_function(f"() => ({TITLE})() === 'Sales by Item'")
        settle(page, handled)
        assert page.evaluate(STATE)["hash"].startswith("#/reports/sales-by-item?")
        # through history, not forward: one more Back is the Report Center
        page.click("#back-btn")
        page.wait_for_function("() => location.hash === '#/reports'")
    finally:
        page.close()


def test_back_from_a_lines_document_returns_to_the_lines(browser, company, books):
    page, handled = _report(browser, company, "sales-by-item")
    try:
        name = _open_lines(page, handled, f"item:{books['service']}")
        lines = page.evaluate("location.hash")
        page.click("#modal-body a[data-row-key='line:0']")
        page.wait_for_function(
            "() => /^#\\/(invoices|credit-memos|payments)\\/\\d+$/.test(location.hash)"
        )
        settle(page, handled)
        page.click("#back-btn")
        page.wait_for_function("(h) => location.hash === h", arg=lines)
        page.wait_for_function(f"(n) => ({TITLE})() === n", arg=name)
        settle(page, handled)
        again = page.evaluate(STATE)
        assert again["mark"] == lines and again["focus"] == "line:0"
    finally:
        page.close()


def test_the_lines_open_from_their_address_and_close_to_the_report_center(
    browser, company, books
):
    url = f"#/reports/item-lines?kind=sales&item_id={books['service']}&{YEAR}"
    page, handled = _open_at(browser, company, url)
    try:
        page.wait_for_selector("#modal-body a[data-row-key^='line:']")
        settle(page, handled)
        at = page.evaluate(STATE)
        assert at["mark"] == at["hash"] == url and at["title"] not in ("", "Item")
        # opened by its address alone, the button goes forward to the report
        page.click("#modal-body [data-back-to='sales-by-item']")
        page.wait_for_function(f"() => ({TITLE})() === 'Sales by Item'")
        assert page.evaluate("location.hash").startswith("#/reports/sales-by-item?")
    finally:
        page.close()


def test_a_purchase_items_lines_are_a_view_too(browser, company, books):
    page, handled = _report(browser, company, "purchases-by-item")
    try:
        key = page.get_attribute(
            "#report-content a[data-row-key^='item:']", "data-row-key"
        )
        _open_lines(page, handled, key)
        over = page.evaluate(STATE)
        assert over["hash"].startswith("#/reports/item-lines?kind=purchases&item_id=")
        assert over["mark"] == over["hash"] and over["allowed"]
        assert over["back_to"] == ["Back to Purchases by Item"]
        page.click("#modal-overlay .form-actions button:has-text('Close')")
        page.wait_for_function("() => location.hash === '#/reports'")
    finally:
        page.close()


@pytest.mark.parametrize(
    "query",
    ["", "?kind=sales", "?kind=stock&item_id=3", "?kind=purchases&item_id=unapplied"],
)
def test_an_address_that_names_no_item_is_the_report_center(
    browser, company, books, query
):
    page, handled = _open_at(browser, company, f"#/reports/item-lines{query}")
    try:
        page.wait_for_function("() => location.hash === '#/reports'")
        settle(page, handled)
        assert not page.evaluate(STATE)["shown"]
    finally:
        page.close()


def test_the_columns_choice_rides_to_the_lines_and_back(browser, company, books):
    """Sales by Item with a column per month (#1907): the grid, its choice
    on the address and the exports, kept through an item's lines and Back,
    and gone again with Total only."""
    grid = "#report-content table.sales-columns-grid"
    page, handled = _open_at(browser, company, "#/reports")
    page.evaluate(f"location.hash = '#/reports/sales-by-item?{YEAR}&columns=month'")
    page.wait_for_selector(f"{grid} a[data-row-key^='item:']")
    settle(page, handled)
    try:
        heads = page.eval_on_selector_all(
            f"{grid} thead th", "els => els.map(e => e.textContent.trim())"
        )
        assert (heads[0], heads[1], heads[-1]) == ("Item", "Jan 2026", "Total")
        assert len(heads) == 14
        assert page.input_value("#report-columns-select") == "month"
        html = page.inner_html("#report-content")
        assert "/sales-by-item/pdf?" in html and "columns=month" in html
        key = f"item:{books['service']}"
        _open_lines(page, handled, key)
        assert "columns=month" in page.evaluate("location.hash")
        page.click("#back-btn")
        page.wait_for_function(f"() => ({TITLE})() === 'Sales by Item'")
        page.wait_for_selector(f"{grid} a[data-row-key='{key}']")
        settle(page, handled)
        assert "columns=month" in page.evaluate("location.hash")
        page.select_option("#report-columns-select", "")
        page.wait_for_selector("#report-content th:has-text('Avg price')")
        settle(page, handled)
        assert "columns" not in page.evaluate("location.hash")
        assert page.locator(grid).count() == 0
        # Income by Customer draws the same grid, here a column per year
        page.evaluate(
            f"location.hash = '#/reports/income-by-customer?{YEAR}&columns=year'"
        )
        page.wait_for_selector(f"{grid} tbody tr")
        settle(page, handled)
        heads = page.eval_on_selector_all(
            f"{grid} thead th", "els => els.map(e => e.textContent.trim())"
        )
        assert heads == ["Customer", "2026", "Total"]
        assert page.input_value("#report-columns-select") == "year"
    finally:
        page.close()
