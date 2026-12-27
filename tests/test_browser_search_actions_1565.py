import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_keyboard import _no_splash  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401
    ORIGIN,
    _open,
    _served_by,
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)


def test_search_actions_and_records(browser, company):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        page.keyboard.press("Control+k")
        search = page.locator("#global-search")
        assert search.evaluate("el => el === document.activeElement")
        with page.expect_response(lambda r: "/api/search?q=invoice" in r.url):
            search.fill("invoice")
            results = page.locator("#search-results")
            hits = results.locator(".search-item")
            assert "Invoices" in hits.all_text_contents()
            assert "Create Invoice" in hits.all_text_contents()
            page.keyboard.press("ArrowDown")

        settle(page, handled)
        assert page.evaluate("document.activeElement.textContent") == "Invoices"
        page.keyboard.press("Enter")
        page.wait_for_url("**/#/invoices")
        settle(page, handled)
        search.fill("enter bill")
        search.press("ArrowDown")
        page.keyboard.press("Enter")
        page.locator("#modal-body form").wait_for(timeout=5000)
        page.evaluate("closeModal()")
        search.fill("Harbor")
        results.locator(".search-item[tabindex]").first.wait_for(timeout=5000)
        search.press("ArrowDown")
        page.keyboard.press("Escape")
        assert results.is_hidden()
        assert search.evaluate("el => el === document.activeElement")
    finally:
        page.close()


def test_permissions_are_rechecked(browser, company):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        search = page.locator("#global-search")
        search.fill("enter bill")
        page.evaluate("App.setRole('readonly')")
        page.locator("#search-results").get_by_text("Enter Bill", exact=True).click()
        settle(page, handled)
        assert page.locator("#modal-overlay").is_hidden()
        page.evaluate("App.toggleTheme()")
        labels = page.evaluate("App.searchCommands().map(c => c.label)")
        assert "Bills" in labels and "Toggle Sidebar" in labels
        assert not set(labels).intersection(
            {
                "Enter Bill",
                "Create Invoice",
                "Receive Payment",
                "Audit Log",
                "Employees",
                "Quick Entry",
            }
        )
        page.evaluate(
            """App.applyHiddenMenu({hidden_menu: JSON.stringify(['bills'])})"""
        )
        search.fill("bills")
        assert (
            "Bills"
            not in page.locator("#search-results .search-item").all_text_contents()
        )
    finally:
        page.close()


@pytest.mark.parametrize(
    "failed,dismiss",
    [(False, "escape"), (True, "escape"), (False, "outside")],
)
def test_late_response_keeps_search_closed(browser, company, failed, dismiss):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        page.evaluate("""() => {
            const get = API.get.bind(API);
            API.get = url => url.startsWith('/search?')
                ? new Promise((resolve, reject) => {
                    window.reply = failed => failed ? reject(new Error("Offline")) : resolve({});
                    document.body.dataset.waiting = 'yes';
                }) : get(url);
        }""")
        search = page.locator("#global-search")
        search.fill("toggle")
        page.locator('body[data-waiting="yes"]').wait_for(timeout=5000)
        if dismiss == "escape":
            search.press("Escape")
        else:
            page.locator("#page-content h2").first.click(timeout=5000)
        assert page.locator("#search-results").is_hidden()
        page.evaluate("failed => window.reply(failed)", failed)
        assert page.locator("#search-results").is_hidden()
    finally:
        page.close()


def test_no_results_and_local_actions_during_an_outage(browser, company):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        page.evaluate("App.setRole('readonly')")
        search = page.locator("#global-search")
        results = page.locator("#search-results")
        search.fill("no-such-record-1565")
        results.get_by_text("No results", exact=True).wait_for(timeout=5000)

        page.route("**/api/search?*", lambda route: route.abort())
        search.fill("toggle")
        search.press("ArrowDown")
        results.get_by_text("Record search unavailable").wait_for(timeout=5000)
        assert results.locator(".search-item:focus").inner_text() == "Toggle Dark Mode"
        theme = page.locator("html").get_attribute("data-theme")
        page.keyboard.press("Enter")
        assert page.locator("html").get_attribute("data-theme") == (
            "light" if theme == "dark" else "dark"
        )
        assert results.is_hidden()
        sidebar = page.locator("#sidebar")
        assert sidebar.is_visible()
        search.fill("toggle sidebar")
        results.get_by_text("Toggle Sidebar").click()
        assert sidebar.is_hidden()
        assert search.input_value() == ""
        assert results.is_hidden()
    finally:
        page.close()


def test_sidebar_links_without_fast_rack_entries(browser, company):
    """A new sidebar screen may appear before it has a toolbar shortcut."""
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        page.evaluate("""() => {
            document.querySelector('#sidebar .nav-links').insertAdjacentHTML('beforeend', `
                <li><a class="nav-link" data-page="sample" href="#/sample">Sample report</a></li>
                <li data-write><a class="nav-link" data-page="add" href="#/add">Sample entry</a></li>
                <li><a class="nav-link" data-page="empty" href="#/empty"> </a></li>
            `);
        }""")
        labels = page.evaluate("App.searchCommands().map(c => c.label)")
        assert "Sample report" in labels and "Sample entry" in labels
        assert "" not in labels
        page.evaluate("App.setRole('readonly')")
        page.locator("#global-search").fill("sample")
        assert page.locator("#search-results [role=button]").all_text_contents() == [
            "Sample report"
        ]
    finally:
        page.close()


def test_close_search_before_app_loads(browser, company):
    """The shared utility loads before app.js and can clear a restored query."""
    page = browser.new_page()
    try:
        page.route("**/*", _served_by(company, [], {}))
        page.set_content(
            '<input id="global-search" value="report"><div id="search-results"></div>'
            f'<script src="{ORIGIN}/static/js/utils.js"></script>'
        )
        page.evaluate("closeSearchDropdown()")
        assert page.locator("#global-search").input_value() == ""
        assert page.locator("#search-results").get_attribute("class") == "hidden"
    finally:
        page.close()


def _hits(page):
    return page.locator("#search-results .search-item").all_text_contents()


def test_records_come_before_screens_and_actions(browser, company):
    """Down then Enter opens the record typed for, not a screen whose name
    happens to hold the letters."""
    r = company.post("/api/customers", json={"name": "Charter Harbor Events"})
    assert r.status_code == 201, r.text
    customer = r.json()["id"]
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/invoices")
        search = page.locator("#global-search")
        found = page.locator("#search-records").get_by_text("Charter Harbor Events")

        search.fill("har")
        found.wait_for(timeout=5000)
        assert not {"Chart of Accounts", "CC Charges"} & set(_hits(page))

        search.fill("cha")
        page.locator("#search-commands").get_by_text("CC Charges").wait_for(
            timeout=5000
        )
        found.wait_for(timeout=5000)
        settle(page, handled)
        hits = _hits(page)
        assert {"Chart of Accounts", "CC Charges"} <= set(hits)
        assert hits.index("Charter Harbor Events") < hits.index("CC Charges")
        headings = page.locator("#search-results .search-section").all_text_contents()
        assert headings[0] == "Customers" and headings[-1] == "Screens"
        search.fill("charter")
        page.wait_for_function(
            """() => document.querySelector('#search-records .search-item')
                ?.textContent === 'Charter Harbor Events'""",
            timeout=5000,
        )
        search.press("ArrowDown")
        page.keyboard.press("Enter")
        page.wait_for_url(f"**/#/customers/{customer}")

        matches = """([label, typed]) => App.searchCommandMatches(label, typed)"""
        for label, typed, expected in [
            ("CSV Import/Export", "exp", True),
            ("Chart of Accounts", "acc cha", True),
            ("Chart of Accounts", "hart", False),
            ("Items & Services", "&&", False),
        ]:
            assert page.evaluate(matches, [label, typed]) is expected, (label, typed)
    finally:
        page.close()


def test_the_last_records_stay_until_the_next_arrive(browser, company):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        page.evaluate("""() => {
            const get = API.get.bind(API);
            const row = (id, name) => ({id, name});
            window.answers = [];
            API.get = url => url.startsWith('/search?')
                ? new Promise((resolve, reject) => answers.push({
                    found: (...names) => resolve({customers: names.map((n, i) => row(i + 1, n))}),
                    fail: () => reject(new Error('Offline')),
                }))
                : get(url);
        }""")
        search = page.locator("#global-search")
        results = page.locator("#search-results")
        asked = "n => answers.length === n"

        search.fill("ja")
        page.wait_for_function(asked, arg=1)
        assert results.is_hidden()
        page.evaluate("answers[0].found('Jade Supply', 'Jasper Works')")
        results.get_by_text("Jasper Works").wait_for(timeout=5000)

        # the next letter: the same list, and Down goes into it at once
        search.press_sequentially("s")
        assert _hits(page) == ["Jade Supply", "Jasper Works"]
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowDown")
        page.wait_for_function(asked, arg=2)
        focused = "document.activeElement.textContent || document.activeElement.id"
        assert page.evaluate(focused) == "Jasper Works"
        # found again, it keeps the keyboard; gone, the box has it back
        page.evaluate("answers[1].found('Jade Supply', 'Jasper Works', 'Jasmine')")
        results.get_by_text("Jasmine").wait_for(timeout=5000)
        assert page.evaluate(focused) == "Jasper Works"
        page.keyboard.press("ArrowUp")
        page.evaluate("App.globalSearch('jasm')")
        page.wait_for_function(asked, arg=3)
        page.evaluate("answers[2].found()")
        results.get_by_text("No results").wait_for(timeout=5000)
        assert page.evaluate("document.activeElement.id") == "global-search"

        # a screen found clears "No results"; a failed search clears the records
        search.fill("cust")
        assert "No results" not in _hits(page) and "Customers" in _hits(page)
        page.wait_for_function(asked, arg=4)
        page.evaluate("answers[3].found('Custom Millwork')")
        results.get_by_text("Custom Millwork").wait_for(timeout=5000)
        search.fill("custo")
        page.wait_for_function(asked, arg=5)
        page.evaluate("answers[4].fail()")
        results.get_by_text("Record search unavailable").wait_for(timeout=5000)
        assert _hits(page) == ["Customers"]

        # a list that was closed does not come back with the next search
        page.evaluate("App.showSearchRecords('<div class=\"search-item\">Old</div>')")
        search.press("Escape")
        search.fill("zz")
        assert results.is_hidden()
    finally:
        page.close()


def test_shortcuts_work_after_choosing_a_screen(browser, company):
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        _visit(page, handled, "#/customers")
        search = page.locator("#global-search")
        search.fill("chart")
        search.press("ArrowDown")
        page.keyboard.press("Enter")
        page.wait_for_url("**/#/accounts")
        settle(page, handled)
        assert page.evaluate("document.activeElement === document.body")
        page.keyboard.press("Alt+h")
        page.wait_for_url("**/#/")
        settle(page, handled)

        search.fill("vendors")
        page.locator("#search-commands").get_by_text("Vendors", exact=True).click()
        page.wait_for_url("**/#/vendors")
        settle(page, handled)
        page.keyboard.press("Alt+n")
        page.locator("#modal-body form").wait_for(timeout=5000)
    finally:
        page.close()
