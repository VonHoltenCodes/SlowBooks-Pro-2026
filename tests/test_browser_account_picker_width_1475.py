"""The Add-account picker takes its cell's width, not its longest account
name's (#1475), in playwright's Chromium on the bakery's books of
tests/test_theme_contrast.py, at the Mac window's 1,280 px.

The bill form's Account box took the width of the longest account name in
the chart, which made its line table too wide (#1452). Enter Expense, a
vendor credit, Bill Quick Entry, the bank review and converting a purchase
order draw the same shared picker (AccountQuickAdd.picker); the type-ahead
box of a picker with an Add button beside it now fills the room the button
leaves in its cell, for every form. With an account name of 150 characters
in the chart, on each form the Account box stays inside its cell, short of
its Add button, much narrower than that name, and the line table does not
scroll sideways.

Each form is opened one after the other on one company; none of the
whole-app sweeps is touched. Skipped, as one module, where playwright or
its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_browser_line_controls_r29 import (  # noqa: E402
    MODAL_SHOWN,
    _pickers_settled,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

LONG = (
    "Repairs and Maintenance of the Main Street Storefront, Delivery Vans, "
    "Walk-In Coolers, Ovens, Proofing Cabinets and the Loading Dock Area"
)

# Each Account picker on the form: its box, its cell's room inside the
# padding, its Add button, and the scrolling box of its table.
MEASURE = """(sel) => [...document.querySelectorAll(sel)].map(s => {
    const wrap = s.closest('.aqa-wrap');
    const box = (s.closest('.cbx') || s).getBoundingClientRect();
    const td = wrap.closest('td');
    const cs = getComputedStyle(td);
    const t = td.getBoundingClientRect();
    const add = wrap.querySelector('.aqa-add');
    const a = add ? add.getBoundingClientRect() : null;
    const scroller = td.closest('.table-container') || td.closest('table').parentElement;
    return {
        typeahead: !!s._cbx,
        boxLeft: box.left, boxRight: box.right, boxWidth: box.width,
        roomLeft: t.left + td.clientLeft + parseFloat(cs.paddingLeft),
        roomRight: t.left + td.clientLeft + td.clientWidth - parseFloat(cs.paddingRight),
        addLeft: a ? a.left : null, addRight: a ? a.right : null,
        scrolls: scroller.scrollWidth > scroller.clientWidth + 1,
        scrollWidth: scroller.scrollWidth, clientWidth: scroller.clientWidth,
        hasLong: [...s.options].some(o => o.textContent.includes('Loading Dock Area')),
    };
})"""

# How wide the long name is in the picker's own font: the width the box
# took before (#1475).
NAME_WIDTH = """(sel) => {
    const s = document.querySelector(sel);
    const box = s._cbx ? s._cbx.box : s;
    const probe = document.createElement('span');
    probe.style.cssText = 'position:absolute; visibility:hidden; white-space:pre; font:' + getComputedStyle(box).font;
    probe.textContent = [...s.options].map(o => o.textContent).find(t => t.includes('Loading Dock Area'));
    document.body.appendChild(probe);
    const w = probe.getBoundingClientRect().width;
    probe.remove();
    return w;
}"""


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _modal(page, handled, opener, sel):
    page.evaluate(f"async () => {{ await {opener}; }}")
    page.wait_for_function(MODAL_SHOWN)
    page.locator(sel).first.wait_for(state="attached")
    settle(page, handled)
    _pickers_settled(page)


def _check(page, sel, where):
    pickers = page.evaluate(MEASURE, sel)
    assert pickers, where
    name = page.evaluate(NAME_WIDTH, sel)
    assert name > 600, (where, name)  # the name is long enough to tell
    for p in pickers:
        assert p["hasLong"], (where, p)
        assert p["typeahead"], (where, p)
        # inside its cell, short of its Add button
        assert p["boxLeft"] >= p["roomLeft"] - 0.5, (where, p)
        assert p["boxRight"] <= p["roomRight"] + 0.5, (where, p)
        if p["addLeft"] is not None:
            assert p["boxRight"] <= p["addLeft"] + 0.5, (where, p)
            assert p["addRight"] <= p["roomRight"] + 0.5, (where, p)
        # the cell's width, not the long name's
        assert p["boxWidth"] < name / 2, (where, p, name)
        # and the lines fit their dialog or page
        assert not p["scrolls"], (where, p)


def test_the_account_picker_takes_its_cells_width_on_every_form(
    browser, company, books
):
    _ok(
        company.post(
            "/api/accounts",
            json={"name": LONG, "account_number": "6990", "account_type": "expense"},
        )
    )
    forms = [
        (
            "Enter Expense",
            "#/expenses",
            "ExpensesPage.showForm()",
            "#expense-lines select.line-account",
        ),
        (
            "vendor credit",
            "#/vendor-credits",
            "VendorCreditsPage.showForm()",
            "#vc-lines select.line-account",
        ),
        (
            "converting a purchase order",
            "#/purchase-orders",
            f"PurchaseOrdersPage.convertToBill({books['po']})",
            "select.po-conv-account",
        ),
    ]
    for where, route, opener, sel in forms:
        page, handled = _open_at(browser, company, route, width=1280, height=900)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            _modal(page, handled, opener, sel)
            _check(page, sel, where)
            assert errors == [], (where, errors)
        finally:
            page.close()

    # Bill Quick Entry is a page of its own
    page, handled = _open_at(browser, company, "#/bill-entry", width=1280, height=900)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.locator("#bqe-lines select.line-account").first.wait_for(state="attached")
        settle(page, handled)
        _pickers_settled(page)
        _check(page, "#bqe-lines select.line-account", "Bill Quick Entry")
        assert errors == [], errors
    finally:
        page.close()

    # the bank review: the bakery's statement leaves a line To review
    page, handled = _open_at(
        browser, company, f"#/banking/{books['checking']}", width=1280, height=900
    )
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.wait_for_function(
            "() => [...document.querySelectorAll('select.review-cat')]"
            ".some(s => s.options.length > 1)",
            timeout=5000,
        )
        settle(page, handled)
        _pickers_settled(page)
        _check(page, "select.review-cat", "bank review")
        assert errors == [], errors
    finally:
        page.close()
