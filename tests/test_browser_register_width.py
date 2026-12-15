"""A register takes the window's width (#1550), in a real browser. The page
was 1100px wide at most, which is the least a register with a cleared box
and row buttons can be drawn in: where the form controls draw wider (the
Mac app), Post, Edit and Void sat past the table's right edge however wide
the window, reached only by scrolling sideways. A page that marks itself
`data-page-wide` takes the window's room, and the next page is back to the
usual width. The API is stubbed; the page is the real one
(tests/test_browser_ui.py's fixtures)."""

import copy

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_register_hide_voided import _row  # noqa: E402
from tests.test_browser_register_quick_add import CHART, REGISTER  # noqa: E402
from tests.test_browser_ui import _open  # noqa: E402
from tests.test_theme_contrast import browser_fixture  # noqa: E402,F401  (the fixture)

LONG = "Transfer: Operating Checking to Company Visa, automatic payment"


def _register():
    reg = copy.deepcopy(REGISTER)
    reg["entries"] = [
        _row(71, 105836.72, 28000, reconciliation_id=4, cleared=True),
        _row(
            72,
            77836.72,
            -28000,
            reference="1042",
            payee=LONG,
            description=LONG,
            editable=True,
            printable=True,
        ),
        _row(
            74,
            75036.72,
            -2800,
            reference="1043",
            cleared=True,
            payee=LONG,
            editable=True,
        ),
    ]
    return reg


def _page(browser, width):
    page = _open(browser, width, 900, "#/")
    reg = _register()
    page.route("**/api/banking/check-register*", lambda r: r.fulfill(json=reg))
    page.route("**/api/accounts*", lambda r: r.fulfill(json=CHART))
    page.goto(page.url.split("#")[0] + "#/banking/1")
    page.wait_for_selector("#page-content tr[data-txn]")
    return page


FIT = """() => {
    const box = document.querySelector('#page-content .table-container');
    const edge = box.getBoundingClientRect().right;
    const buttons = [...box.querySelectorAll('tr td:last-child button')]
        .filter(b => b.offsetParent !== null);
    return { buttons: buttons.length,
             past: buttons.filter(b => b.getBoundingClientRect().right > edge + 0.5).length,
             scrolls: box.scrollWidth > box.clientWidth + 1,
             page: document.getElementById('page-content').getBoundingClientRect().width };
}"""


def test_row_buttons_are_in_view_in_a_wide_window(browser):
    page = _page(browser, 1700)
    try:
        fit = page.evaluate(FIT)
        assert fit["buttons"] >= 6, fit  # Post; Print Check, Edit and Void on a row
        assert fit["past"] == 0 and not fit["scrolls"], fit
        assert fit["page"] > 1100, fit
    finally:
        page.close()


def test_the_next_page_is_back_to_the_usual_width(browser):
    page = _page(browser, 1700)
    try:
        page.goto(page.url.split("#")[0] + "#/customers")
        page.wait_for_function(
            "() => !document.querySelector('#page-content [data-page-wide]')"
        )
        width = page.evaluate(
            "() => document.getElementById('page-content').getBoundingClientRect().width"
        )
        assert width <= 1100, width
    finally:
        page.close()
