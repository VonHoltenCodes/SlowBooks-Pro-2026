"""#1458 in a real browser against the real routes.

- The move keys, beside the insert keys (#1411): on every form on the shared
  line grid, Alt+Shift+Down from a line's field moves that line down one
  place and Alt+Shift+Up up one place. The keyboard stays on the same field,
  which goes with its line and is named by its new place ("line 2"), so a
  screen reader hears the new place as the keyboard lands on it, the way it
  hears an inserted line's first field. At the ends the key moves nothing.
  The Move line up and Move line down buttons say their keys (tooltip and
  aria-keyshortcuts), as the insert buttons do.
- The move keys take Shift because Alt+Down and Alt+Up are the type-ahead
  picker's own keys (combobox.js): on a line's picker Alt+Down opens its
  list and Alt+Up takes the highlighted name and closes it, and neither
  moves the line; Alt+Shift+Down from the same picker moves it.

Where the keys do nothing (the ends, disabled or hidden buttons) and a bill
carried over from QuickBooks Online are checked in
tests/js/line_move_keys_1458.test.cjs and tests/test_line_move_keys_1458.py.

Each check walks its forms one after the other on one company; none of the
whole-app sweeps is touched. Skipped, as one module, where playwright or its
Chromium is not installed.
"""

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_line_controls_r29 import (  # noqa: E402
    FORMS,
    MARK,
    ROW_COUNT,
    _add_line,
    _open_form,
    _pickers_settled,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

# the forms on the shared grid: the ones whose lines move and insert
GRID_FORMS = [f for f in FORMS if f[4]]

# Where the keyboard is: its row's tag (MARK), the rows' order, and the
# focused field's own name
WHERE = """(sel) => {
    const a = document.activeElement;
    const tbody = document.querySelector(sel);
    const row = a && a.closest ? a.closest('tr') : null;
    const rows = [...tbody.querySelectorAll(':scope > tr')];
    return {
        row: row && row.parentNode === tbody ? rows.indexOf(row) : -1,
        tag: row ? (row.dataset.r29 || '') : '',
        id: a ? (a.dataset.mk || '') : '',
        name: a ? (a.getAttribute('aria-label') || '') : '',
        order: rows.map(r => r.dataset.r29 || '+').join(''),
    };
}"""

# Line 1's description box, marked and focused
FOCUS_DESC = """([sel, i]) => {
    const row = document.querySelector(sel).querySelectorAll(':scope > tr')[i];
    const f = row.querySelector('.line-desc');
    f.dataset.mk = 'desc-' + (row.dataset.r29 || '');
    f.focus();
    return document.activeElement === f;
}"""


def _settled(page):
    page.wait_for_function(
        "() => new Promise(r => requestAnimationFrame(() => setTimeout(() => r(true), 0)))"
    )


def test_the_move_keys_move_the_line_and_keep_the_keyboard_on_it(browser, company):
    for form in GRID_FORMS:
        name, sel = form[0], form[3]
        page, _handled = _open_form(browser, company, form)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            while page.evaluate(ROW_COUNT, sel) < 3:
                _add_line(page, sel)
            page.evaluate(MARK, sel)
            assert page.evaluate(FOCUS_DESC, [sel, 0]), name
            # down from line 1: A goes under B, the keyboard with it
            page.keyboard.press("Alt+Shift+ArrowDown")
            _settled(page)
            got = page.evaluate(WHERE, sel)
            assert got["order"] == "BAC", (name, got)
            assert (got["row"], got["tag"], got["id"]) == (1, "A", "desc-A"), (
                name,
                got,
            )
            assert got["name"].endswith("line 2"), (name, got)
            # and down again, to the end
            page.keyboard.press("Alt+Shift+ArrowDown")
            _settled(page)
            got = page.evaluate(WHERE, sel)
            assert got["order"] == "BCA", (name, got)
            assert got["name"].endswith("line 3"), (name, got)
            # at the end the key moves nothing
            page.keyboard.press("Alt+Shift+ArrowDown")
            _settled(page)
            assert page.evaluate(WHERE, sel)["order"] == "BCA", name
            # up, back to the top, where the key moves nothing again
            for want in ("BAC", "ABC", "ABC"):
                page.keyboard.press("Alt+Shift+ArrowUp")
                _settled(page)
                got = page.evaluate(WHERE, sel)
                assert got["order"] == want, (name, got)
                assert (got["tag"], got["id"]) == ("A", "desc-A"), (name, got)
            assert got["name"].endswith("line 1"), (name, got)
            # the buttons say their keys
            keys = page.evaluate(
                """(sel) => [...document.querySelector(sel)
                    .querySelectorAll(':scope > tr:first-child [data-line-order="up"],'
                        + ':scope > tr:first-child [data-line-order="down"]')]
                    .map(b => [b.getAttribute('aria-keyshortcuts'), b.title])""",
                sel,
            )
            assert keys == [
                ["Alt+Shift+ArrowUp", "Move line up (Alt+Shift+↑)"],
                ["Alt+Shift+ArrowDown", "Move line down (Alt+Shift+↓)"],
            ], (name, keys)
            assert errors == [], (name, errors)
        finally:
            page.close()


# The type-ahead box of line `i`'s first picker (Item, else Account), marked
PICKER = """([sel, i]) => {
    const row = document.querySelector(sel).querySelectorAll(':scope > tr')[i];
    const s = [...row.querySelectorAll('select')].find(x => x._cbx);
    if (!s) return null;
    const box = s._cbx.box;
    box.dataset.mk = 'picker-' + (row.dataset.r29 || '');
    box.focus();
    return document.activeElement === box;
}"""

LIST_OPEN = """() => {
    const open = typeof Combobox !== 'undefined' && Combobox._open;
    return !!open && open.box === document.activeElement;
}"""


def test_alt_arrows_stay_the_pickers_and_alt_shift_arrows_move_from_it(
    browser, company
):
    checked = []
    for form in GRID_FORMS:
        name, sel = form[0], form[3]
        page, _handled = _open_form(browser, company, form)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            while page.evaluate(ROW_COUNT, sel) < 2:
                _add_line(page, sel)
            _pickers_settled(page)
            page.evaluate(MARK, sel)
            focused = page.evaluate(PICKER, [sel, 0])
            if focused is None:
                continue  # a grid whose lines draw no picker
            assert focused, name
            # Alt+Down opens the picker's list; the line stays where it is
            page.keyboard.press("Alt+ArrowDown")
            _settled(page)
            assert page.evaluate(LIST_OPEN), name
            assert page.evaluate(WHERE, sel)["order"] == "AB", name
            # Alt+Up closes it, the line still in place
            page.keyboard.press("Alt+ArrowUp")
            _settled(page)
            assert not page.evaluate(LIST_OPEN), name
            assert page.evaluate(WHERE, sel)["order"] == "AB", name
            # Alt+Shift+Down from the picker moves the line, the keyboard on it
            page.keyboard.press("Alt+Shift+ArrowDown")
            _settled(page)
            got = page.evaluate(WHERE, sel)
            assert got["order"] == "BA", (name, got)
            assert (got["tag"], got["id"]) == ("A", "picker-A"), (name, got)
            assert errors == [], (name, errors)
            checked.append(name)
        finally:
            page.close()
    print("picker keys checked on:", checked)
    assert len(checked) >= 3, checked
