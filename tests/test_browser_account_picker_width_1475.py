"""The Account picker on the entry forms that share AccountQuickAdd (#1475):
Enter Expense, vendor credits, Bill Quick Entry, the bank review and
converting a purchase order.

Its type-ahead box took the width of the longest account name in the chart
(as the bill form's did before #1452), making the Account cell and its line
table wider than they need to be at a 1280px window, and on the bank review
and purchase-order conversion pushing the table past its box. With a long
account name added to the chart, each form is measured against its own
baseline (the same form without the long name): the Account cell keeps its
width, the picker stays inside it, and the table fits at 1280px.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)

LONG = "Advertising, Marketing, Promotion and Community Sponsorship Expense Account"

MEASURE = """(sel) => {
    const s = document.querySelector(sel);
    if (!s) return { missing: sel };
    const wrap = s.closest('.aqa-wrap');
    const cbx = s.closest('.cbx');
    const cell = wrap.closest('td') || wrap.closest('.form-group');
    const cs = getComputedStyle(cell);
    const cr = cell.getBoundingClientRect();
    const left = cr.left + cell.clientLeft + parseFloat(cs.paddingLeft);
    const right = cr.left + cell.clientLeft + cell.clientWidth - parseFloat(cs.paddingRight);
    const wr = wrap.getBoundingClientRect();
    const br = cbx ? cbx.getBoundingClientRect() : null;
    const add = wrap.querySelector('.aqa-add');
    const ar = add ? add.getBoundingClientRect() : null;
    const table = wrap.closest('table');
    const scroller = table && table.closest('.table-container');
    const body = wrap.closest('#modal-body');
    const mr = body && body.getBoundingClientRect();
    const mcs = body && getComputedStyle(body);
    return {
        cbx: !!cbx,
        boxWidth: br && br.width,
        boxRight: br && br.right,
        addLeft: ar && ar.left, addRight: ar && ar.right,
        wrapLeft: wr.left, wrapRight: wr.right,
        cellLeft: left, cellRight: right, cellWidth: cr.width,
        tableRight: table && table.getBoundingClientRect().right,
        scrollerWidth: scroller && scroller.clientWidth,
        scrollerScrollWidth: scroller && scroller.scrollWidth,
        scrolls: !!scroller && scroller.scrollWidth > scroller.clientWidth,
        bodyRight: mr && (mr.right - parseFloat(mcs.paddingRight)),
        docScrolls: document.documentElement.scrollWidth > window.innerWidth,
    };
}"""

# name, route, opener, the Account select
FORMS = [
    (
        "expense",
        "#/expenses",
        "ExpensesPage.showForm()",
        "#expense-lines .line-account",
    ),
    (
        "vendor credit",
        "#/vendor-credits",
        "VendorCreditsPage.showForm()",
        "#vc-lines .line-account",
    ),
    ("bill quick entry", "#/bill-entry", None, "#bqe-lines .line-account"),
    ("review", None, None, ".review-cat"),
    (
        "po convert",
        "#/purchase-orders",
        "PurchaseOrdersPage.convertToBill(%(po)s)",
        ".po-conv-account",
    ),
]


def _add_long_account(company):
    r = company.post(
        "/api/accounts",
        json={"name": LONG, "account_type": "expense", "account_number": "6175"},
    )
    assert r.status_code == 201, r.text


def _measure_forms(browser, company, books):
    out = {}
    for name, route, opener, sel in FORMS:
        if name == "review":
            route = f"#/banking/{books['checking']}"
        page, handled = _open_at(browser, company, route, width=1280, height=900)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        try:
            if opener:
                page.evaluate(
                    f"async () => {{ await {opener % {'po': books['po']}}; }}"
                )
            if name in ("expense", "vendor credit", "po convert"):
                page.wait_for_function(MODAL_SHOWN, timeout=5000)
            page.wait_for_selector(sel, state="attached", timeout=5000)
            if name == "review":
                page.wait_for_function(
                    "(s) => { const x = document.querySelector(s);"
                    " return x && x.closest('.cbx') && x.options.length > 1; }",
                    arg=sel,
                    timeout=5000,
                )
            elif name in ("expense", "vendor credit", "bill quick entry", "po convert"):
                page.wait_for_function(
                    "(s) => { const x = document.querySelector(s);"
                    " return x && x.closest('.cbx'); }",
                    arg=sel,
                    timeout=5000,
                )
            settle(page, handled)
            out[name] = page.evaluate(MEASURE, sel)
            out[name]["errors"] = errors
        finally:
            page.close()
    return out


def test_the_account_picker_takes_its_cells_width_on_every_form(
    browser, company, books
):
    baseline = _measure_forms(browser, company, books)
    _add_long_account(company)
    long = _measure_forms(browser, company, books)
    for name in (form[0] for form in FORMS):
        before, after = baseline[name], long[name]
        where = name
        assert not after.get("missing") and after["cbx"], (where, after)
        # the longest account name does not widen the Account cell
        assert after["cellWidth"] <= before["cellWidth"] + 1, (where, before, after)
        # and the picker stays inside its cell
        assert after["wrapLeft"] >= after["cellLeft"] - 0.5, (where, after)
        assert after["wrapRight"] <= after["cellRight"] + 0.5, (where, after)
        # the box ends short of its Add button, which stays in the cell too
        if after["addLeft"] is not None:
            assert after["boxRight"] <= after["addLeft"] + 0.5, (where, after)
            assert after["addRight"] <= after["cellRight"] + 0.5, (where, after)
        assert after["errors"] == [], (where, after)
        # the table fits at 1280px
        assert not after["docScrolls"], (where, after)
        if after["scrollerWidth"] is not None:
            assert not after["scrolls"], (where, after)
        if name == "vendor credit":
            assert after["tableRight"] <= after["bodyRight"] + 0.5, (where, after)
