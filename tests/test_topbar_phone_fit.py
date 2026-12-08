"""The top bar fits a phone-width window, in playwright's Chromium on the
bakery's books of tests/test_theme_contrast.py.

On a phone (393px wide) the bar was about 30px wider than the window: the
company name held a 110px minimum and the search box an 84px one, and
topbar_fit.js never folds Sign Out, Back or the search box, so with a
sign-in name Sign Out sat partly off the right edge and the page scrolled
sideways (a phone's browser then zooms the page out to fit it). At 700px
and under the company name and the search box now give way, and every
control in the bar is wholly inside the window.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_text_size import (  # noqa: E402,F401  (the helpers)
    LONG_COMPANY,
    LONG_NAME,
    _check_bar,
    _open,
    browser_fixture,
    company_fixture,
)


@pytest.mark.parametrize("width", [360, 393, 430, 600])
def test_the_top_bar_fits_a_phone_width_window(browser, company, books, width):
    page, handled = _open(
        browser, company, "#/", "100", width=width, height=800, user=LONG_NAME
    )
    try:
        page.evaluate(
            "(n) => { document.getElementById('topbar-company').textContent = n; }",
            LONG_COMPANY,
        )
        page.wait_for_function("() => !!document.getElementById('user-chip')")
        page.evaluate("() => new Promise((done) => requestAnimationFrame(done))")
        _check_bar(page, ("phone", width))
        # with the Hide sidebar control in the bar, which a phone has too
        assert page.locator("#sidebar-toggle").is_visible()
    finally:
        page.close()
