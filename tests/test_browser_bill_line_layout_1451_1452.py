"""The bill form's line table, in a real browser against the real routes:
#1451 and #1452.

- #1451: a nonprofit's Function picker and its Split button share a cell,
  and the picker stays inside it whatever the font. Chromium on a Mac drew
  the picker a few px wider than its column and over Split, where the
  mouse could not reach it; Linux and WebKit were clean. A Mac's fonts are
  not here, so the fonts are made wider and narrower on purpose (letter
  spacing, a monospace face) and at each one the picker's right edge stays
  inside its cell, short of Split, and a click anywhere across Split finds
  Split. On the bill and the journal entry, at 1280 and 1500 px.
- #1452: at the Mac window's 1280 px a bill with the vendor summary open
  drew its line table about 1,110 px wide in 970 px beside the summary; the
  table scrolled sideways and Amount and the line buttons sat past the
  edge. The summary gives way, below the form, wherever the lines would not
  fit beside it, on a business, a construction and a nonprofit company;
  where they fit, it stays beside them, and a resize moves it either way.

Each check walks its forms and widths one after the other on one company;
none of the whole-app sweeps is touched. Skipped, as one module, where
playwright or its Chromium is not installed.
"""

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_browser_line_controls_r29 import (  # noqa: E402
    COVERED,
    MODAL_SHOWN,
    ROW_COUNT,
    _add_line,
    _pickers_settled,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

# ---- #1451: the Function picker stays in its cell, short of Split ----

# Fonts made wider and narrower than the one this machine has: what a
# Mac's (or any other) font does to a box sized by its words.
FONTS = {
    "as drawn": "",
    "wider letters": "letter-spacing: 1.5px !important;",
    "narrower letters": "letter-spacing: -0.5px !important;",
    "monospace": "font-family: monospace !important;",
    "wide monospace": "font-family: monospace !important; letter-spacing: 1px !important;",
}

# Every Function cell of the grid: the picker's and Split's boxes against
# the cell's room inside its padding.
FUNCTION_CELLS = """(sel) => [...document.querySelector(sel).querySelectorAll(':scope > tr')]
    .map(row => row.querySelector('.np-function')).filter(Boolean).map(span => {
        const td = span.closest('td');
        const cs = getComputedStyle(td);
        const t = td.getBoundingClientRect();
        const p = span.querySelector('select').getBoundingClientRect();
        const s = span.querySelector('.np-split').getBoundingClientRect();
        return {
            roomLeft: t.left + td.clientLeft + parseFloat(cs.paddingLeft),
            roomRight: t.left + td.clientLeft + td.clientWidth - parseFloat(cs.paddingRight),
            pickLeft: p.left, pickRight: p.right, pickWidth: p.width,
            splitLeft: s.left, splitRight: s.right,
        };
    })"""

GRIDS = [
    ("bill", "#/bills", "BillsPage.showForm()", "#bill-lines"),
    ("journal entry", "#/journal", "JournalPage.showForm()", "#je-lines"),
]


def test_the_function_picker_stays_in_its_cell_short_of_split_whatever_the_font(
    browser, company
):
    r = company.put("/api/settings", json={"company_type": "nonprofit"})
    assert r.status_code == 200, r.text
    r = company.post(
        "/api/nonprofit/allocation-rules",
        json={
            "name": "Rent split",
            "basis": "percent",
            "targets": [
                {"function": "program", "weight": 70},
                {"function": "management", "weight": 30},
            ],
        },
    )
    assert r.status_code == 201, r.text
    for name, route, opener, sel in GRIDS:
        for width in (1280, 1500):
            for font, rule in FONTS.items():
                where = f"{name} at {width}px, {font}"
                page, handled = _open_at(
                    browser, company, route, width=width, height=900
                )
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                try:
                    if rule:
                        page.add_style_tag(content=f"#modal * {{ {rule} }}")
                    page.evaluate(f"async () => {{ await {opener}; }}")
                    page.wait_for_function(MODAL_SHOWN)
                    page.locator(sel).wait_for(state="attached")
                    settle(page, handled)
                    while page.evaluate(ROW_COUNT, sel) < 2:
                        _add_line(page, sel)
                    _pickers_settled(page)
                    cells = page.evaluate(FUNCTION_CELLS, sel)
                    assert len(cells) == 2, where
                    for c in cells:
                        # inside the cell's room, and short of Split
                        assert c["pickLeft"] >= c["roomLeft"] - 0.5, (where, c)
                        assert c["pickRight"] <= c["splitLeft"] + 0.5, (where, c)
                        assert c["splitRight"] <= c["roomRight"] + 0.5, (where, c)
                        # the picker keeps the width the stylesheet gives it
                        assert c["pickWidth"] >= 59.5, (where, c)
                    # and the mouse finds every control across its width
                    assert page.evaluate(COVERED, sel) == [], where
                    assert errors == [], (where, errors)
                finally:
                    page.close()


# ---- #1452: the vendor summary gives way where the lines would not fit ----

# The line table's scrolling box, its last line's Amount and line buttons,
# the summary and the form beside or above it.
FIT = """() => {
    const row = document.querySelector('#bill-lines > tr');
    const box = row.closest('.table-container');
    const b = box.getBoundingClientRect();
    const right = b.left + box.clientLeft + box.clientWidth;
    const amount = row.querySelector('.line-amt').closest('td').getBoundingClientRect();
    const buttons = row.lastElementChild.getBoundingClientRect();
    const panel = document.getElementById('bill-vendor-summary');
    const p = panel.getBoundingClientRect();
    const form = document.querySelector('.bill-with-summary__form').getBoundingClientRect();
    return {
        shown: !panel.hidden && p.width > 0,
        scrolls: box.scrollWidth > box.clientWidth,
        scrollWidth: box.scrollWidth, clientWidth: box.clientWidth,
        boxRight: Math.round(right), window: window.innerWidth,
        amountRight: Math.round(amount.right), buttonsRight: Math.round(buttons.right),
        beside: p.left >= form.right, below: p.top >= form.bottom - 1,
    };
}"""


def _bill_with_summary(browser, company, width):
    vendor = company.get("/api/vendors").json()[0]["id"]
    page, handled = _open_at(browser, company, "#/bills", width=width, height=900)
    page.evaluate("async () => { await BillsPage.showForm(); }")
    page.wait_for_function(MODAL_SHOWN)
    page.locator("#bill-lines").wait_for(state="attached")
    settle(page, handled)
    while page.evaluate(ROW_COUNT, "#bill-lines") < 2:
        _add_line(page, "#bill-lines")
    _pickers_settled(page)
    # the vendor picked, as its picker's change does
    page.evaluate(f"() => BillsPage.vendorSelected('{vendor}')")
    page.wait_for_function(
        "() => !document.getElementById('bill-vendor-summary').hidden"
    )
    settle(page, handled)
    return page


def _lines_fit(m, where):
    assert m["shown"], (where, m)
    assert not m["scrolls"], (where, m)
    assert m["amountRight"] <= m["boxRight"], (where, m)
    assert m["buttonsRight"] <= m["boxRight"], (where, m)
    assert m["boxRight"] <= m["window"], (where, m)


def _company_as(company, kind):
    r = company.put("/api/settings", json={"company_type": kind})
    assert r.status_code == 200, r.text
    if kind == "nonprofit":
        r = company.post(
            "/api/nonprofit/allocation-rules",
            json={
                "name": "Rent split",
                "basis": "percent",
                "targets": [
                    {"function": "program", "weight": 70},
                    {"function": "management", "weight": 30},
                ],
            },
        )
        assert r.status_code == 201, r.text
    r = company.post("/api/cost-codes", json={"code": "01-100", "name": "Site Prep"})
    assert r.status_code in (200, 201, 400, 409), r.text  # once per company


def test_at_1280_the_vendor_summary_gives_way_and_the_lines_fit(browser, company):
    for kind in ("business", "construction", "nonprofit"):
        _company_as(company, kind)
        for width in (1280, 1500):
            where = f"{kind} at {width}px"
            page = _bill_with_summary(browser, company, width)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            try:
                m = page.evaluate(FIT)
                _lines_fit(m, where)
                assert errors == [], (where, errors)
            finally:
                page.close()


def test_the_vendor_summary_stays_beside_lines_that_fit_and_moves_on_a_resize(
    browser, company
):
    # a business with no cost codes or classes of its own: its line table
    # is narrow enough to sit beside the summary in a wide window
    page = _bill_with_summary(browser, company, 1920)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        m = page.evaluate(FIT)
        _lines_fit(m, "wide")
        assert m["beside"], m
        # narrower: the lines no longer fit beside it, so it goes below
        page.set_viewport_size({"width": 1280, "height": 900})
        page.wait_for_function(
            "() => document.querySelector('.bill-with-summary--stacked') !== null"
        )
        m = page.evaluate(FIT)
        _lines_fit(m, "narrowed to 1280")
        assert m["below"], m
        # and wide again, back beside them
        page.set_viewport_size({"width": 1920, "height": 900})
        page.wait_for_function(
            "() => document.querySelector('.bill-with-summary--stacked') === null"
        )
        m = page.evaluate(FIT)
        _lines_fit(m, "widened again")
        assert m["beside"], m
        assert errors == [], errors
    finally:
        page.close()
