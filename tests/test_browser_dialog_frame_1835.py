"""A dialog is moved, resized, made as large as the window and put back
(#1835), in playwright's Chromium on the bakery's books
(tests/bakery_books.py).

Every form, document and report opens in one shell, which sat in the middle
of the window at a fixed width. Its title bar moves it now, its edges and
corners resize it, a button (or a double-click on the title bar) fills the
window, and the move button does all of it from the keyboard. The
arithmetic is tests/js/dialog_frame_1835.test.cjs.

Skipped where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_attachment_preview_1565 import DRAWN, _attach  # noqa: E402
from tests.test_browser_report_views import PL_URL  # noqa: E402
from tests.test_browser_text_size import _open  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

# Where things are, in the window's own pixels.
STATE = """() => {
    const r = (el) => { const b = el.getBoundingClientRect();
        return { left: b.left, top: b.top, right: b.right, bottom: b.bottom,
                 width: b.width, height: b.height, shown: el.checkVisibility() }; };
    const id = (i) => document.getElementById(i), modal = id('modal');
    return { modal: r(modal), head: r(modal.querySelector('.modal-header')),
        close: r(id('modal-close-btn')), fill: r(id('modal-fill-btn')), move: r(id('modal-move-btn')),
        label: id('modal-fill-btn').getAttribute('aria-label'),
        filled: modal.classList.contains('modal--fill'),
        style: modal.getAttribute('style') || '',
        open: !id('modal-overlay').classList.contains('hidden'),
        focus: document.activeElement.id || document.activeElement.tagName,
        width: innerWidth, height: innerHeight }; }"""


def _at(page):
    return page.evaluate(STATE)


def _box(state, part="modal"):
    b = state[part]
    return tuple(round(b[k], 1) for k in ("left", "top", "width", "height"))


def _near(got, want, slack=1.0):
    assert all(abs(g - w) <= slack for g, w in zip(got, want)), (got, want)


def _call(page, handled, call, ready):
    page.evaluate(f"async () => {{ await {call}; }}")
    page.wait_for_selector(ready)
    settle(page, handled)
    page.evaluate("() => new Promise((done) => setTimeout(done, 0))")


def _invoice(browser, company, size="100", **window):
    page, handled = _open(browser, company, "#/invoices", size, **window)
    _call(page, handled, "InvoicesPage.showForm()", "#inv-lines tr")
    return page, handled


def _customer(browser, company, size="100", **window):
    """The customer form: 700px, and shorter than the invoice's."""
    page, handled = _open(browser, company, "#/customers", size, **window)
    _call(page, handled, "CustomersPage.showForm()", "#modal-body form")
    return page, handled


def _drag(page, start, by, up=True):
    x, y = start
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + by[0] / 2, y + by[1] / 2)
    page.mouse.move(x + by[0], y + by[1])
    if up:
        page.mouse.up()
    page.evaluate("() => new Promise((done) => requestAnimationFrame(() => done()))")


def _title(state):
    """A point of the title bar with nothing on it but the title."""
    h = state["head"]
    return h["left"] + 60, h["top"] + h["height"] / 2


def _corner(state, down=0.0):
    return state["modal"]["right"] + 3, state["modal"]["bottom"] + 3


# ── The pointer ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("size", ["100", "125", "150"])
def test_the_title_bar_moves_the_dialog_with_the_pointer(browser, company, books, size):
    page, _ = _customer(browser, company, size)
    try:
        page.fill("#modal-body input[type=text], #modal-body input", "Half typed")
        was = _at(page)
        assert was["modal"]["top"] == pytest.approx(40 * int(size) / 100, abs=1)
        _drag(page, _title(was), (-150, 90))
        now = _at(page)
        l, t, w, h = _box(was)
        _near(_box(now), (l - 150, t + 90, w, h))
        # the caret stays in the field
        assert now["focus"] == was["focus"] and now["focus"] != "modal"
        assert page.evaluate("() => String(getSelection())") == ""
        # and on from there, not from where it began
        _drag(page, _title(now), (40, -30))
        _near(_box(_at(page)), (l - 110, t + 60, w, h))
    finally:
        page.close()


@pytest.mark.parametrize("size", ["100", "150"])
def test_the_title_bar_cannot_be_lost(browser, company, books, size):
    page, _ = _customer(browser, company, size)
    k = int(size) / 100
    try:
        for by in ((-3000, 0), (3000, 0), (0, 3000), (0, -3000)):
            _drag(page, _title(_at(page)), (0, 0))
            s = _at(page)
            # from a place on the title bar that is in the window
            x = max(s["head"]["left"], 0) + 25 * k
            _drag(page, (x, s["head"]["top"] + s["head"]["height"] / 2), by)
            s = _at(page)
            head = s["head"]
            assert head["top"] >= -1 and head["bottom"] <= s["height"] + 2 * k + 1, s
            box = s["modal"]
            seen = min(box["right"], s["width"]) - max(box["left"], 0)
            assert seen >= 119 * k, (by, s)
    finally:
        page.close()


def test_a_press_on_a_button_of_the_title_bar_is_not_a_drag(browser, company, books):
    page, _ = _customer(browser, company)
    try:
        was = _at(page)
        x = was["close"]["left"] + was["close"]["width"] / 2
        y = was["close"]["top"] + was["close"]["height"] / 2
        _drag(page, (x, y), (-200, 120))
        now = _at(page)
        assert now["open"] and _box(now) == _box(was)
        page.click("#modal-close-btn")
        assert not _at(page)["open"]
    finally:
        page.close()


@pytest.mark.parametrize("size", ["100", "125", "150"])
def test_a_corner_and_an_edge_resize_it(browser, company, books, size):
    page, _ = _customer(browser, company, size, width=1500, height=980)
    try:
        # shorter first, so there is room to grow from the top left corner
        s = _at(page)
        l, t, w, h = _box(s)
        _drag(page, (s["modal"]["right"] + 3, s["modal"]["bottom"] + 3), (60, -120))
        s = _at(page)
        _near(_box(s), (l, t, w + 60, h - 120))
        assert page.evaluate("() => String(getSelection())") == ""
        # Save is still in view, held at the foot of what scrolls
        foot = page.evaluate("""() => {
                const b = document.querySelector('#modal-body button[type=submit]').getBoundingClientRect();
                return [b.top, b.bottom]; }""")
        assert foot[0] > s["head"]["bottom"] and foot[1] <= s["modal"]["bottom"]
        # the left edge alone: the right one stays
        _drag(page, (s["modal"]["left"] - 3, s["modal"]["top"] + 150), (45, 70))
        _near(_box(_at(page)), (l + 45, t, w + 15, h - 120))
        s = _at(page)
        assert page.evaluate("() => getComputedStyle(document.body).cursor") == "auto"
        page.mouse.move(s["modal"]["right"] + 3, s["modal"]["top"] + 150)
        assert (
            page.evaluate(
                "() => getComputedStyle(document.getElementById('modal-overlay')).cursor"
            )
            == "ew-resize"
        )
    finally:
        page.close()


def test_a_resize_stops_at_the_minimum_and_at_the_window(browser, company, books):
    page, _ = _customer(browser, company)
    try:
        s = _at(page)
        left, top = s["modal"]["left"], s["modal"]["top"]
        _drag(page, _corner(s), (3000, 3000))
        s = _at(page)
        _near(_box(s), (left, top, s["width"] - left, s["height"] - top))
        # at the window's own corner only the border is left to take hold of
        _drag(page, (s["width"] - 1, s["height"] - 1), (-3000, -3000))
        _near(_box(_at(page)), (left, top, 360, 180))
    finally:
        page.close()


def test_escape_in_a_drag_puts_it_back_and_keeps_the_form(browser, company, books):
    page, _ = _customer(browser, company)
    try:
        was = _at(page)
        _drag(page, _title(was), (100, 100), up=False)
        assert _box(_at(page)) != _box(was)
        page.keyboard.press("Escape")
        assert _at(page)["open"] and _box(_at(page)) == _box(was)
        page.mouse.move(400, 400)
        assert _box(_at(page)) == _box(was)  # let go
        page.mouse.up()
        page.keyboard.press("Escape")
        assert not _at(page)["open"]
    finally:
        page.close()


def test_an_open_list_follows_the_dialog(browser, company, books):
    page, _ = _invoice(browser, company, "125", width=1500, height=980)
    try:
        page.locator("#invoice-form .cbx-input").first.click()
        page.wait_for_selector(".cbx-popup:not([hidden])")
        # narrower, so there is somewhere to go
        gap = """() => { const b = document.querySelector('#invoice-form .cbx-input').getBoundingClientRect();
            const p = document.querySelector('.cbx-popup').getBoundingClientRect();
            return [p.left - b.left, p.top - b.bottom]; }"""
        was = page.evaluate(gap)
        _drag(page, _title(_at(page)), (30, 60))
        _near(page.evaluate(gap), was, 2)
    finally:
        page.close()


# ── Filling the window ────────────────────────────────────────────────────


def test_fill_and_put_back_keep_the_size_and_place(browser, company, books):
    page, _ = _customer(browser, company)
    try:
        s = _at(page)
        assert s["label"] == "Fill window" and s["fill"]["shown"]
        _drag(page, _corner(s), (80, -60))
        _drag(page, _title(_at(page)), (-90, 50))
        placed = _box(_at(page))
        page.focus("#modal-fill-btn")
        page.keyboard.press("Enter")
        big = _at(page)
        assert big["filled"] and big["label"] == "Smaller window"
        _near(_box(big), (6, 40, big["width"] - 12, big["height"] - 46))
        assert big["focus"] == "modal-fill-btn"
        # filled, it is neither moved nor resized
        assert not big["move"]["shown"]
        _drag(page, _title(big), (0, 100))
        assert _box(_at(page)) == _box(big)
        page.click("#modal-fill-btn")
        back = _at(page)
        assert not back["filled"] and back["label"] == "Fill window"
        assert _box(back) == placed
    finally:
        page.close()


def test_a_double_click_on_the_title_bar_fills_and_puts_back(browser, company, books):
    page, _ = _customer(browser, company)
    try:
        was = _at(page)
        page.focus("#modal-move-btn")
        page.mouse.dblclick(*_title(was))
        big = _at(page)
        assert big["filled"]
        # the move button went away with the focus on it: the next one has it
        assert big["focus"] == "modal-fill-btn"
        assert page.evaluate("() => String(getSelection())") == ""
        page.mouse.dblclick(*_title(big))
        assert not _at(page)["filled"] and _box(_at(page)) == _box(was)
        # on a button of the bar it is two presses of the button
        page.dblclick("#modal-fill-btn")
        assert not _at(page)["filled"]
    finally:
        page.close()


def test_a_report_has_one_fill_whichever_button_is_used(browser, company, books):
    page, handled = _open(browser, company, PL_URL, "100")
    kept = "() => localStorage.getItem('slowbooks.reports.fill')"
    words = "() => document.getElementById('report-fill-btn').textContent.trim()"
    try:
        page.wait_for_selector("#report-content table")
        settle(page, handled)
        small = _at(page)
        page.click("#modal-fill-btn")
        assert _at(page)["filled"] and page.evaluate(kept) == "1"
        assert page.evaluate(words) == _at(page)["label"] == "Smaller window"
        page.click("#report-fill-btn")
        now = _at(page)
        assert not now["filled"] and page.evaluate(kept) is None
        assert page.evaluate(words) == now["label"] == "Fill window"
        assert _box(now) == _box(small)
        # moved, filled from the report's button, put back where it was
        _drag(page, _title(now), (120, 30))
        placed = _box(_at(page))
        page.click("#report-fill-btn")
        assert _at(page)["filled"]
        page.mouse.dblclick(*_title(_at(page)))
        assert _box(_at(page)) == placed and page.evaluate(kept) is None
        # a form after a filled report opens at its usual size
        page.click("#modal-fill-btn")
        page.evaluate("() => closeModal()")
        _call(page, handled, "CustomersPage.showForm()", "#modal-body form")
        s = _at(page)
        assert not s["filled"] and s["label"] == "Fill window"
        assert page.evaluate(kept) == "1"
        # and a form filled is no choice about reports
        page.evaluate("() => localStorage.removeItem('slowbooks.reports.fill')")
        page.click("#modal-fill-btn")
        assert _at(page)["filled"] and page.evaluate(kept) is None
    finally:
        page.close()


def test_a_report_moved_over_the_bar_is_not_under_back(browser, company, books):
    """A report leaves the bar's Back above its overlay; moved up over the
    bar, the report is what is on top."""
    page, handled = _open(browser, company, "#/reports", "100")
    top = """() => { const r = document.getElementById('back-btn').getBoundingClientRect();
        const at = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
        return at.id === 'back-btn' ? 'back' : at.closest('#modal') ? 'report' : at.id; }"""
    try:
        page.evaluate(f"location.hash = '{PL_URL}'")
        page.wait_for_selector("#report-content table")
        settle(page, handled)
        assert page.evaluate(top) == "back"
        _drag(page, _title(_at(page)), (-3000, -3000))
        s = _at(page)
        _drag(page, (20, s["head"]["top"] + 12), (500, 0))
        assert _at(page)["modal"]["top"] == 0
        assert page.evaluate(top) == "report"
        page.focus("#modal-move-btn")
        page.keyboard.press("Home")
        assert page.evaluate(top) == "back"
    finally:
        page.close()


# ── The keyboard ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("size", ["100", "150"])
def test_the_move_button_moves_resizes_and_puts_back(browser, company, books, size):
    page, _ = _customer(browser, company, size, width=1500, height=980)
    step = 20 * int(size) / 100
    try:
        usual = _box(_at(page))
        l, t, w, h = usual
        page.focus("#modal-move-btn")
        for key in ("ArrowLeft", "ArrowLeft", "ArrowDown", "ArrowRight", "ArrowUp"):
            page.keyboard.press(key)
        _near(_box(_at(page)), (l - step, t, w, h))
        page.keyboard.press("Shift+ArrowRight")
        page.keyboard.press("Shift+ArrowUp")
        _near(_box(_at(page)), (l - step, t, w + step, h - step))
        page.keyboard.press("Shift+ArrowLeft")
        page.keyboard.press("Shift+ArrowDown")
        _near(_box(_at(page)), (l - step, t, w, h))
        assert _at(page)["focus"] == "modal-move-btn"
        page.keyboard.press("Home")
        assert _box(_at(page)) == usual and _at(page)["focus"] == "modal-move-btn"
        # Enter on it, and an arrow with another key held, do nothing
        for key in ("Enter", "Space", "Alt+ArrowDown", "Control+ArrowDown"):
            page.keyboard.press(key)
        assert _box(_at(page)) == usual and _at(page)["open"]
        # as far as it goes, the title bar is still in reach
        for _ in range(100):
            page.keyboard.press("ArrowDown")
        s = _at(page)
        assert s["head"]["bottom"] <= s["height"] + 4
        page.keyboard.press("Escape")
        assert not _at(page)["open"]
    finally:
        page.close()


def test_the_arrow_keys_in_a_field_are_the_fields(browser, company, books):
    page, _ = _customer(browser, company)
    try:
        was = _box(_at(page))
        field = page.locator("#modal-body input:visible").first
        field.fill("Harbor")
        for key in ("ArrowLeft", "Shift+ArrowLeft", "Home", "ArrowDown"):
            page.keyboard.press(key)
        assert _box(_at(page)) == was
    finally:
        page.close()


def test_tab_reaches_the_two_buttons_and_stays_in_the_dialog(browser, company, books):
    page, _ = _customer(browser, company)
    try:
        page.evaluate("() => document.getElementById('modal').focus()")
        seen = []
        for _ in range(4):
            page.keyboard.press("Tab")
            seen.append(_at(page)["focus"])
        # Close first, as it always was
        assert seen[:3] == ["modal-close-btn", "modal-fill-btn", "modal-move-btn"]
        assert page.evaluate(
            "() => document.getElementById('modal-body').contains(document.activeElement)"
        )
        for back in reversed(seen[:3]):
            page.keyboard.press("Shift+Tab")
            assert _at(page)["focus"] == back
        page.keyboard.press("Shift+Tab")  # round to the last
        assert page.evaluate(
            "() => document.activeElement === _tabStops(document.getElementById('modal'), null).pop()"
        )
        # each has a name and says what it does
        for sel, name in (
            ("#modal-fill-btn", "Fill window"),
            ("#modal-move-btn", "Move or resize this window with the arrow keys"),
        ):
            assert page.get_attribute(sel, "aria-label") == name
            assert page.get_attribute(sel, "title")
    finally:
        page.close()


# ── Opened again, replaced, and beside other things ───────────────────────


def test_the_next_dialog_opens_at_its_usual_size_and_place(browser, company, books):
    page, handled = _customer(browser, company)
    form = "CustomersPage.showForm()", "#modal-body form"
    try:
        usual = _box(_at(page))

        def disturb():
            _drag(page, _corner(_at(page)), (70, -90))
            _drag(page, _title(_at(page)), (60, 80))
            assert _box(_at(page)) != usual

        disturb()
        page.click("#modal-close-btn")
        _call(page, handled, *form)
        assert _box(_at(page)) == usual and _at(page)["style"] == ""
        # a dialog drawn over an open one
        disturb()
        _call(page, handled, *form)
        assert _box(_at(page)) == usual
        page.click("#modal-fill-btn")
        _call(page, handled, *form)
        assert _box(_at(page)) == usual and not _at(page)["filled"]
        # a question over a moved dialog leaves it where it is
        disturb()
        placed = _box(_at(page))
        page.evaluate("() => { askConfirm('Void this?'); }")
        page.keyboard.press("Escape")
        assert _at(page)["open"] and _box(_at(page)) == placed
    finally:
        page.close()


def test_a_dialog_beside_a_preview_is_docked_and_goes_back_after(
    browser, company, books
):
    page, handled = _open(browser, company, "#/bills", "100", width=1500, height=980)
    sides = """() => { const p = document.querySelector('.file-preview').getBoundingClientRect();
        return [document.getElementById('modal').getBoundingClientRect().right, p.left, p.right, p.top, p.bottom]; }"""
    try:
        _attach(company, "bill", books["bill"], "Receipt.png")
        _call(page, handled, f"BillsPage.view({books['bill']})", "[data-preview-file]")
        _drag(page, _title(_at(page)), (300, 60))
        placed = _box(_at(page))
        page.click("[data-preview-file]")
        page.wait_for_function(DRAWN)

        def docked():
            right, left, end, top, bottom = page.evaluate(sides)
            assert right <= left + 1, "the dialog is under the preview"
            assert (end, top, bottom) == (1500, 0, 980)

        docked()
        s = _at(page)
        assert s["modal"]["left"] >= 0 and not s["move"]["shown"]
        # not moved or resized while the two are side by side
        _drag(page, _title(s), (200, 100))
        assert _box(_at(page)) == _box(s)
        # filled, it takes the room left of the preview
        page.click("#modal-fill-btn")
        docked()
        assert _at(page)["modal"]["width"] > s["modal"]["width"]
        page.click("#modal-fill-btn")
        docked()
        page.locator(".file-preview button").focus()
        page.keyboard.press("Escape")
        assert _at(page)["open"] and _box(_at(page)) == placed
        # filled first, and then the preview
        page.click("#modal-fill-btn")
        page.click("[data-preview-file]")
        page.wait_for_function(DRAWN)
        docked()
    finally:
        page.close()


def test_a_small_window_leaves_the_dialog_as_it_was(browser, company, books):
    """900x600 is the smallest the desktop window goes; at 150% that is a
    600px page, with nowhere to move a dialog to."""
    page, _ = _customer(browser, company, "150", width=900, height=600)
    try:
        s = _at(page)
        assert not s["fill"]["shown"] and not s["move"]["shown"]
        _drag(page, _title(s), (60, 60))
        _drag(page, _corner(s), (-60, -60))
        page.mouse.dblclick(*_title(s))
        assert _box(_at(page)) == _box(s) and not _at(page)["filled"]
        page.evaluate("() => SlowbooksTextSize.apply('100')")
        page.wait_for_selector("#modal-move-btn", state="visible")
    finally:
        page.close()


def test_a_moved_dialog_stays_in_reach_as_the_window_changes(browser, company, books):
    page, _ = _customer(browser, company)
    try:
        _drag(page, _title(_at(page)), (400, 500))
        placed = _box(_at(page))
        page.set_viewport_size({"width": 800, "height": 500})
        page.wait_for_function(
            "() => document.querySelector('.modal-header').getBoundingClientRect().top < 480"
        )
        s = _at(page)
        assert s["head"]["left"] <= 800 - 110 and s["head"]["bottom"] <= 504
        # small, it is where every dialog is; large again, at its place
        kept = _box(s)
        page.focus("#modal-move-btn")
        page.set_viewport_size({"width": 500, "height": 500})
        page.wait_for_selector("#modal-move-btn", state="hidden")
        assert _at(page)["modal"]["top"] == 40
        assert _at(page)["focus"] == "modal"
        page.set_viewport_size({"width": 800, "height": 500})
        page.wait_for_selector("#modal-move-btn", state="visible")
        assert _box(_at(page)) == kept != placed
        # a larger text size while it is open, as the desktop's keys set it
        page.evaluate("() => SlowbooksTextSize.apply('115')")
        page.wait_for_function(
            "() => document.querySelector('.modal-header').getBoundingClientRect().bottom <= 505"
        )
    finally:
        page.close()


def test_a_form_that_turns_wide_is_moved_into_the_window(browser, company, books):
    page, handled = _open(
        browser, company, f"#/banking/{books['checking']}", "100", width=1500
    )
    try:
        page.wait_for_selector("#reg-start")
        page.click("text=+ Entry")
        page.wait_for_selector("#entry-payee")
        _drag(page, _title(_at(page)), (400, 60))
        page.click("#entry-split-toggle")
        page.wait_for_selector("#entry-split-rows tr")
        page.wait_for_function(
            "() => document.getElementById('modal').getBoundingClientRect().right <= innerWidth"
        )
        assert _at(page)["modal"]["width"] > 1300
    finally:
        page.close()


def test_a_moved_dialog_prints_as_if_it_had_not_been(browser, company, books):
    """Budget vs Actual is printed from its dialog (App.printClasses)."""
    page, handled = _open(
        browser, company, "#/reports/budget-vs-actual", "100", width=1500, height=980
    )
    printed = """() => { const out = (el) => { const b = el.getBoundingClientRect(), c = getComputedStyle(el);
            return [b.left, b.top, b.width, b.height, c.position, c.display]; };
        document.body.classList.add('prints-month-grid', 'prints-month-grid-dialog');
        const m = document.getElementById('modal');
        const got = [m, m.querySelector('.modal-header'), document.getElementById('modal-title'),
            document.getElementById('modal-fill-btn'), document.getElementById('modal-body')].map(out);
        document.body.classList.remove('prints-month-grid', 'prints-month-grid-dialog');
        return got; }"""
    try:
        page.wait_for_selector("#modal-body .form-actions")
        settle(page, handled)

        def on_paper():
            page.emulate_media(media="print")
            got = page.evaluate(printed)
            page.emulate_media(media="screen")
            return got

        was = on_paper()
        assert was[0][4] == "static" and was[3][5] == "none"
        _drag(page, _corner(_at(page)), (-300, -200))
        _drag(page, _title(_at(page)), (100, 90))
        assert _at(page)["style"]
        assert on_paper() == was
        page.click("#modal-fill-btn")
        assert on_paper() == was
    finally:
        page.close()
