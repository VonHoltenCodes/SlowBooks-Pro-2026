"""#1411 in a real browser against the real routes: a line inserted at any
place, and a long description read whole.

- On every form on the shared line grid (invoice, estimate, sales receipt,
  credit memo, purchase order, vendor credit, bill, recurring template),
  Alt+Shift+Enter from a line's field inserts a blank line above it and
  Alt+Enter one below it; the keyboard lands in the new line's first field,
  the lines keep their order, and every insert button is named by its line.
- A read-only sign-in is offered no insert button, and the keys insert
  nothing there.
- A description longer than its box shows whole under the box while the box
  has the keyboard, at 100% and at the largest Text size: the line table
  does not grow sideways, the row's fields stay level at the top, plain
  Enter adds no line break and saves nothing, and leaving the box takes the
  copy away.
- The construction bill, whose move column has the most controls, still
  shows every column at the 1264px window and keeps its line controls on
  one row at the wide dialog's cap.

Each check walks its forms one after the other on one company; none of the
whole-app sweeps is touched. Skipped, as one module, where playwright or its
Chromium is not installed.
"""

import re

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_bill_form_widths_browser import (  # noqa: E402,F401
    MEASURE,
    SLACK,
    _bill_form,
    _boxes_hold,
    classed_fixture,
)
from tests.test_browser_classes import classed as _classed  # noqa: E402,F401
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

LONG = (
    "Remove and replace the forty-gallon water heater in the basement utility "
    "room, haul away the old unit, new shutoff valve and expansion tank, "
    "permit and inspection included"
)

# Where the keyboard is, as a row of the grid and its tag (MARK)
WHERE = """(sel) => {
    const a = document.activeElement;
    const tbody = document.querySelector(sel);
    const row = a && a.closest ? a.closest('tr') : null;
    const rows = [...tbody.querySelectorAll(':scope > tr')];
    return {
        row: row && row.parentNode === tbody ? rows.indexOf(row) : -1,
        tag: row ? (row.dataset.r29 || '') : '',
        tagName: a ? a.tagName : '',
        order: rows.map(r => r.dataset.r29 || '+').join(''),
        names: rows.map(r => [...r.querySelectorAll('[data-line-order^="insert"]')]
            .map(b => b.getAttribute('aria-label'))),
    };
}"""

# The first field of a row, focused
FOCUS_FIRST = """([sel, i]) => {
    const row = document.querySelector(sel).querySelectorAll(':scope > tr')[i];
    const f = row.querySelector('input:not([type=hidden]), select:not(.cbx-select), textarea');
    f.focus();
    return document.activeElement === f;
}"""


def _wait_rows(page, sel, n):
    page.wait_for_function(f"([sel, n]) => ({ROW_COUNT})(sel) === n", arg=[sel, n])
    _pickers_settled(page)


def _where(page, sel):
    # focus is placed once the new row's pickers are in (LineOrder.focusFirst)
    page.wait_for_function(
        "() => new Promise(r => requestAnimationFrame(() => setTimeout(() => r(true), 0)))"
    )
    return page.evaluate(WHERE, sel)


def _named(where, got):
    for i, pair in enumerate(got["names"]):
        assert pair == [
            f"Insert line above, line {i + 1}",
            f"Insert line below, line {i + 1}",
        ], (where, got["names"])


def test_the_insert_keys_put_a_line_above_or_below_on_every_grid(browser, company):
    for form in GRID_FORMS:
        name, sel = form[0], form[3]
        page, _handled = _open_form(browser, company, form)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            while page.evaluate(ROW_COUNT, sel) < 2:
                _add_line(page, sel)
            page.evaluate(MARK, sel)
            # Alt+Shift+Enter from line 2's first field: a line above it
            assert page.evaluate(FOCUS_FIRST, [sel, 1]), name
            page.keyboard.press("Alt+Shift+Enter")
            _wait_rows(page, sel, 3)
            got = _where(page, sel)
            assert got["order"] == "A+B", (name, got)
            assert (got["row"], got["tag"]) == (1, ""), (name, got)
            assert got["tagName"] in ("INPUT", "SELECT"), (name, got)
            _named(name, got)
            # Alt+Enter from line 1's first field: a line below it
            assert page.evaluate(FOCUS_FIRST, [sel, 0]), name
            page.keyboard.press("Alt+Enter")
            _wait_rows(page, sel, 4)
            got = _where(page, sel)
            assert got["order"] == "A++B", (name, got)
            assert (got["row"], got["tag"]) == (1, ""), (name, got)
            _named(name, got)
            # the buttons do the same, and say their keys
            keys = page.evaluate(
                """(sel) => [...document.querySelector(sel)
                    .querySelectorAll(':scope > tr:first-child [data-line-order^="insert"]')]
                    .map(b => [b.getAttribute('aria-keyshortcuts'), b.title])""",
                sel,
            )
            assert keys == [
                ["Alt+Shift+Enter", "Insert line above (Alt+Shift+Enter)"],
                ["Alt+Enter", "Insert line below (Alt+Enter)"],
            ], (name, keys)
            assert errors == [], (name, errors)
        finally:
            page.close()


def test_the_insert_keys_work_from_an_item_picker_a_click_has_opened(browser, company):
    """#1486: a click in a line's Item type-ahead opens its list, and the
    insert keys did nothing from it then. Both work, the list closes, and
    the line keeps the item it had."""
    form = next(f for f in GRID_FORMS if f[0] == "invoice")
    sel = form[3]
    page, _handled = _open_form(browser, company, form)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        while page.evaluate(ROW_COUNT, sel) < 2:
            _add_line(page, sel)
        page.evaluate(MARK, sel)

        def click_item(tag):
            box = page.locator(f"{sel} > tr[data-r29='{tag}'] input.cbx-input").first
            box.click()
            assert box.get_attribute("aria-expanded") == "true", tag
            return box

        box = click_item("B")
        page.keyboard.press("Alt+Shift+Enter")
        _wait_rows(page, sel, 3)
        got = _where(page, sel)
        assert got["order"] == "A+B", got
        assert (got["row"], got["tag"]) == (1, ""), got
        assert box.get_attribute("aria-expanded") == "false"
        assert page.evaluate("() => Combobox._open") is None

        box = click_item("A")
        page.keyboard.press("Alt+Enter")
        _wait_rows(page, sel, 4)
        got = _where(page, sel)
        assert got["order"] == "A++B", got
        assert (got["row"], got["tag"]) == (1, ""), got
        assert box.get_attribute("aria-expanded") == "false"
        _named("invoice", got)
        assert errors == [], errors
    finally:
        page.close()


def test_a_read_only_sign_in_has_no_insert_and_the_keys_insert_nothing(
    browser, company
):
    form = next(f for f in GRID_FORMS if f[0] == "invoice")
    sel = form[3]
    page, _handled = _open_form(browser, company, form)
    try:
        n = page.evaluate(ROW_COUNT, sel)
        page.evaluate("""() => { App.isReadOnly = () => true;
                       App.readOnlyPass(document.getElementById('modal-body')); }""")
        shown = page.evaluate(
            """(sel) => [...document.querySelector(sel).querySelectorAll('[data-line-order^="insert"]')]
                .filter(b => b.offsetParent !== null && !b.disabled).length""",
            sel,
        )
        assert shown == 0
        page.evaluate(
            """(sel) => {
                const f = document.querySelector(sel).querySelector('.line-desc');
                for (const shiftKey of [false, true]) {
                    f.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', altKey: true,
                        shiftKey, bubbles: true, cancelable: true }));
                }
            }""",
            sel,
        )
        assert page.evaluate(ROW_COUNT, sel) == n
    finally:
        page.close()


# The description box, its copy and the line table, measured
DESC = """(sel) => {
    const box = document.querySelector(sel).querySelector(':scope > tr .line-desc');
    const row = box.closest('tr');
    const full = row.querySelector('.line-desc-full');
    const wrap = box.closest('.table-container') || box.closest('table').parentNode;
    const top = (el) => Math.round(el.getBoundingClientRect().top);
    const qty = row.querySelector('.line-qty, .line-amt, .line-rate');
    return {
        full: full ? full.textContent : null,
        fullHidden: full ? full.getAttribute('aria-hidden') : null,
        fullH: full ? Math.round(full.getBoundingClientRect().height) : 0,
        boxH: Math.round(box.getBoundingClientRect().height),
        level: qty ? Math.abs(top(qty) - top(box)) : 0,
        sideways: wrap.scrollWidth - wrap.clientWidth,
        page: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        value: box.value,
        title: box.title,
    };
}"""


def test_a_long_description_reads_whole_while_its_box_has_the_keyboard(
    browser, company
):
    for size in ("100", "150"):
        for form in GRID_FORMS:
            name, sel = form[0], form[3]
            page, handled = _open_form(browser, company, form)
            try:
                if page.evaluate(ROW_COUNT, sel) < 1:
                    _add_line(page, sel)
                page.evaluate(f"() => window.SlowbooksTextSize.apply({size})")
                settle(page, handled)
                before = page.evaluate(DESC, sel)
                page.evaluate(
                    """([sel, text]) => {
                        const box = document.querySelector(sel).querySelector(':scope > tr .line-desc');
                        box.value = text;
                        box.dispatchEvent(new Event('input', { bubbles: true }));
                    }""",
                    [sel, LONG],
                )
                # a pointer resting on it gets it whole as a tooltip
                box = page.locator(f"{sel} > tr .line-desc").first
                box.hover()
                assert page.evaluate(DESC, sel)["title"] == LONG, (name, size)
                box.focus()
                got = page.evaluate(DESC, sel)
                where = (name, size, got)
                assert got["full"] == LONG and got["fullHidden"] == "true", where
                # wrapped: taller than the one-line box, no wider than before
                assert got["fullH"] > got["boxH"], where
                assert got["sideways"] <= before["sideways"], where
                assert got["page"] <= 0, where
                assert got["level"] <= 1, where
                assert got["title"] == "", where  # not read twice
                # plain Enter: no line break, no save, the copy stays
                page.keyboard.press("End")
                page.keyboard.press("Enter")
                after = page.evaluate(DESC, sel)
                assert after["value"] == LONG and after["full"] == LONG, (name, after)
                assert page.evaluate(
                    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
                ), name
                # typing follows
                page.keyboard.type(" (two trips)")
                assert page.evaluate(DESC, sel)["full"] == LONG + " (two trips)", name
                # leaving the box takes the copy away
                page.keyboard.press("Tab")
                assert page.evaluate(DESC, sel)["full"] is None, name
            finally:
                page.evaluate("() => window.SlowbooksTextSize.apply(100)")
                page.close()


# How many rows the first line's move controls take
ROWS = """() => { const c = document.querySelector('#bill-lines tr .line-order-controls');
    const mid = (e) => { const b = e.getBoundingClientRect(); return Math.round((b.top + b.bottom) / 2); };
    return new Set([...c.children].map(mid)).size; }"""

# A face wider than any the runners have
WIDE_FONT = (
    "body, body * { font-family: 'DejaVu Sans Mono', 'Liberation Mono', monospace"
    " !important; letter-spacing: 0.4px !important; }"
)


def test_the_construction_bill_keeps_its_line_controls_in_the_window(
    browser, company, books, classed, client
):
    before = client.get("/api/settings").json().get("company_type") or "business"
    r = client.put("/api/settings", json={"company_type": "construction"})
    assert r.status_code == 200, r.text
    try:
        for width in (1264, 1440):
            page = _bill_form(browser, company, client, width)
            try:
                m = page.evaluate(MEASURE)
                _boxes_hold(m)
                assert not m["scrollable"], (width, m)
                assert m["lastCellRight"] <= m["boxRight"], (width, m)
                names = page.evaluate(
                    """() => [...document.querySelectorAll('#bill-lines tr:first-child .line-order-controls button')]
                        .map(b => b.getAttribute('aria-label'))"""
                )
                assert [re.sub(r", line 1$", "", n) for n in names] == [
                    "Move line up",
                    "Move line down",
                    "Insert line above",
                    "Insert line below",
                    "Remove line",
                ], names
                rows = page.evaluate(ROWS)
                # six controls fold three a row: two rows at most, never three
                assert rows == 1 if width == 1440 else rows in (1, 2), (width, rows)
                # whatever the font: a wide monospace face, spaced out, on
                # every word of the page changes neither the fold nor the fit
                page.add_style_tag(content=WIDE_FONT)
                page.wait_for_function(
                    "() => new Promise(r => requestAnimationFrame(() => r(true)))"
                )
                wide = page.evaluate(MEASURE)
                assert not wide["scrollable"], (width, "wide font", wide)
                wide_rows = page.evaluate(ROWS)
                assert wide_rows == rows, (width, "wide font", rows, wide_rows)
                page.evaluate("() => document.head.lastElementChild.remove()")
                if width == 1440:
                    slack = page.evaluate(SLACK)
                    assert slack["need"] <= 130, slack
                    assert slack["content"] - slack["need"] >= 16, slack
            finally:
                page.close()
    finally:
        client.put("/api/settings", json={"company_type": before})
