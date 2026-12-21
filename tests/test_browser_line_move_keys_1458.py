"""#1458 in a real browser against the real routes.

- The move keys, beside the insert keys (#1411): on every form on the shared
  line grid, Alt+Shift+Down from a line's field moves that line down one
  place and Alt+Shift+Up up one place. The keyboard stays on the same field,
  which goes with its line and is named by its new place ("line 2"), so a
  screen reader hears the new place as the keyboard lands on it, the way it
  hears an inserted line's first field. At the ends the key moves nothing.
  The Move line up and Move line down buttons say their keys (tooltip and
  aria-keyshortcuts), as the insert buttons do.
- The keys move nothing where the line's move buttons cannot be pressed
  (disabled, as on a locked document's lines).
- A bill carried over from QuickBooks Online as an open balance (#713)
  keeps its lines as they came (tests/test_bill_carried_lines_1458.py has
  the server's side): its form offers no line to add, insert, move or
  remove, says why, and the insert keys add nothing there.

Each check walks its forms one after the other on one company; none of the
whole-app sweeps is touched. Skipped, as one module, where playwright or its
Chromium is not installed.
"""

import json

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_line_controls_r29 import (  # noqa: E402
    FORMS,
    MARK,
    MODAL_SHOWN,
    ROW_COUNT,
    _add_line,
    _open_form,
    _pickers_settled,
)
from tests.test_browser_grid import _open_at  # noqa: E402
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


def test_the_move_keys_move_nothing_where_the_buttons_cannot_be_pressed(
    browser, company
):
    form = next(f for f in GRID_FORMS if f[0] == "invoice")
    sel = form[3]
    page, _handled = _open_form(browser, company, form)
    try:
        while page.evaluate(ROW_COUNT, sel) < 2:
            _add_line(page, sel)
        page.evaluate(MARK, sel)
        page.evaluate(
            """(sel) => document.querySelector(sel)
                .querySelectorAll('[data-line-order="up"], [data-line-order="down"]')
                .forEach(b => { b.disabled = true; })""",
            sel,
        )
        assert page.evaluate(FOCUS_DESC, [sel, 0])
        page.keyboard.press("Alt+Shift+ArrowDown")
        _settled(page)
        assert page.evaluate(WHERE, sel)["order"] == "AB"
    finally:
        page.close()


def test_a_carried_bill_offers_no_line_to_add_move_or_remove(browser, company, books):
    bill_id = books["bill"]
    page, handled = _open_at(browser, company, "#/bills", height=900)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        # the server's answer for a carried bill (its side is checked in
        # tests/test_bill_carried_lines_1458.py), on one of the books' bills
        stored = company.get(f"/api/bills/{bill_id}").json()
        assert stored["carried_over"] is False
        page.route(
            f"**/api/bills/{bill_id}",
            lambda route: route.fulfill(
                status=200,
                content_type="application/json",
                body=json.dumps({**stored, "carried_over": True}),
            ),
        )
        page.evaluate(f"async () => {{ await BillsPage.showForm({bill_id}); }}")
        page.wait_for_function(MODAL_SHOWN)
        page.locator("#bill-lines > tr").first.wait_for(state="attached")
        settle(page, handled)
        _pickers_settled(page)
        note = page.locator("#bill-carried-note")
        assert note.is_visible()
        assert "carried over from QuickBooks Online" in note.inner_text()
        assert "no line can be added, moved or removed" in note.inner_text()
        seen = page.evaluate("""() => ({
                controls: document.querySelectorAll('#bill-lines [data-line-order]').length,
                add: [...document.querySelectorAll('#modal-body button')]
                    .filter(b => /Add Line/.test(b.textContent)).length,
                rows: document.querySelectorAll('#bill-lines > tr').length,
            })""")
        assert seen["controls"] == 0 and seen["add"] == 0, seen
        n = seen["rows"]
        page.locator("#bill-lines .line-desc").first.focus()
        page.keyboard.press("Alt+Enter")
        page.keyboard.press("Alt+Shift+Enter")
        _settled(page)
        assert page.evaluate(ROW_COUNT, "#bill-lines") == n
        assert errors == [], errors
    finally:
        page.close()
