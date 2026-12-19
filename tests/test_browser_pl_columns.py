"""The Profit & Loss by month (#478), in playwright's Chromium on the
bakery's books: Columns → Month puts a column per month on P&L by Class's
grid (its header row named, the Account column frozen, Go to and ‹ Prev /
Next › for the months, a status a screen reader hears), the choice rides on
the address and the exports, the prior-year box is off while it is on, an
amount opens that account's lines for that month, and Back returns to the
grid by month.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_keyboard import _ax  # noqa: E402
from tests.test_browser_report_views import (  # noqa: E402,F401  (the fixtures)
    TITLE,
    _hash,
    _open_at,
    _query,
    browser_fixture,
    company_fixture,
    settle,
)
from tests.test_theme_contrast import ORIGIN, SERVED, _served_by, new_page  # noqa: E402

YEAR = ("2026-01-01", "2026-09-30")
URL = f"#/reports/profit-loss?start_date={YEAR[0]}&end_date={YEAR[1]}"


def test_columns_by_month_on_the_grid(browser, company, books):
    data = company.get(
        "/api/reports/profit-loss",
        params={"start_date": YEAR[0], "end_date": YEAR[1], "columns": "month"},
    ).json()
    page, handled = _open_at(browser, company, URL)
    try:
        page.wait_for_selector("#report-content table")
        assert _ax(page, "#report-columns-select")["name"].upper() == "COLUMNS"
        page.focus("#report-columns-select")
        page.select_option("#report-columns-select", "month")
        page.wait_for_selector("#report-content table.pivot-grid")
        settle(page, handled)
        assert _query(_hash(page))["columns"] == "month"
        heads = page.evaluate(
            "() => [...document.querySelectorAll('#report-content thead th')].map(th => th.textContent.trim())"
        )
        assert heads == ["Account"] + [c["name"] for c in data["columns"]] + ["Total"]
        assert heads[1:4] == ["Jan 2026", "Feb 2026", "Mar 2026"]
        assert _ax(page, "#grid-scroll")["name"] == "Profit & Loss by Month"
        assert page.evaluate("() => document.getElementById('cmp-prior').disabled")
        # Next › walks the months, said in the status line
        page.get_by_role("button", name="Next month").click()
        page.wait_for_function(
            "() => document.getElementById('grid-live').textContent.includes('Jan 2026')"
        )
        # the exports carry the choice
        exports = page.evaluate(
            "() => [...document.querySelectorAll('#report-content button')].map(b => b.getAttribute('onclick') || '').filter(t => t.includes('/api/reports/profit-loss/'))"
        )
        assert exports and all("columns=month" in t for t in exports)
        # the Net Income row's Total is the P&L's
        net = page.evaluate(
            """() => [...document.querySelectorAll('#report-content tbody tr')]
                .find(tr => tr.querySelector('th') && tr.querySelector('th').textContent.trim() === 'Net Income')
                .lastElementChild.textContent"""
        )
        assert float(net.replace("$", "").replace(",", "")) == data["total_net_income"]

        # an amount opens that account's lines for that month
        link = page.locator("#report-content tbody td[data-col] a").first
        col = data["columns"][int(link.evaluate("a => a.closest('td').dataset.col"))]
        link.click()
        page.wait_for_selector("#drilldown-body table")
        q = _query(_hash(page))
        assert q["from"] == "profit-loss"
        assert (q["start_date"], q["end_date"]) == (col["start_date"], col["end_date"])
        page.get_by_role("button", name="Back to Profit & Loss").click()
        page.wait_for_selector("#report-content table.pivot-grid")
        assert _query(_hash(page))["columns"] == "month"
        assert page.evaluate(TITLE) == "Profit & Loss"
    finally:
        page.close()


# Where the dialog's left edge sits against the sidebar's right, and what a
# click at the middle of the Dates control would reach.
CLEAR = """() => { const m = document.getElementById('modal').getBoundingClientRect();
    const s = document.getElementById('sidebar').getBoundingClientRect();
    const d = document.getElementById('report-period-select');
    const r = d.getBoundingClientRect();
    const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return { left: m.left, sidebar: s.right, reached: !!hit && (hit === d || d.contains(hit)),
        raised: document.body.classList.contains('dialog-addressed') }; }"""


@pytest.mark.parametrize("by", ["month", "quarter", "week"])
def test_switching_to_columns_leaves_the_sidebar_clear_of_the_wide_dialog(
    browser, company, books, by
):
    """Columns → Month widens the dialog after the comparison's sync had
    measured it narrow and raised the sidebar over it: the sidebar covered
    the title, the Dates control and the account names, and a click on the
    Dates control landed on a sidebar link. The widened dialog is measured
    again."""
    page, handled = _open_at(browser, company, URL)
    try:
        page.wait_for_selector("#report-content table")
        before = page.evaluate(CLEAR)
        page.select_option("#report-columns-select", by)
        page.wait_for_selector("#report-content table.pivot-grid")
        settle(page, handled)
        after = page.evaluate(CLEAR)
        hash_before = _hash(page)
        # a real click where the Dates control is drawn, with what it
        # reached written down as it lands. The press's default is held
        # back so the control's own list never opens: how a platform's
        # Chromium closes an open native list (Escape on a Mac also closes
        # the dialog) is no part of this test. The click itself goes on as
        # it would, so a sidebar link under the pointer still navigates.
        page.evaluate("""() => { window.__reached = {};
                for (const kind of ['mousedown', 'click']) {
                    window.addEventListener(kind, (e) => {
                        window.__reached[kind] = e.target.id || e.target.tagName;
                        if (kind === 'mousedown') e.preventDefault();
                    }, { capture: true, once: true });
                } }""")
        box = page.locator("#report-period-select").bounding_box()
        page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        clicked = {"hash": _hash(page), **page.evaluate("() => window.__reached")}
    finally:
        page.close()

    assert before["reached"] is True, before
    assert after["left"] < after["sidebar"], after  # the wide dialog reaches under it
    assert after["raised"] is False and after["reached"] is True, after
    assert clicked == {
        "hash": hash_before,
        "mousedown": "report-period-select",
        "click": "report-period-select",
    }, clicked


# The Net Income row's bottom against the dialog's, and the dialog's scroll.
NET_IN_VIEW = """() => { const m = document.getElementById('modal');
    const net = [...document.querySelectorAll('#report-content tbody tr')]
        .find(tr => tr.querySelector('th') && tr.querySelector('th').textContent.trim() === 'Net Income');
    const g = document.getElementById('grid-scroll');
    return { net: net.getBoundingClientRect().bottom, grid: g.getBoundingClientRect().bottom,
        dialog: m.getBoundingClientRect().bottom, scrolled: m.scrollTop,
        room: m.scrollHeight - m.clientHeight }; }"""


@pytest.mark.parametrize("by", ["month", "quarter"])
def test_a_wheel_over_the_grid_reaches_net_income_on_a_short_window(
    browser, company, books, by
):
    """On a short window the report's filters, the grid's toolbar and the
    grid are taller than the dialog, so the dialog scrolls as well as the
    grid. A wheel over the grid scrolled it to its last row and stopped
    there (its overscroll-behavior: contain): the dialog never moved, and
    Net Income stayed below its edge. In a dialog the grid now passes the
    scroll on, and the same wheel brings Net Income into view."""
    handled = []
    page = new_page(browser, viewport={"width": 1280, "height": 640})
    page.route("**/*", _served_by(company, handled, SERVED))
    try:
        page.goto(f"{ORIGIN}/{URL}&columns={by}")
        page.wait_for_function("window.App && document.readyState === 'complete'")
        page.evaluate(
            "() => { const s = document.getElementById('splash'); if (s) s.classList.add('hidden'); }"
        )
        page.wait_for_selector("#report-content table.pivot-grid")
        settle(page, handled)
        before = page.evaluate(NET_IN_VIEW)
        box = page.locator("#grid-scroll").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        for _ in range(30):
            page.mouse.wheel(0, 400)
        page.wait_for_timeout(300)
        after = page.evaluate(NET_IN_VIEW)
    finally:
        page.close()

    assert before["room"] > 0, before  # the dialog has to scroll on this window
    assert after["scrolled"] > 0, after
    assert after["net"] <= after["dialog"], after
