"""Record search actions and Find on this screen (find.js), the desktop window's find bar, in
playwright's Chromium:

- Ctrl+F opens it in the desktop window with the cursor in its box; the
  query is the selected text when there is one.
- With no dialog open it finds what is drawn in the whole window: the
  top bar, the sidebar, the page and the status bar; not what is hidden,
  folded or written for a screen reader only. A line break is a space.
  A field's value counts, and the field is outlined.
- Each match gets a box laid over its text (#find-marks), the page
  untouched; the boxes sit on their text at any text size and follow a
  scroll. Enter, Shift+Enter, Ctrl+G and F3 step through them, wrapping.
- An amount is found however it is written ($, commas, parentheses).
- Over a dialog it finds in the dialog; Escape closes the bar and leaves
  the dialog open, and Tab stays among the bar's controls. It does not
  open over one of the app's small questions (askChoice), which keeps
  Escape, and one that comes up while it is open is not searched.
- The page changing under it is searched again, the bar left open.
- No matches offers the record search, which gets the query.

Skipped, as one module, where playwright or its Chromium is not installed.
The matching rules themselves are tests/js/find_on_screen.test.cjs.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    ORIGIN,
    _open,
    _served_by,
    settle,
    _visit,
    browser_fixture,
    company_fixture,
)
from tests.splash import NO_SPLASH  # noqa: E402

DESKTOP = (
    "() => { window.pywebview = { api: {} };"
    " window.dispatchEvent(new Event('pywebviewready')); }"
)
# A page whose words are known: a table of names and amounts, a field, a
# drop-down, and text that is on the page but not on the screen
PAGE = """() => {
    document.getElementById('page-content').innerHTML = `
        <h2>Vendors</h2>
        <table><tbody>
            <tr><td>Acme Supply</td><td>$1,234.50</td></tr>
            <tr><td>ACME Tools</td><td>(200.00)</td></tr>
            <tr><td><span>Ac</span><b>me</b> Parts</td><td>$12.00</td></tr>
        </tbody></table>
        <div hidden>Acme hidden</div>
        <div style="display:none">Acme undisplayed</div>
        <span class="visually-hidden">Acme for a screen reader</span>
        <details><summary>More</summary>Acme folded</details>
        <label>Memo <input id="memo" type="text" value="Paid acme in full"></label>
        <select id="pick"><option>Other</option><option selected>Acme Corp</option></select>
        <input type="password" value="acme">
        <div style="height: 2000px"></div>
        <p id="broken">Total<br>due now</p>
        <p id="far">Acme far below</p>`;
}"""
COUNT = "() => document.getElementById('find-count').textContent"
# The boxes drawn (a match across two text nodes is two), the current
# match's text when it is text, and whether the current box sits on it
HITS = """() => {
    const boxes = document.querySelectorAll('#find-marks .find-mark');
    const cur = document.querySelector('#find-marks .find-mark--current');
    const m = FindBar._matches[FindBar._index];
    let aligned = null;
    if (m && m.range && cur) {
        const a = cur.getBoundingClientRect(), b = m.parts[0].getClientRects()[0];
        aligned = ['left', 'top', 'width', 'height'].every(k => Math.abs(a[k] - b[k]) < 1.5);
    }
    return { all: boxes.length, current: m && m.range && cur ? [m.range.toString()] : [], aligned };
}"""
# Where each match is: the window's part it lies in
WHERE = """() => FindBar._matches.map(m => {
    const el = m.field || m.range.startContainer.parentElement;
    const part = el.closest('#topbar, #sidebar, #page-content, #statusbar, #modal, [aria-modal]');
    return part ? (part.id || part.getAttribute('role')) : null;
})"""
FIELD_HITS = """() => Object.fromEntries([...document.querySelectorAll('[data-find-hit]')]
    .map(el => [el.id, el.getAttribute('data-find-hit')]))"""
MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)


def _find(page, query):
    """The query typed into the open bar, searched"""
    page.fill("#find-input", query)
    page.wait_for_function(
        "(q) => FindBar._input.value === q && !FindBar._typing", arg=query
    )


@pytest.fixture(name="desk")
def desk_fixture(browser, company, books):
    page, handled = _open(browser, company)
    _visit(page, handled, "#/customers")
    page.evaluate(DESKTOP)
    page.evaluate(NO_SPLASH)
    page.evaluate(PAGE)
    yield page
    page.close()


def test_ctrl_f_opens_the_bar_and_finds_what_is_on_the_screen(desk):
    page = desk
    page.evaluate("() => document.activeElement.blur()")
    page.keyboard.press("Control+KeyF")
    assert page.evaluate("() => FindBar.isOpen()") is True
    assert page.evaluate("() => document.activeElement.id") == "find-input"
    _find(page, "acme")
    # three in the table (one across <span> and <b>), the memo, the
    # drop-down and the one far below; nothing hidden, folded, read only to
    # a screen reader or typed into a password box
    assert page.evaluate(COUNT) == "1 of 6"
    # boxes for the table's three ("Ac" and "me" are two), none for the one
    # out of sight below, the current one on its text
    assert page.evaluate(HITS) == {"all": 4, "current": ["Acme"], "aligned": True}
    assert page.evaluate(FIELD_HITS) == {"memo": "match", "pick": "match"}
    # the top bar, the sidebar and the status bar are searched too
    _find(page, "Sign Out")
    assert page.evaluate(COUNT) == "1 of 1"
    assert page.evaluate(WHERE) == ["topbar"]
    _find(page, "Bill Quick Entry")
    assert page.evaluate(WHERE) == ["topbar", "sidebar"]
    _find(page, "Ready")
    assert "statusbar" in page.evaluate(WHERE)
    # a line break is a space: "Total<br>due" is "Total due"
    _find(page, "total due")
    assert page.evaluate(COUNT) == "1 of 1"
    assert page.evaluate(WHERE) == ["page-content"]


def test_enter_shift_enter_ctrl_g_and_f3_step_through_the_matches(desk):
    page = desk
    page.evaluate("() => FindBar.open()")
    _find(page, "acme")
    page.keyboard.press("Enter")
    assert page.evaluate(COUNT) == "2 of 6"
    assert page.evaluate(HITS)["current"] == ["ACME"]
    page.keyboard.press("Enter")
    page.keyboard.press("Enter")
    assert page.evaluate(COUNT) == "4 of 6"
    # the memo field is the current match: outlined as such, no text range
    assert page.evaluate(FIELD_HITS) == {"memo": "current", "pick": "match"}
    assert page.evaluate(HITS)["current"] == []
    page.keyboard.press("Shift+Enter")
    assert page.evaluate(COUNT) == "3 of 6"
    # Ctrl+G and F3 from anywhere while the bar is open
    page.evaluate("() => document.activeElement.blur()")
    page.keyboard.press("Control+KeyG")
    assert page.evaluate(COUNT) == "4 of 6"
    page.keyboard.press("F3")
    page.keyboard.press("F3")
    assert page.evaluate(COUNT) == "6 of 6"
    # the far one was scrolled to
    assert page.evaluate(
        """() => { const r = document.getElementById('far').getBoundingClientRect();
            return r.top >= 0 && r.bottom <= window.innerHeight; }"""
    )
    page.keyboard.press("F3")
    assert page.evaluate(COUNT) == "1 of 6"  # wraps
    page.keyboard.press("Shift+F3")
    assert page.evaluate(COUNT) == "6 of 6"


def test_case_is_always_ignored_and_there_is_no_match_case(desk):
    page = desk
    page.evaluate("() => FindBar.open()")
    _find(page, "ACME")
    assert page.evaluate(COUNT) == "1 of 6"
    assert page.query_selector("[data-find='case']") is None
    assert page.evaluate(
        "() => [...document.querySelectorAll('#find-bar button')].map(b => b.dataset.find)"
    ) == ["prev", "next", "close", "records"]


def test_an_amount_is_found_however_it_is_written(desk):
    page = desk
    page.evaluate("() => FindBar.open()")
    _find(page, "1234.5")
    assert page.evaluate(COUNT) == "1 of 1"
    assert page.evaluate(HITS)["current"] == ["1,234.5"]
    _find(page, "-200")
    assert page.evaluate(COUNT) == "1 of 1"
    assert page.evaluate(HITS)["current"] == ["(200"]


def test_the_selected_text_is_the_query(desk):
    page = desk
    page.evaluate("""() => { const td = document.querySelector('#page-content td');
            const r = document.createRange(); r.selectNodeContents(td);
            const s = getSelection(); s.removeAllRanges(); s.addRange(r); }""")
    page.keyboard.press("Control+KeyF")
    assert page.input_value("#find-input") == "Acme Supply"
    assert page.evaluate(COUNT) == "1 of 1"


def test_over_a_dialog_it_finds_in_the_dialog_and_escape_closes_only_the_bar(
    desk,
):
    page = desk
    page.evaluate(
        "() => openModal('Acme dialog', '<p>Hello acme</p><button type=\"button\" id=\"ok\">OK</button>')"
    )
    page.wait_for_function(MODAL_SHOWN)
    page.focus("#ok")
    page.keyboard.press("Control+KeyF")
    _find(page, "acme")
    # the title and the body, not the page beneath
    assert page.evaluate(COUNT) == "1 of 2"
    # Tab stays among the bar's controls, not the dialog's trap
    for _ in range(6):
        page.keyboard.press("Tab")
        assert page.evaluate(
            "() => document.getElementById('find-bar').contains(document.activeElement)"
        )
    page.focus("#find-input")
    page.keyboard.press("Escape")
    assert page.evaluate("() => FindBar.isOpen()") is False
    assert page.evaluate(MODAL_SHOWN) is True
    # back where it was, highlights gone
    assert page.evaluate("() => document.activeElement.id") == "ok"
    assert page.evaluate(HITS) == {"all": 0, "current": [], "aligned": None}
    # the next Escape closes the dialog, as ever
    page.keyboard.press("Escape")
    assert page.evaluate(MODAL_SHOWN) is False


def test_a_dialog_opening_and_closing_changes_what_is_searched(desk):
    page = desk
    page.evaluate("() => FindBar.open()")
    _find(page, "acme")
    assert page.evaluate(COUNT) == "1 of 6"
    page.evaluate("() => openModal('A dialog', '<p>acme</p>')")
    page.wait_for_function(
        "() => document.getElementById('find-count').textContent === '1 of 1'"
    )
    page.evaluate("() => closeModal()")
    page.wait_for_function(
        "() => document.getElementById('find-count').textContent.endsWith('of 6')"
    )
    assert page.evaluate("() => FindBar.isOpen()") is True


def test_the_page_changing_is_searched_again_holding_the_place(desk):
    page = desk
    page.evaluate("() => FindBar.open()")
    _find(page, "acme")
    page.keyboard.press("Enter")
    assert page.evaluate(COUNT) == "2 of 6"
    # a row added above: the bar stays on ACME Tools, now the third
    page.evaluate(
        """() => document.querySelector('#page-content tbody')
            .insertAdjacentHTML('afterbegin', '<tr><td>Acme New</td><td>$1.00</td></tr>')"""
    )
    page.wait_for_function(
        "() => document.getElementById('find-count').textContent === '3 of 7'"
    )
    assert page.evaluate(HITS)["current"] == ["ACME"]
    # typing in a field is a change too
    page.fill("#memo", "nothing here")
    page.wait_for_function(
        "() => document.getElementById('find-count').textContent.endsWith('of 6')"
    )


def test_no_matches_offers_the_record_search_with_the_query(desk):
    page = desk
    page.evaluate("() => FindBar.open()")
    _find(page, "zebra")
    assert page.evaluate(COUNT) == "No matches"
    assert page.is_visible(".find-empty")
    assert page.is_visible(".find-records")
    page.click(".find-records")
    assert page.evaluate("() => FindBar.isOpen()") is False
    assert page.evaluate("() => document.activeElement.id") == "global-search"
    assert page.input_value("#global-search") == "zebra"
    # over a dialog the record search is out of reach, so not offered
    page.evaluate("() => openModal('A dialog', '<p>Hello</p>')")
    page.wait_for_function(MODAL_SHOWN)
    page.evaluate("() => FindBar.open()")
    _find(page, "zebra")
    assert page.is_visible(".find-empty")
    assert not page.is_visible(".find-records")


def test_the_boxes_sit_on_their_text_at_any_text_size_and_follow_a_scroll(desk):
    page = desk
    for size in ("125", "150"):
        page.evaluate(
            "(s) => document.documentElement.setAttribute('data-text-size', s)", size
        )
        page.evaluate("() => FindBar.open()")
        _find(page, "acme")
        assert page.evaluate(HITS)["aligned"] is True, size
    page.evaluate("() => document.documentElement.removeAttribute('data-text-size')")
    page.evaluate("() => FindBar.search({})")
    # the far one, scrolled to: its box comes with it
    for _ in range(5):
        page.keyboard.press("Enter")
    assert page.evaluate(COUNT) == "6 of 6"
    assert page.evaluate(HITS) == {
        "all": 1,
        "current": ["Acme"],
        "aligned": True,
    }
    # scrolled away by hand: the box goes out of sight with its text
    page.evaluate("() => { document.getElementById('content').scrollTop = 0; }")
    page.wait_for_function(
        "() => !document.querySelector('#find-marks .find-mark--current')"
    )


def test_not_over_one_of_the_apps_small_questions_which_keeps_escape(desk):
    page = desk
    ask = """() => { window._asked = askChoice({ title: 'Remove Acme?',
        message: 'Acme Supply will be removed.', yes: 'Remove', no: 'Keep' }); }"""
    page.evaluate(ask)
    page.wait_for_selector("[role='alertdialog']")
    # Ctrl+F over the question opens nothing; Escape still answers it
    page.keyboard.press("Control+KeyF")
    assert page.evaluate("() => !!window.FindBar && FindBar.isOpen()") is False
    page.keyboard.press("Escape")
    assert page.evaluate("async () => await window._asked") is False
    # a question that comes up while the bar is open is not searched, and
    # Escape answers it, leaving the bar open
    page.evaluate("() => FindBar.open()")
    _find(page, "acme")
    assert page.evaluate(COUNT) == "1 of 6"
    page.evaluate(ask)
    page.wait_for_selector("[role='alertdialog']")
    page.evaluate("() => FindBar.search({ keepPlace: true })")
    assert page.evaluate(COUNT).endswith("of 6")
    page.keyboard.press("Escape")
    assert page.evaluate("async () => await window._asked") is False
    assert page.evaluate("() => FindBar.isOpen()") is True


def test_search_actions_and_records(browser, company):
    page, handled = _open(browser, company)
    try:
        page.evaluate(NO_SPLASH)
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
        page.evaluate(NO_SPLASH)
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
        page.evaluate(NO_SPLASH)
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
        page.evaluate(NO_SPLASH)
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
        page.evaluate(NO_SPLASH)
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
        page.evaluate(NO_SPLASH)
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
        page.evaluate(NO_SPLASH)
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
        page.evaluate(NO_SPLASH)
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
