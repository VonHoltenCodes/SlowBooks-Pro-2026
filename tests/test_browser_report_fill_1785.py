"""A report's window fills the app window when asked (#1785), in playwright's
Chromium on the bakery's books (tests/bakery_books.py).

A report opens in a dialog 700px wide at most, which on a laptop is a small
window in the middle of the screen. Fill window, on the report, makes it as
large as the window allows; Smaller window puts it back. The choice is kept
on this computer, so the next report opens the same way, and a form opened
after a filled report is its usual size.

Skipped where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import PL_URL, _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

# The dialog and its buttons, in the window's own pixels.
BOX = """() => {
    const r = (el) => { const b = el.getBoundingClientRect();
        return { left: b.left, right: b.right, top: b.top, bottom: b.bottom, width: b.width }; };
    const modal = document.getElementById('modal');
    return { modal: r(modal), fill: r(document.getElementById('report-fill-btn')),
        close: r([...modal.querySelectorAll('.form-actions button')].pop()),
        filled: modal.classList.contains('modal--fill'),
        label: document.getElementById('report-fill-btn').textContent.trim(),
        kept: localStorage.getItem('slowbooks.reports.fill'),
        back: r(document.getElementById('back-btn')),
        focus: document.activeElement && document.activeElement.id,
        window: { width: document.documentElement.clientWidth, height: document.documentElement.clientHeight } }; }"""


def _open_pl(browser, company):
    page, handled = _open_at(browser, company, PL_URL)
    page.wait_for_selector("#report-content table")
    settle(page, handled)
    return page, handled


def _in_the_window(box, name):
    b, w = box[name], box["window"]
    return b["left"] >= 0 and b["right"] <= w["width"] and b["bottom"] <= w["height"]


def _back_is_clear(box):
    # The bar's Back stands above a report's overlay (it is wanted there):
    # the report must begin below it, or Back covers the report's title.
    assert box["back"]["width"] > 0, "the bar's Back is not drawn"
    return box["back"]["bottom"] <= box["modal"]["top"]


def test_fill_window_makes_the_report_as_wide_as_the_window(browser, company, books):
    page, handled = _open_pl(browser, company)
    try:
        small = page.evaluate(BOX)
        assert small["label"] == "Fill window" and not small["filled"]
        assert small["modal"]["width"] <= 704 and small["kept"] is None
        page.click("#report-fill-btn")
        settle(page, handled)
        big = page.evaluate(BOX)
        assert big["label"] == "Smaller window" and big["filled"]
        # 6px of the page shows on each side; it starts below the bar, as
        # every dialog does, so the bar's Back is clear of its title
        assert abs(big["modal"]["width"] - (big["window"]["width"] - 12)) <= 1
        assert abs(big["modal"]["top"] - 40) <= 1
        assert _back_is_clear(big)
        assert big["kept"] == "1"
        # the button is still where the keyboard is, and still in the window
        assert big["focus"] == "report-fill-btn"
        assert _in_the_window(big, "fill") and _in_the_window(big, "close")
        # the report itself was not run again or redrawn for it
        assert page.locator("#report-content table").count() >= 1
    finally:
        page.close()


def test_the_choice_is_kept_and_smaller_window_puts_it_back(browser, company, books):
    page, handled = _open_pl(browser, company)
    try:
        page.click("#report-fill-btn")
        page.evaluate("() => closeModal()")
        settle(page, handled)
        # closed: the dialog is its usual size for whatever opens next
        assert not page.evaluate(
            "() => document.getElementById('modal').classList.contains('modal--fill')"
            " || document.getElementById('modal-overlay').classList.contains('modal-overlay--fill')"
        )
        page.evaluate("(h) => { location.hash = h; }", PL_URL)
        page.wait_for_selector("#report-content table")
        settle(page, handled)
        again = page.evaluate(BOX)
        assert again["filled"] and again["label"] == "Smaller window"
        assert abs(again["modal"]["width"] - (again["window"]["width"] - 12)) <= 1
        page.click("#report-fill-btn")
        settle(page, handled)
        back = page.evaluate(BOX)
        assert not back["filled"] and back["label"] == "Fill window"
        assert back["modal"]["width"] <= 704 and back["kept"] is None
        assert abs(back["modal"]["top"] - 40) <= 1
    finally:
        page.close()


@pytest.mark.parametrize("size", ["125", "150"])
def test_a_filled_report_keeps_its_buttons_in_the_window_at_a_larger_text_size(
    browser, company, books, size
):
    page, handled = _open_pl(browser, company)
    try:
        page.evaluate("(s) => SlowbooksTextSize.apply(s)", size)
        page.click("#report-fill-btn")
        settle(page, handled)
        big = page.evaluate(BOX)
        assert big["filled"]
        assert big["modal"]["left"] >= 0
        assert big["modal"]["right"] <= big["window"]["width"] + 1
        assert big["modal"]["bottom"] <= big["window"]["height"] + 1
        assert _in_the_window(big, "fill") and _in_the_window(big, "close")
        assert _back_is_clear(big)
    finally:
        page.evaluate("() => SlowbooksTextSize.apply('100')")
        page.close()


# The reports that draw their own dialog, outside the shared shell (2.33.4
# gate, W1-2): they had only Close, so "every report" was not true of them.
OWN_DIALOGS = [
    "1099-summary",
    "past-customers",
    "fixed-asset-reconciliation",
    "reconciliation-reports",
    "giving-statements",
]


@pytest.mark.parametrize("view", OWN_DIALOGS)
def test_a_report_with_its_own_dialog_has_fill_window_too(
    browser, company, books, view
):
    page, handled = _open_at(browser, company, f"#/reports/{view}")
    try:
        page.wait_for_selector("#report-fill-btn")
        settle(page, handled)
        small = page.evaluate(BOX)
        assert small["label"] == "Fill window" and not small["filled"]
        page.click("#report-fill-btn")
        settle(page, handled)
        big = page.evaluate(BOX)
        assert big["label"] == "Smaller window" and big["filled"]
        assert abs(big["modal"]["width"] - (big["window"]["width"] - 12)) <= 1
        assert _back_is_clear(big)
        assert _in_the_window(big, "fill") and _in_the_window(big, "close")
        page.click("#report-fill-btn")
        settle(page, handled)
        back = page.evaluate(BOX)
        assert not back["filled"] and back["kept"] is None
        assert abs(back["modal"]["width"] - small["modal"]["width"]) <= 1
    finally:
        page.evaluate(
            "() => { try { localStorage.removeItem('slowbooks.reports.fill'); } catch (e) {} }"
        )
        page.close()
