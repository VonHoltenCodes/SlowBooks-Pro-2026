"""A register takes the window's width (#1550), in a real browser. The page
was 1100px wide at most, which is the least a register with a cleared box
and row buttons can be drawn in: where the form controls draw wider (the
Mac app), Post, Edit and Void sat past the table's right edge however wide
the window, reached only by scrolling sideways. A page that marks itself
`data-page-wide` takes the window's room, and the next page is back to the
usual width. The API is stubbed; the page is the real one
(tests/test_browser_ui.py's fixtures).

And at every Text size, beside the sidebar, down to the smallest window the
desktop app opens, a list's row buttons are in view (#1682, table_fit.js):
the columns stand closer, then the row's buttons go under its More, then the
table scrolls sideways under its buttons column. Measured on a bank and a
credit card register and, on the bakery's books, on the other lists."""

import copy

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_register_hide_voided import _row  # noqa: E402
from tests.test_browser_register_quick_add import CHART, REGISTER  # noqa: E402
from tests.test_browser_ui import _open  # noqa: E402
from desktop_launcher import MIN_WINDOW_SIZE  # noqa: E402
from tests import test_browser_text_size as text_size  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
)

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


# ---- Every Text size, beside the sidebar (#1682) ---------------------------

WINDOWS = [MIN_WINDOW_SIZE, (1366, 768)]
HALO = 8  # px the keyboard's ring and halo reach out of a button
ROW_BUTTONS = ["Print Check", "Edit", "Void"]


def _sized(browser, size, window, kind="bank"):
    """The register of `kind` at a text size, in a window of that size."""
    page = _open(browser, *window, "#/")
    reg = _register()
    reg["bank_kind"] = kind
    page.route("**/api/banking/check-register*", lambda r: r.fulfill(json=reg))
    page.route("**/api/accounts*", lambda r: r.fulfill(json=CHART))
    page.evaluate("s => SlowbooksTextSize.apply(s)", int(size))
    page.goto(page.url.split("#")[0] + "#/banking/1")
    page.wait_for_selector("#page-content tr[data-txn]")
    _painted(page)
    return page


def _painted(page):
    """Two frames on: a list is measured before the paint after a change."""
    page.evaluate(
        "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
    )


# Each list with row buttons: every button drawn in its last column, with how
# far it is inside the box and the window, and whether anything lies over it.
IN_VIEW = """() => [...document.querySelectorAll('#page-content .table-container')]
    .filter(c => c.offsetParent && TableFit._buttons(c)).map(c => {
        const edge = Math.min(c.getBoundingClientRect().right, innerWidth);
        const left = c.getBoundingClientRect().left;
        const drawn = [...c.querySelectorAll('tbody tr > :last-child, tfoot tr > :last-child')]
            .flatMap(td => [...td.querySelectorAll('button, a.btn')]).filter(b => b.offsetParent);
        return {
            list: c.id, steps: c.className.replace(/table-container|list-scroll/g, '').trim(),
            width: c.clientWidth, table: c.scrollWidth, buttons: drawn.length,
            room: Math.min(...drawn.map(b => edge - b.getBoundingClientRect().right)),
            cut: drawn.filter(b => b.getBoundingClientRect().right > edge + 0.5
                || b.getBoundingClientRect().left < left - 0.5).map(b => b.textContent),
        };
    })"""


def _opens_whole(page, more):
    """The More's menu, opened, is inside the window with nothing over it;
    its items' names, in order."""
    more.scroll_into_view_if_needed()
    more.click()
    said = more.evaluate("""b => {
        const m = document.getElementById(b.getAttribute('aria-controls'));
        const r = m.getBoundingClientRect();
        const items = RowMore.items(m);
        return { names: items.map(i => i.textContent), hidden: m.hidden,
            inside: r.left >= 0 && r.top >= 0 && r.right <= innerWidth && r.bottom <= innerHeight,
            covered: items.filter(i => { const q = i.getBoundingClientRect();
                return !i.contains(document.elementFromPoint((q.left + q.right) / 2, (q.top + q.bottom) / 2)); }).length };
    }""")
    page.keyboard.press("Escape")
    assert not said["hidden"] and said["inside"] and not said["covered"], said
    return said["names"]


@pytest.mark.parametrize("window", WINDOWS, ids=lambda w: f"{w[0]}x{w[1]}")
@pytest.mark.parametrize("size", text_size.SIZES)
@pytest.mark.parametrize("kind", ["bank", "credit_card"])
def test_the_registers_buttons_are_in_view_at_every_text_size(
    browser, kind, size, window
):
    page = _sized(browser, size, window, kind)
    try:
        assert page.is_visible("#sidebar")
        [fit] = page.evaluate(IN_VIEW)
        print("fit", kind, size, window, fit)
        assert fit["buttons"] >= 4 and not fit["cut"], fit  # Post, and three rows'
        assert fit["room"] >= HALO * int(size) / 100 - 0.5, fit
        row = page.locator("tr[data-txn='72']")
        if "tf-fold" in fit["steps"]:
            assert _opens_whole(page, row.locator(".row-more-btn")) == ROW_BUTTONS
        else:
            cell = row.locator("td").last
            assert cell.locator("button:visible").all_inner_texts() == ROW_BUTTONS
        # a table still wider than its box has its buttons column held
        assert fit["table"] <= fit["width"] + 2 or "tf-pinned" in fit["steps"], fit
        # scrolled to either end, the buttons stay
        page.evaluate(
            """() => { const c = document.querySelector('.reg-table').parentElement;
            c.scrollLeft = c.scrollWidth; }"""
        )
        [end] = page.evaluate(IN_VIEW)
        assert not end["cut"], end
    finally:
        page.close()


def test_at_100_percent_the_register_is_drawn_as_it_was(browser):
    for window in [(1280, 800), (1366, 768), (1700, 900)]:
        page = _sized(browser, "100", window)
        try:
            [fit] = page.evaluate(IN_VIEW)
            assert fit["steps"] == "" and not fit["cut"], fit
            assert page.locator("[data-tf-more]").count() == 0
        finally:
            page.close()


LISTS = [
    "#/journal",
    "#/jobs",
    "#/invoices",
    "#/items",
    "#/bills",
    "#/expenses",
    "#/accounts",
    "#/fixed-assets",
    "#/hr/time-entries",
    "#/hr/benefits",
]


@pytest.mark.parametrize("window", WINDOWS, ids=lambda w: f"{w[0]}x{w[1]}")
@pytest.mark.parametrize("size", text_size.SIZES)
def test_the_other_lists_buttons_are_in_view_at_every_text_size(
    browser, company, size, window
):
    page, handled = text_size._open(browser, company, "#/", size, *window)
    try:
        assert page.is_visible("#sidebar")
        for route in LISTS:
            text_size._go(page, handled, route)
            _painted(page)
            fits = page.evaluate(IN_VIEW)
            assert fits, route
            for fit in fits:
                print("fit", route, size, window, fit)
                assert fit["buttons"] and not fit["cut"], (route, fit)
                assert fit["room"] >= HALO * int(size) / 100 - 0.5, (route, fit)
            more = page.locator("#page-content [data-tf-more] .row-more-btn:visible")
            if more.count():
                assert len(_opens_whole(page, more.last)) > 1, route
        # Job Cost Entries has no row buttons (a row opens on a click): its
        # columns stand closer, and all seven are in view
        text_size._go(page, handled, "#/job-costs")
        _painted(page)
        over = page.evaluate(
            "() => { const c = document.getElementById('jc-list-table');"
            " return c.scrollWidth - c.clientWidth; }"
        )
        assert over <= 2, over
    finally:
        page.close()


FOCUS = """() => { const a = document.activeElement;
    return { said: (a.getAttribute('aria-label') || a.textContent).trim(), id: a.id,
             txn: (a.closest('tr') || { dataset: {} }).dataset.txn || null }; }"""


def test_the_keyboard_reaches_every_button_folded_away(browser):
    page = _sized(browser, "150", MIN_WINDOW_SIZE)
    try:
        opened = "() => { BankingPage.editEntry = id => { window._edited = id; openModal('Edit entry', '<input>'); }; }"
        page.evaluate(opened)
        # Tab goes from the row's cleared box to More, and on to the next row
        page.focus("tr[data-txn='72'] .reg-cleared")
        page.keyboard.press("Tab")
        assert page.evaluate(FOCUS)["said"] == "More"
        page.keyboard.press("Enter")
        assert page.evaluate(FOCUS)["said"] == "Print Check"
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        assert page.evaluate("window._edited") == 72
        # the dialog gives the keyboard back to the row's More
        page.keyboard.press("Escape")
        at = page.evaluate(FOCUS)
        assert (at["said"], at["txn"]) == ("More", "72"), at
        page.keyboard.press("Tab")
        assert page.evaluate(FOCUS)["txn"] == "74"
        # so does a question asked from the menu (#1706)
        page.focus("tr[data-txn='72'] .row-more-btn")
        page.keyboard.press("ArrowUp")
        assert page.evaluate(FOCUS)["said"] == "Void"
        page.keyboard.press("Enter")
        page.wait_for_selector("[role='alertdialog']")
        page.keyboard.press("Escape")
        assert page.locator("[role='alertdialog']").count() == 0
        at = page.evaluate(FOCUS)
        assert (at["said"], at["txn"]) == ("More", "72"), at
        # a double-click on the row still opens it by its Edit
        page.evaluate("window._edited = null")
        page.locator("tr[data-txn='72'] td").first.dblclick()
        assert page.evaluate("window._edited") == 72
        page.keyboard.press("Escape")
        # each box of the entry row is brought clear of the held column
        page.focus("#qe-date")
        seen = []
        for _ in range(12):
            page.keyboard.press("Tab")
            at = page.evaluate(
                """() => { const a = document.activeElement;
                const post = a.closest('td') && !a.closest('td').nextElementSibling;
                const pin = document.querySelector('.reg-table thead th:last-child').getBoundingClientRect().left;
                return { id: a.id, post, over: a.getBoundingClientRect().right - pin }; }"""
            )
            if at["post"]:
                break
            if at["id"] != "qe-date":  # its own segments
                seen.append(at["id"])
                assert at["over"] <= -HALO, at
        assert seen == [
            "qe-payee",
            "qe-memo",
            "qe-ref",
            "qe-category",
            "qe-category-add",
            "qe-out",
            "qe-in",
        ]
        assert at["post"], at
    finally:
        page.close()


def test_the_buttons_come_back_with_the_room_and_the_keyboard_stays(browser):
    page = _sized(browser, "125", (1366, 768))
    try:
        page.focus("tr[data-txn='72'] .row-more-btn")
        page.set_viewport_size({"width": 1900, "height": 900})
        _painted(page)
        [fit] = page.evaluate(IN_VIEW)
        assert fit["steps"] == "" and not fit["cut"], fit
        assert page.evaluate(FOCUS) == {"said": "Print Check", "id": "", "txn": "72"}
        page.set_viewport_size({"width": 1366, "height": 768})
        _painted(page)
        at = page.evaluate(FOCUS)
        assert (at["said"], at["txn"]) == ("More", "72"), at
    finally:
        page.close()


def test_a_read_only_sign_in_is_offered_no_write_under_more(browser):
    page = _sized(browser, "150", (1366, 768))
    try:
        page.evaluate("() => { App.setRole('readonly'); }")
        _painted(page)
        assert page.evaluate("App.isLocked()")
        row = page.locator("tr[data-txn='72']")
        assert _opens_whole(page, row.locator(".row-more-btn")) == ["Print Check"]
        assert not page.locator("tr[data-txn='74'] .row-more-btn").is_visible()
    finally:
        page.close()


def test_nothing_printed_moves(browser):
    page = _sized(browser, "150", MIN_WINDOW_SIZE)
    try:
        assert page.locator("[data-tf-more]").count() == 2
        page.emulate_media(media="print")
        # laid out for paper with every step taken, and with none
        folded, plain = page.evaluate("""() => {
            const table = document.querySelector('.reg-table'), box = table.parentElement;
            const cells = () => JSON.stringify([...table.querySelectorAll('th, td')].map(c => {
                const r = c.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }));
            box.classList.add(...TableFit.STEPS);
            const folded = cells();
            box.classList.remove(...TableFit.STEPS);
            document.querySelectorAll('[data-tf-more]').forEach(m => m.remove());
            return [folded, cells()]; }""")
        assert folded == plain and len(plain) > 100
    finally:
        page.close()
