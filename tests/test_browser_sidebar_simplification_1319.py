"""Sidebar simplification (#1319), in playwright's Chromium on the bakery's
books of tests/test_theme_contrast.py:

- the sidebar has six sections; Manage and Interop are gone, and the pages
  they and Banking held sit where the decision put them (Employees and
  Payroll under Payroll & HR; Items & Services, Fixed Assets and Opening
  Balances under Accounting; Migrate Data, Interoperability and CSV
  Import/Export under System);
- Recurring Invoices has no entry of its own: its address still opens its
  page, with Memorized Transactions lit (and its section opened), each page
  links to the other, and a Fast Rack button for it still goes there;
- a company that hid the whole Manage or Interop section keeps those pages
  hidden, and Settings → Sidebar offers them unticked and saves them as
  pages;
- a section that is still there, hidden whole before the move, hides the
  pages it held then and not the ones that moved in; hidden since, it is the
  whole section; Memorized Transactions hidden before the move, with
  Recurring Invoices shown, shows again as the way to it;
- a read-only and a bookkeeper's sign-in are offered what they were, in the
  new places; a nonprofit's pages are under Accounting as before.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import json

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_readonly_browser import (  # noqa: E402
    _keeper,
    _reader,
    _signed_in,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)

SECTIONS = [
    "Customers & Sales",
    "Vendors & Payables",
    "Payroll & HR",
    "Banking",
    "Accounting",
    "System",
]
# where the decision put each page it moved, and its neighbours that stayed
PLACED = {
    "Customers & Sales": ["invoices", "quick-entry", "payments", "collections"]
    + ["memorized", "batch-payments"],
    "Payroll & HR": ["employees", "payroll", "hr-onboarding", "hr-time-entries"],
    "Banking": ["banking", "bank-rules", "deposits", "cc-charges"],
    "Accounting": ["accounts", "items", "journal", "fixed-assets"]
    + ["opening-balances", "reports", "tax"],
    "System": ["settings", "audit", "companies", "migrate", "iif", "csv"],
}

# the sections shown, each with the pages it shows, in order
SIDEBAR = """() => { const out = []; let cur = null;
    for (const li of document.querySelectorAll('#sidebar .nav-links > li')) {
        if (li.classList.contains('nav-section')) {
            cur = { name: li.textContent.trim(), shown: li.getClientRects().length > 0, pages: [] };
            out.push(cur);
            continue;
        }
        const a = li.querySelector('.nav-link[data-page]');
        if (a && cur && a.getClientRects().length) cur.pages.push(a.dataset.page);
    }
    return out.filter(s => s.shown).map(s => [s.name, s.pages]); }"""
ACTIVE = """() => [...document.querySelectorAll('#sidebar .nav-link.active')]
    .map(a => a.dataset.page)"""
HEADING = (
    "() => (document.querySelector('#page-content h2, #page-content h3') || {})"
    ".textContent || ''"
)
BOXES = """() => Object.fromEntries([...document.querySelectorAll('#hidden-menu-choices input[data-show-menu]')]
    .map(b => [b.dataset.showMenu, b.checked]))"""


def _sidebar(page):
    return {name: pages for name, pages in page.evaluate(SIDEBAR)}


def _hash(page):
    return page.evaluate("location.hash")


def _click_to(page, handled, selector, address):
    page.click(selector)
    page.wait_for_function("(h) => location.hash === h", arg=address)
    settle(page, handled)


def _heading(page, handled, text):
    """The page's heading, once the page at the new address is drawn. The
    address changes before the page is: its heading is still the last
    page's until the lists it waits for have come back, which a quiet
    moment did not always outlast on a slow runner."""
    settle(page, handled)
    page.wait_for_function(
        "(t) => ((document.querySelector('#page-content h2, #page-content h3') || {})"
        ".textContent || '').trim() === t",
        arg=text,
    )
    return page.evaluate(HEADING).strip()


def test_the_sections_and_where_each_moved_page_sits(browser, company, books):
    page, handled = _open_at(browser, company, "#/customers")
    try:
        shown = _sidebar(page)
        assert list(shown) == SECTIONS
        for section, pages in PLACED.items():
            assert [p for p in shown[section] if p in pages] == pages, section
        everywhere = [p for pages in shown.values() for p in pages]
        assert len(everywhere) == len(set(everywhere))
        assert "recurring" not in everywhere
        assert not page.evaluate(
            "() => !!document.querySelector('#sidebar a[href=\"#/recurring\"]')"
        )
        # a moved page opens from the sidebar at the address it always had,
        # and is the one lit
        for name, address in (
            ("items", "#/items"),
            ("fixed-assets", "#/fixed-assets"),
            ("csv", "#/csv"),
            ("employees", "#/employees"),
        ):
            _click_to(page, handled, f'#sidebar .nav-link[data-page="{name}"]', address)
            assert page.evaluate(ACTIVE) == [name]
    finally:
        page.close()


def test_recurring_invoices_is_reached_from_memorized_transactions(
    browser, company, books
):
    page, handled = _open_at(browser, company, "#/customers")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        # the section folded and kept folded: the old address opens it
        page.evaluate(
            "() => App.toggleSection(document.querySelector('#sidebar li[data-section=\"Banking\"]'))"
        )
        _visit(page, handled, "#/banking")
        page.evaluate(
            "() => App.toggleSection(document.querySelector('#sidebar li[data-section=\"Customers & Sales\"]'))"
        )
        _visit(page, handled, "#/recurring")
        assert _hash(page) == "#/recurring"
        assert _heading(page, handled, "Recurring Invoices") == "Recurring Invoices"
        assert page.evaluate(ACTIVE) == ["memorized"]
        assert page.locator('#sidebar .nav-link[data-page="memorized"]').is_visible()
        assert page.locator("#page-content table tbody tr").count() == 1
        # each page links to the other
        _click_to(page, handled, "#rec-memorized-note a", "#/memorized")
        assert (
            _heading(page, handled, "Memorized Transactions")
            == "Memorized Transactions"
        )
        assert page.evaluate(ACTIVE) == ["memorized"]
        link = page.locator("#mem-recurring-link")
        assert link.inner_text().strip() == "Recurring Invoices"
        # the recurring invoice is on this page's list too
        assert page.locator('#mem-table tr[data-kind="invoice"]').count() == 1
        link.focus()
        page.keyboard.press("Enter")
        page.wait_for_function("() => location.hash === '#/recurring'")
        # the address changes before the page is drawn, and on a busy runner
        # the quiet settle() waits for can come before the page's first
        # request: wait for the page itself (it failed twice in CI reading
        # the heading of the page it had just left)
        page.wait_for_function(f"() => ({HEADING})().trim() === 'Recurring Invoices'")
        settle(page, handled)
        assert _heading(page, handled, "Recurring Invoices") == "Recurring Invoices"
        # Back returns to Memorized Transactions
        page.go_back()
        page.wait_for_function("() => location.hash === '#/memorized'")
        settle(page, handled)
        # its Fast Rack button still goes to its page
        page.evaluate(
            "() => { FastRack.items = ['home', 'recurring']; FastRack.render(); }"
        )
        _click_to(page, handled, '#fast-rack [data-rack-id="recurring"]', "#/recurring")
        assert _heading(page, handled, "Recurring Invoices") == "Recurring Invoices"
        assert errors == []
    finally:
        page.evaluate("() => localStorage.removeItem('slowbooks-sidebar-folded')")
        page.close()


def test_a_hidden_retired_section_keeps_its_pages_hidden(browser, company, books):
    company.put(
        "/api/settings",
        json={"hidden_menu": json.dumps(["section:Manage", "section:Interop"])},
    )
    gone = ["items", "employees", "payroll", "iif", "csv"]
    page, handled = _open_at(browser, company, "#/settings")
    try:
        shown = _sidebar(page)
        everywhere = [p for pages in shown.values() for p in pages]
        assert not set(gone) & set(everywhere)
        # the rest of the sections they moved into is still there
        assert list(shown) == SECTIONS
        assert "hr-time-entries" in shown["Payroll & HR"]
        assert {"accounts", "fixed-assets"} <= set(shown["Accounting"])
        assert "migrate" in shown["System"]
        # Settings offers them, unticked, and saves them as pages
        page.click("#settings-tab-preferences")
        page.wait_for_selector("#hidden-menu-choices input[data-show-menu]")
        boxes = page.evaluate(BOXES)
        assert {k: boxes[k] for k in gone} == {k: False for k in gone}
        assert "section:Manage" not in boxes and "section:Interop" not in boxes
        assert boxes["section:Accounting"] is True and boxes["accounts"] is True
        page.check('#hidden-menu-choices input[data-show-menu="items"]')
        page.click("#settings-save-btn")
        page.wait_for_function(
            "() => !document.getElementById('settings-save-btn').disabled"
        )
        settle(page, handled)
        stored = json.loads(company.get("/api/settings").json()["hidden_menu"])
        assert sorted(stored) == sorted(set(gone) - {"items"})
        assert "items" in _sidebar(page)["Accounting"]
    finally:
        page.close()
        company.put("/api/settings", json={"hidden_menu": "[]"})


LAYOUT_MARK = "() => App.HIDDEN_MENU_LAYOUT"


def test_a_section_hidden_before_the_move_hides_what_it_held_then(
    browser, company, books
):
    """Payroll & HR and Banking hidden whole by an earlier version: the HR
    pages and Banking stay hidden, with the three pages that left Banking;
    Employees and Payroll, then under Manage, stay shown."""
    company.put(
        "/api/settings",
        json={"hidden_menu": json.dumps(["section:Payroll & HR", "section:Banking"])},
    )
    left_banking = ["fixed-assets", "opening-balances", "migrate"]
    page, handled = _open_at(browser, company, "#/settings")
    try:
        shown = _sidebar(page)
        # Union Payroll (#1654, on in the bakery's books) came after the
        # move: a newcomer to the section, so it stays shown as they do
        assert shown["Payroll & HR"] == [
            "employees",
            "payroll",
            "hr-union",
            "hr-local-tax",
        ]
        assert "Banking" not in shown
        everywhere = {p for pages in shown.values() for p in pages}
        assert not everywhere & set(left_banking)
        assert "items" in shown["Accounting"]
        assert {"iif", "csv"} <= set(shown["System"])
        # Settings says the same: the section ticked, its old pages unticked
        page.click("#settings-tab-preferences")
        page.wait_for_selector("#hidden-menu-choices input[data-show-menu]")
        boxes = page.evaluate(BOXES)
        assert boxes["section:Payroll & HR"] is True
        assert boxes["employees"] is True and boxes["payroll"] is True
        assert boxes["hr-time-entries"] is False and boxes["hr-pto"] is False
        assert boxes["section:Banking"] is False
        assert {k: boxes[k] for k in left_banking} == {k: False for k in left_banking}
        # now the whole Payroll & HR section, as it is today
        page.uncheck(
            '#hidden-menu-choices input[data-show-menu="section:Payroll & HR"]'
        )
        page.click("#settings-save-btn")
        page.wait_for_function(
            "() => !document.getElementById('settings-save-btn').disabled"
        )
        settle(page, handled)
        stored = json.loads(company.get("/api/settings").json()["hidden_menu"])
        assert page.evaluate(LAYOUT_MARK) in stored
        assert {"section:Payroll & HR", "section:Banking", *left_banking} <= set(stored)
        shown = _sidebar(page)
        assert "Payroll & HR" not in shown and "Banking" not in shown
    finally:
        page.close()
    # and it is still the whole section at the next start
    page, handled = _open_at(browser, company, "#/customers")
    try:
        shown = _sidebar(page)
        assert "Payroll & HR" not in shown and "Banking" not in shown
        everywhere = {p for pages in shown.values() for p in pages}
        assert not everywhere & {"employees", "payroll", *left_banking}
    finally:
        page.close()
        company.put("/api/settings", json={"hidden_menu": "[]"})


def test_memorized_hidden_before_the_move_still_leads_to_recurring(
    browser, company, books
):
    company.put("/api/settings", json={"hidden_menu": json.dumps(["memorized"])})
    page, handled = _open_at(browser, company, "#/settings")
    try:
        # Recurring Invoices was shown: the entry that leads to it shows
        assert "memorized" in _sidebar(page)["Customers & Sales"]
        page.click("#settings-tab-preferences")
        page.wait_for_selector("#hidden-menu-choices input[data-show-menu]")
        boxes = page.evaluate(BOXES)
        assert boxes["memorized"] is True and "recurring" not in boxes
        # hidden from here on, it stays hidden
        page.uncheck('#hidden-menu-choices input[data-show-menu="memorized"]')
        page.click("#settings-save-btn")
        page.wait_for_function(
            "() => !document.getElementById('settings-save-btn').disabled"
        )
        settle(page, handled)
        stored = json.loads(company.get("/api/settings").json()["hidden_menu"])
        assert sorted(stored) == sorted(["memorized", page.evaluate(LAYOUT_MARK)])
        assert "memorized" not in _sidebar(page)["Customers & Sales"]
    finally:
        page.close()
    page, handled = _open_at(browser, company, "#/customers")
    try:
        assert "memorized" not in _sidebar(page)["Customers & Sales"]
    finally:
        page.close()
    # both hidden before the move: the entry stays hidden
    company.put(
        "/api/settings", json={"hidden_menu": json.dumps(["recurring", "memorized"])}
    )
    page, handled = _open_at(browser, company, "#/customers")
    try:
        assert "memorized" not in _sidebar(page)["Customers & Sales"]
    finally:
        page.close()
        company.put("/api/settings", json={"hidden_menu": "[]"})


def test_each_role_is_offered_what_it_was(browser, company, books, db_session):
    reader = _reader(company, db_session)
    keeper = _keeper(company, db_session)
    page, handled = _signed_in(browser, reader, "readonly")
    try:
        shown = _sidebar(page)
        everywhere = {p for pages in shown.values() for p in pages}
        # the pages that only enter things, the administrator's, the audit log
        assert not everywhere & {"opening-balances", "migrate", "quick-entry"}
        assert not everywhere & {"employees", "payroll", "audit"}
        assert {"items", "fixed-assets"} <= set(shown["Accounting"])
        assert {"settings", "companies", "iif", "csv"} <= set(shown["System"])
        assert "hr-time-entries" in shown["Payroll & HR"]
        assert "memorized" in shown["Customers & Sales"]
    finally:
        page.close()
    page, handled = _signed_in(browser, keeper, "bookkeeper")
    try:
        shown = _sidebar(page)
        everywhere = {p for pages in shown.values() for p in pages}
        assert not everywhere & {"employees", "payroll", "migrate"}
        assert {"items", "fixed-assets", "opening-balances"} <= set(shown["Accounting"])
        assert {"settings", "audit", "companies", "iif", "csv"} <= set(shown["System"])
        assert shown["Payroll & HR"][0] == "hr-time-entries"
        # Migrate Data, typed in, still says whose it is
        _visit(page, handled, "#/migrate")
        assert page.evaluate(HEADING).strip().endswith("is for administrators")
    finally:
        page.close()


def test_a_nonprofit_sees_its_pages_and_its_words(browser, company, books):
    company.put("/api/settings", json={"company_type": "nonprofit"})
    page, handled = _open_at(browser, company, "#/memorized")
    try:
        shown = _sidebar(page)
        assert list(shown) == ["Donors & Contributions"] + SECTIONS[1:]
        assert "memorized" in shown["Donors & Contributions"]
        accounting = shown["Accounting"]
        for name in ("releases", "functional-allocations", "items", "fixed-assets"):
            assert name in accounting, name
        assert page.locator("#mem-recurring-link").inner_text().strip() == (
            "Recurring Pledges"
        )
    finally:
        page.close()
        company.put("/api/settings", json={"company_type": "business"})
