"""More on a row that opens on a click opens its menu, not the row (#1819),
in a real browser.

A list too narrow for its row buttons folds them under More (#1682,
table_fit.js). On Jobs, Customers and Vendors a row opens on a single click,
by a call written on the row itself, and that call ran before the menu's
listener on the document could: in the smallest window a click, Enter or
Space on a job's More went to the job's page. The buttons More stands in for
keep their click from the row, and now More and its menu do too.

And an open menu is in the window's top layer where the browser has one, so
nothing it sits in can clip it: on macOS a menu opened upward from a held
buttons column was cut off at the list's box.

And the held column's heading is over the headings that scroll under it: it
lay under them, so "Actions" read "…ONS", or another column's heading showed
in its place.

On the bakery's books, in the smallest window the desktop app opens."""

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from desktop_launcher import MIN_WINDOW_SIZE  # noqa: E402
from tests import test_browser_text_size as text_size  # noqa: E402
from tests.test_browser_register_width import _painted  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
)

# where the page is, whether a dialog is up, and the open menu's items
STATE = """() => {
    const o = RowMore.current();
    return { hash: location.hash,
        dialog: !document.getElementById('modal-overlay').classList.contains('hidden'),
        open: o ? RowMore.items(o.menu).map(i => i.textContent.trim()) : null,
        lifted: o ? (typeof o.menu.showPopover !== 'function' || o.menu.matches(':popover-open')) : null,
        focus: (document.activeElement.textContent || '').trim() };
}"""


def _state(page):
    _painted(page)
    return page.evaluate(STATE)


def _folded_more(page):
    return page.locator(
        "#page-content tbody tr[onclick] [data-tf-more] .row-more-btn:visible"
    )


# Jobs folds at every text size here; Customers and Vendors at the largest
CASES = [
    ("#/jobs", "100"),
    ("#/jobs", "150"),
    ("#/customers", "150"),
    ("#/vendors", "150"),
]


@pytest.mark.parametrize("route,size", CASES)
def test_more_opens_its_menu_and_never_the_row(browser, company, route, size):
    page, handled = text_size._open(browser, company, "#/", size, *MIN_WINDOW_SIZE)
    try:
        text_size._go(page, handled, route)
        _painted(page)
        more = _folded_more(page)
        assert more.count(), f"{route} is not folded at {size}%"
        more = more.first
        more.scroll_into_view_if_needed()
        row = more.locator("xpath=ancestor::tr[1]")

        # the mouse
        more.click()
        at = _state(page)
        assert at["hash"] == route and not at["dialog"], at
        assert at["open"] and len(at["open"]) > 1 and at["lifted"], at
        assert at["focus"] == at["open"][0], at
        # a click on the menu's own edge is not the row's either
        edge = page.evaluate(
            "() => { const r = RowMore.current().menu.getBoundingClientRect();"
            " return [r.left + r.width / 2, r.top + 1]; }"
        )
        page.mouse.click(*edge)
        at = _state(page)
        assert at["hash"] == route and not at["dialog"] and at["open"], at
        # the button again closes it, the keyboard back on More
        more.click()
        at = _state(page)
        assert at["open"] is None and at["focus"] == "More", at
        assert at["hash"] == route and not at["dialog"], at

        # the keyboard: Enter and Space, as the down arrow always did
        for key in ("Enter", "Space", "ArrowDown"):
            more.focus()
            page.keyboard.press(key)
            at = _state(page)
            assert at["hash"] == route and not at["dialog"], (key, at)
            assert at["open"] and at["focus"] == at["open"][0], (key, at)
            page.keyboard.press("Escape")
            at = _state(page)
            assert at["open"] is None and at["focus"] == "More", (key, at)

        # closed, the menu is out of the top layer and hidden
        shut = more.evaluate(
            "b => { const m = document.getElementById(b.getAttribute('aria-controls'));"
            " return [m.hidden, m.hasAttribute('popover')]; }"
        )
        assert shut == [True, False], shut

        # an item does what its button does (Edit: the form), and the row
        # is not opened under it
        more.click()
        page.locator(".row-more-item:visible", has_text="Edit").first.click()
        page.wait_for_selector("#modal-overlay:not(.hidden) #modal form")
        at = _state(page)
        assert at["hash"] == route and at["open"] is None, at
        page.keyboard.press("Escape")
        page.wait_for_selector("#modal-overlay.hidden", state="attached")

        # and the row still opens on a click on its words. A job's row goes
        # to its page at once; a customer's or a vendor's reads the record
        # first and then puts up its dialog, so wait for either to happen
        # rather than for a number of frames.
        row.locator("td").first.click()
        page.wait_for_function(
            "route => location.hash !== route"
            " || !document.getElementById('modal-overlay').classList.contains('hidden')",
            arg=route,
        )
        at = _state(page)
        assert at["hash"] != route or at["dialog"], at
    finally:
        page.close()


@pytest.mark.parametrize("size", ["100", "150"])
def test_the_held_heading_is_whole(browser, company, size):
    page, handled = text_size._open(browser, company, "#/", size, *MIN_WINDOW_SIZE)
    try:
        text_size._go(page, handled, "#/jobs")
        _painted(page)
        seen = page.evaluate("""() => {
            const box = document.querySelector('#page-content .table-container');
            const th = box.querySelector('thead th:last-child');
            const r = th.getBoundingClientRect();
            const at = (x) => document.elementFromPoint(x, (r.top + r.bottom) / 2);
            return { pinned: box.classList.contains('tf-pinned'), said: th.textContent,
                edge: box.getBoundingClientRect().right - r.right,
                left: at(r.left + 2) === th, middle: at((r.left + r.right) / 2) === th,
                right: at(r.right - 2) === th }; }""")
        assert seen["pinned"] and seen["said"] == "Actions", seen
        assert seen["left"] and seen["middle"] and seen["right"], seen
        assert abs(seen["edge"]) <= 2, seen
    finally:
        page.close()
