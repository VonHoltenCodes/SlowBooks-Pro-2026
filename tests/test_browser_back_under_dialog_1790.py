"""Back works over a reconciliation opened from Reconciliation Reports
(#1790), in playwright's Chromium on the bakery's books (tests/bakery_books.py).

Reports → Reconciliation Reports → View drew the reconciliation's report as
a plain dialog over the list. A dialog with no address of its own is a form
to the toolbar's Back, which sits inert under the overlay so that it cannot
discard something half typed; but this one is a report being read. It is a
view with an address now (#/reports/reconciliation-report?id=4): Back
returns to the list and to the row left, as Close does, the list keeps its
own address when it comes back, and the report has Fill window as every
report has. The same report opened from Banking's own Reconciliations list
is still a plain dialog over the page.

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

LIST = "#/reports/reconciliation-reports"

# The toolbar's Back and the dialog under or over it.
STATE = """() => {
    const b = document.getElementById('back-btn'), r = b.getBoundingClientRect();
    const m = document.getElementById('modal'), a = document.activeElement;
    return { shown: !document.getElementById('modal-overlay').classList.contains('hidden'),
        title: document.getElementById('modal-title').textContent,
        hash: location.hash, mark: m.dataset.address || null,
        allowed: App.backAllowed(), disabled: b.disabled,
        on_top: document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2) === b,
        fill: !!document.getElementById('report-fill-btn'),
        focus: a ? (a.dataset.rowKey || a.id || a.tagName) : null }; }"""


def _view_url(books):
    return f"#/reports/reconciliation-report?id={books['reconciliation']}"


def _to_the_view(browser, company, books):
    """The Report Center, then its Reconciliation Reports card's address,
    then View on the bakery's one reconciliation: two hops, as a person
    makes them."""
    page, handled = _open_at(browser, company, "#/reports")
    page.evaluate(f"location.hash = '{LIST}'")
    page.wait_for_function(f"() => ({TITLE})() === 'Reconciliation Reports'")
    settle(page, handled)
    page.click("#modal-overlay button:has-text('View')")
    page.wait_for_function(f"() => ({TITLE})().startsWith('Reconciliation \\u2014')")
    settle(page, handled)
    return page, handled


def test_back_is_live_over_the_reconciliation_and_returns_to_the_row(
    browser, company, books
):
    page, handled = _to_the_view(browser, company, books)
    try:
        over = page.evaluate(STATE)
        # the view has its own address, and it is the dialog's: Back is
        # live, above the overlay, and the report can be made larger
        assert over["hash"] == _view_url(books) and over["mark"] == over["hash"]
        assert over["allowed"] and not over["disabled"] and over["on_top"]
        assert over["fill"]
        page.click("#back-btn")
        page.wait_for_function(f"() => ({TITLE})() === 'Reconciliation Reports'")
        settle(page, handled)
        back = page.evaluate(STATE)
        assert back["shown"] and back["hash"] == LIST
        # the list is addressed again (it used to come back without its
        # mark, with Back inert over it), and focus is on the row left
        assert back["mark"] == LIST and back["allowed"] and back["on_top"]
        assert back["focus"] == f"reconciliation:{books['reconciliation']}"
        # and one more Back is the Report Center
        page.click("#back-btn")
        page.wait_for_function("() => location.hash === '#/reports'")
    finally:
        page.close()


def test_close_on_the_reconciliation_is_the_same_step_back(browser, company, books):
    page, handled = _to_the_view(browser, company, books)
    try:
        page.click("#modal-overlay .form-actions button:has-text('Close')")
        page.wait_for_function(f"() => ({TITLE})() === 'Reconciliation Reports'")
        settle(page, handled)
        back = page.evaluate(STATE)
        assert back["hash"] == LIST and back["mark"] == LIST
        assert back["allowed"] and back["on_top"]
        # Close went back through history, not forward onto a second copy
        # of the list: Back from here is the Report Center
        page.click("#back-btn")
        page.wait_for_function("() => location.hash === '#/reports'")
    finally:
        page.close()


def test_the_reconciliation_opens_from_its_address(browser, company, books):
    """A reload, a bookmark or a pasted link: the report, over the Report
    Center, and Close goes to the list it belongs to."""
    page, handled = _open_at(browser, company, _view_url(books))
    try:
        page.wait_for_function(
            f"() => ({TITLE})().startsWith('Reconciliation \\u2014')"
        )
        settle(page, handled)
        at = page.evaluate(STATE)
        assert at["mark"] == at["hash"] == _view_url(books) and at["fill"]
        page.click("#modal-overlay .form-actions button:has-text('Close')")
        page.wait_for_function(f"() => ({TITLE})() === 'Reconciliation Reports'")
        assert page.evaluate("location.hash") == LIST
    finally:
        page.close()


def test_an_address_that_names_no_reconciliation_is_the_report_center(
    browser, company, books
):
    page, handled = _open_at(browser, company, "#/reports/reconciliation-report")
    try:
        page.wait_for_function("() => location.hash === '#/reports'")
        settle(page, handled)
        assert not page.evaluate(STATE)["shown"]
    finally:
        page.close()


def test_from_banking_the_report_is_still_a_plain_dialog(browser, company, books):
    """Banking's own Reconciliations list and the end of a reconciliation
    open the report over the page they are on: no address, no Fill window,
    and Back under the overlay, as over any dialog that is not a view."""
    page, handled = _open_at(browser, company, "#/reports")
    try:
        page.evaluate("location.hash = '#/banking'")
        page.wait_for_function("() => location.hash === '#/banking'")
        settle(page, handled)
        here = page.evaluate("location.hash")
        page.evaluate(
            f"async () => {{ await BankingPage.showReconReport({books['reconciliation']}); }}"
        )
        page.wait_for_function(
            f"() => ({TITLE})().startsWith('Reconciliation \\u2014')"
        )
        settle(page, handled)
        plain = page.evaluate(STATE)
        assert plain["hash"] == here and plain["mark"] is None
        assert not plain["allowed"] and not plain["on_top"] and not plain["fill"]
        page.click("#modal-overlay .form-actions button:has-text('Close')")
        page.wait_for_function(
            "() => document.getElementById('modal-overlay').classList.contains('hidden')"
        )
        assert page.evaluate("location.hash") == here
    finally:
        page.close()
