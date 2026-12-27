"""A list row opens on a double-click and on Enter, in a real browser (#1317).

The page is the real index.html with the real scripts and stylesheets; the
API answers from the fixtures below (as tests/test_browser_ui.py's). Vendor
Credits is driven whole: its row had no way to open, and has a View button
now, which a double-click and Enter use. On Invoices (View and Edit) and
Items (Edit alone) the page's own functions are listened to, so what a
double-click calls is told apart from what the row's other buttons call. A
bank register's rows and a transaction report's lines are drawn by the
page's own functions (BankingPage._memoCell and _editButton, TxnEdit.button)
and opened by the link the list names (the review of #1335). Credit Card
Charges has View now, and a Collections row opens its invoice. A list's rows
are one Tab stop, its selected row (its first while none is), on two pages
and in a dialog (the owner's review)."""

import json
from urllib.parse import urlsplit

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_ui import API as BASE_API  # noqa: E402
from tests.test_browser_ui import ORIGIN, ROOT  # noqa: E402
from tests.test_theme_contrast import browser_fixture, new_page  # noqa: E402,F401

CREDIT = {
    "id": 1,
    "credit_number": "VC-0001",
    "vendor_name": "Tidewater Flour Supply",
    "date": "2026-10-02",
    "ref_number": "RMA-88",
    "status": "issued",
    "total": 120.0,
    "amount_applied": 0,
    "balance_remaining": 120.0,
    "lines": [
        {"description": "Returned sacks", "quantity": 4, "rate": 30, "amount": 120}
    ],
}
VOIDED = {**CREDIT, "id": 2, "credit_number": "VC-0002", "status": "void"}
API = {
    **BASE_API,
    "/api/vendor-credits": [
        CREDIT,
        VOIDED,
        {**CREDIT, "id": 3, "credit_number": "VC-0003"},
    ],
    "/api/vendor-credits/1": CREDIT,
    "/api/vendor-credits/2": VOIDED,
    "/api/invoices": [
        {
            "id": 11,
            "invoice_number": "1011",
            "customer_name": "Salt & Pine Catering Co.",
            "date": "2026-10-01",
            "due_date": "2026-10-16",
            "status": "sent",
            "total": 50,
            "balance_due": 50,
        },
        {
            "id": 12,
            "invoice_number": "1012",
            "customer_name": "Salt & Pine Catering Co.",
            "date": "2026-10-03",
            "due_date": "2026-10-18",
            "status": "draft",
            "total": 75,
            "balance_due": 75,
        },
    ],
    "/api/cc-charges": [
        {
            "id": 41,
            "date": "2026-10-05",
            "description": "Harbor Hardware",
            "account_name": "Supplies",
            "card_account_name": "Business Card",
            "reference": "R-7",
            "amount": 42.5,
            "status": "posted",
        },
        {
            "id": 42,
            "date": "2026-10-06",
            "description": "Harbor Hardware",
            "account_name": "Supplies",
            "card_account_name": "Business Card",
            "reference": "R-8",
            "amount": 9.0,
            "status": "void",
        },
    ],
    "/api/journal/41": {
        "id": 41,
        "date": "2026-10-05",
        "description": "CC Charge: Harbor Hardware",
        "reference": "R-7",
        "source_type": "cc_charge",
        "voided": False,
        "total_debit": 42.5,
        "total_credit": 42.5,
        "lines": [
            {"account_id": 5, "account_name": "Supplies", "debit": 42.5, "credit": 0},
            {
                "account_id": 6,
                "account_name": "Business Card",
                "debit": 0,
                "credit": 42.5,
            },
        ],
    },
    "/api/items": [
        {"id": 1, "name": "Sourdough Loaf", "item_type": "product", "rate": 8.5},
        {"id": 2, "name": "Delivery", "item_type": "service", "rate": 15},
    ],
}

TITLE = "() => document.getElementById('modal-title').textContent"
MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)
MODAL_GONE = (
    "() => document.getElementById('modal-overlay').classList.contains('hidden')"
)
ROW_OF_FOCUS = (
    "() => { const a = document.activeElement;"
    " return a && a.tagName === 'TR' ? a.cells[0].textContent.trim() : null; }"
)
# the page's list's selected row (a list has one at most)
SELECTED = """() => { const drawn = [...document.querySelectorAll('#page-content tbody tr.row-selected')];
    if (drawn.length > 1) return 'astray';
    return drawn.length ? drawn[0].cells[0].textContent.trim() : null; }"""
# the page's list's rows that carry a tabindex, by their first cell
STOPS = """() => [...document.querySelectorAll('#page-content tbody tr[tabindex]')]
    .map(r => [r.cells[0].textContent.trim(), r.getAttribute('tabindex')])"""
# the focused row's first cell's shadow, and whether it draws the keyboard's ring
RING = """() => { const a = document.activeElement;
    return { row: a.tagName === 'TR', visible: a.matches(':focus-visible'),
             shadow: getComputedStyle(a.cells[0]).boxShadow,
             outline: getComputedStyle(a).outlineStyle }; }"""
# what the page was asked to open, in place of the dialogs themselves
LISTEN = """() => { window.__opened = [];
    for (const [page, calls] of [[InvoicesPage, ['view', 'showForm']], [ItemsPage, ['showForm']]]) {
        for (const call of calls) page[call] = (id) => { window.__opened.push([call, id]); };
    } }"""
OPENED = "() => window.__opened.splice(0)"


def _serve(route):
    url = urlsplit(route.request.url)
    if f"{url.scheme}://{url.netloc}" != ORIGIN:
        return route.abort()
    if url.path == "/":
        return route.fulfill(path=str(ROOT / "index.html"))
    if url.path.startswith("/static/"):
        f = ROOT / "app" / url.path.lstrip("/")
        return route.fulfill(path=str(f)) if f.is_file() else route.fulfill(status=404)
    return route.fulfill(
        status=200,
        content_type="application/json",
        body=json.dumps(API.get(url.path, [])),
    )


def _open(browser, page_hash, rows):
    page = new_page(browser, viewport={"width": 1280, "height": 800})
    page.route("**/*", _serve)
    page.goto(f"{ORIGIN}/{page_hash}")
    page.wait_for_function("window.App && document.readyState === 'complete'")
    page.click("#splash-dismiss")
    page.wait_for_selector(rows)
    return page


def _row(page, text):
    return page.locator("#page-content tbody tr", has_text=text)


def test_a_vendor_credit_opens_by_its_view_button_a_double_click_and_enter(browser):
    page = _open(browser, "#/vendor-credits", "#page-content tbody tr")
    try:
        # the row's own way in, named as every list's View is; a void credit has it too
        for number in ("VC-0001", "VC-0002"):
            assert _row(page, number).get_by_role("button", name="View").count() == 1
        _row(page, "VC-0002").get_by_role("button", name="View").click()
        page.wait_for_function(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Vendor Credit VC-0002"
        page.keyboard.press("Escape")
        page.wait_for_function(MODAL_GONE)

        # a double-click on the row's words opens the credit, at its address
        _row(page, "VC-0001").locator("td").nth(1).dblclick()
        page.wait_for_function(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Vendor Credit VC-0001"
        assert page.evaluate("() => location.hash") == "#/vendor-credits/1"
        assert page.evaluate("() => String(getSelection())") == ""
        page.keyboard.press("Escape")
        page.wait_for_function(MODAL_GONE)
        page.wait_for_selector("#page-content tbody tr")

        # one click selects the row and opens nothing; the row becomes the
        # list's Tab stop, and the focus stays where the click put it (the
        # page), so Tab goes on from the point clicked (2.22.0)
        _row(page, "VC-0002").locator("td").nth(1).click()
        assert page.evaluate(SELECTED) == "VC-0002"
        assert page.evaluate(MODAL_GONE)
        assert page.evaluate("() => document.activeElement === document.body")
        assert [r for r in page.evaluate(STOPS) if r[1] == "0"] == [["VC-0002", "0"]]
        # the selected row is drawn as one: the hovered row's ground, and a
        # line of the ring's color over and under it, which the row under
        # the pointer has not
        page.mouse.move(2, 2)
        drawn = page.evaluate(
            """() => { const r = document.querySelector('tr.row-selected');
                return [getComputedStyle(r).backgroundColor, getComputedStyle(r.cells[1]).boxShadow]; }"""
        )
        assert drawn[0] == "rgb(232, 240, 248)"
        assert "inset" in drawn[1], drawn
        _row(page, "VC-0003").locator("td").nth(1).hover()
        hovered = page.evaluate(
            "() => getComputedStyle(document.querySelectorAll('#page-content tbody tr')[2].cells[1]).boxShadow"
        )
        assert hovered == "none", hovered
        # the arrows, on the page after the click, move the selection and
        # the stop, and stop at the list's ends; the row the keyboard chose
        # takes the focus and draws the ring
        page.keyboard.press("ArrowUp")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        assert page.evaluate(SELECTED) == "VC-0001"
        assert page.evaluate(RING)["visible"] is True
        assert page.evaluate(STOPS) == [["VC-0001", "0"], ["VC-0002", "-1"]]
        page.keyboard.press("ArrowUp")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowDown")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0003"
        page.keyboard.press("ArrowUp")
        assert page.evaluate(SELECTED) == "VC-0002"
        # Enter opens the selected row
        page.keyboard.press("Enter")
        page.wait_for_function(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Vendor Credit VC-0002"
        page.keyboard.press("Escape")
        page.wait_for_function(MODAL_GONE)
        page.wait_for_selector("#page-content tbody tr")
        where = (
            "() => [document.activeElement.tagName, document.activeElement.textContent.trim(),"
            " document.activeElement.closest('tr').cells[0].textContent.trim()]"
        )
        # Tab from the row goes on to that row's own buttons; Enter there is
        # the button's, and the list keeps its selected row
        _row(page, "VC-0003").locator("td").nth(2).click()
        page.keyboard.press("ArrowUp")
        page.keyboard.press("ArrowUp")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        page.keyboard.press("Tab")
        assert page.evaluate(where) == ["BUTTON", "View", "VC-0001"]
        assert page.evaluate(SELECTED) == "VC-0001"
        # Shift+Tab comes back to the row, the list's one stop
        page.keyboard.press("Shift+Tab")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        # Enter on the page, with no row focused, opens nothing
        page.locator(".page-header h2, #page-content h2").first.click()
        assert page.evaluate(SELECTED) == "VC-0001"
        page.keyboard.press("Enter")
        assert page.evaluate(MODAL_GONE)
    finally:
        page.close()


def test_a_double_click_does_what_view_does_and_a_buttons_is_the_buttons_own(browser):
    page = _open(browser, "#/invoices", "#page-content tr.inv-row")
    try:
        page.evaluate(LISTEN)
        # View, not Edit, though both are on the row
        _row(page, "1011").locator("td").nth(1).dblclick()
        assert page.evaluate(OPENED) == [["view", 11]]
        # on the number, the status badge and a money cell alike
        _row(page, "1012").locator("td strong").dblclick()
        _row(page, "1012").locator(".badge").dblclick()
        _row(page, "1012").locator("td.amount").first.dblclick()
        assert page.evaluate(OPENED) == [["view", 12]] * 3
        # a double-click on Edit is Edit's two clicks: the row's View is not opened
        _row(page, "1011").get_by_role("button", name="Edit").dblclick()
        assert page.evaluate(OPENED) == [["showForm", 11]] * 2
        # nor does a click on a button select the row: the list keeps 1012
        assert page.evaluate(SELECTED) == "1012"
        # the column heads and the filter are no rows
        page.locator("#page-content thead th").nth(1).dblclick()
        page.locator("#inv-status-filter").dblclick()
        assert page.evaluate(OPENED) == []
        # Enter on the selected row; Enter on a button inside it is the button's
        _row(page, "1012").locator("td").nth(2).click()
        page.keyboard.press("Enter")
        assert page.evaluate(OPENED) == [["view", 12]]
        _row(page, "1012").get_by_role("button", name="Edit").focus()
        page.keyboard.press("Enter")
        assert page.evaluate(OPENED) == [["showForm", 12]]
    finally:
        page.close()


def test_a_row_with_edit_alone_opens_its_edit_form(browser):
    page = _open(browser, "#/items", "#items-table tbody tr")
    try:
        page.evaluate(LISTEN)
        _row(page, "Delivery").locator("td").nth(3).dblclick()
        assert page.evaluate(OPENED) == [["showForm", 2]]
        _row(page, "Sourdough Loaf").locator("td").nth(1).click()
        assert page.evaluate(SELECTED) == "Sourdough Loaf"
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        assert page.evaluate(OPENED) == [["showForm", 2]]
        # the search box above the list is not a row: Enter in it opens nothing
        page.focus("#items-search")
        page.keyboard.press("Enter")
        assert page.evaluate(OPENED) == []
    finally:
        page.close()


# A bank register's rows, drawn by the register's own functions: a payment
# and a check from documents (not editable), a hand-entered journal line and
# a bank entry made in the register (editable), each with a memo and without.
REGISTER = """() => {
    window.__opened = [];
    App.openOver = (event, href) => { window.__opened.push(['entry', href]); return false; };
    JournalPage.editEntry = (id) => { window.__opened.push(['journal form', id]); };
    BankingPage.editEntry = (id) => { window.__opened.push(['entry form', id]); };
    const lines = [
        { transaction_id: 1, source_type: 'payment', source_link: '#/payments/1', description: 'Check 1042' },
        { transaction_id: 2, source_type: 'payment', source_link: '#/payments/2', description: '' },
        { transaction_id: 3, source_type: 'manual', editable: true, description: 'Owner draw' },
        { transaction_id: 4, source_type: 'manual', editable: true, description: '' },
        { transaction_id: 5, source_type: 'manual', editable: true, description: 'View Street rent' },
        { transaction_id: 6, source_type: 'bank_entry', editable: true, description: 'Bank fee' },
        { transaction_id: 7, source_type: 'bank_entry', editable: true, description: '' },
    ];
    document.getElementById('page-content').innerHTML = `<table id="reg"><tbody>${lines.map(e =>
        `<tr><td>line ${e.transaction_id}</td><td>${BankingPage._memoCell(e)}</td>`
        + `<td>${BankingPage._editButton(e, 9)}</td></tr>`).join('')}</tbody></table>`;
}"""


def test_a_register_row_opens_its_entry_whatever_its_memo_says(browser):
    """The opener was found by the memo link's words, so a line opened, and
    what it opened changed, with whether its memo was blank (the review of
    #1335). The register names the link; a bank entry opens its Edit form."""
    page = _open(browser, "#/items", "#items-table tbody tr")
    try:
        page.evaluate(REGISTER)
        opens = {
            1: ["entry", "#/payments/1"],
            2: ["entry", "#/payments/2"],
            3: ["entry", "#/journal/3"],
            4: ["entry", "#/journal/4"],
            5: ["entry", "#/journal/5"],
            6: ["entry form", 6],
            7: ["entry form", 7],
        }
        for line, opened in opens.items():
            page.locator("#reg tbody tr").nth(line - 1).locator("td").first.dblclick()
            assert page.evaluate(OPENED) == [opened], line
            page.locator("#reg tbody tr").nth(line - 1).locator("td").first.click()
            page.keyboard.press("Enter")
            assert page.evaluate(OPENED) == [opened], line
        # the journal line's own Edit button is still Edit's
        page.locator("#reg tbody tr").nth(2).get_by_role("button", name="Edit").click()
        assert page.evaluate(OPENED) == [["journal form", 3]]
    finally:
        page.close()


# Lines of a transaction report: the type link views the document, and
# TxnEdit's small Edit sits beside it. And two rows whose record's name is a
# plain link that reads as an opener would.
REPORT = """() => {
    window.__opened = [];
    TxnEdit.open = (kind, id) => { window.__opened.push(['edit', kind, id]); };
    ReportsPage._leaveFrom = () => {};
    InvoicesPage.showForm = (id) => { window.__opened.push(['account form', id]); };
    const line = (e) => `<tr><td>${e.line_id}</td><td><a href="#/${e.at}" data-row-open data-row-key="line:${e.line_id}"`
        + ` onclick="ReportsPage._leaveFrom(this); window.__opened.push(['document', this.getAttribute('href')]); return false;">${e.type}</a>`
        + `${TxnEdit.button(e)}</td></tr>`;
    const named = (id, name, button) => `<tr><td>${id}</td><td><a href="#/accounts/${id}/register"`
        + ` onclick="window.__opened.push(['register', ${id}]); return false;">${name}</a></td><td>${button}</td></tr>`;
    document.getElementById('page-content').innerHTML = `<table id="rep"><tbody>${
        line({ line_id: 1, type: 'Expense', at: 'expenses/5', edit: { kind: 'expense', id: 5, replace: true } })
        + line({ line_id: 2, type: 'Invoice', at: 'invoices/8', edit: { kind: 'invoice', id: 8 } })
        + named(3, 'View Ridge Escrow', '<button class="btn btn-sm btn-secondary" onclick="InvoicesPage.showForm(3)">Edit</button>')
        + named(4, 'View Street Bakery', '<button class="btn btn-sm btn-secondary">Remind</button>')
        + named(5, 'Details', '')
    }</tbody></table>`;
}"""


def test_a_report_line_opens_its_document_and_a_name_that_reads_view_opens_nothing(
    browser,
):
    page = _open(browser, "#/items", "#items-table tbody tr")
    try:
        page.evaluate(REPORT)
        row = page.locator("#rep tbody tr")
        # the line's own link, not the Edit beside it; Edit is still Edit's
        row.nth(0).locator("td").first.dblclick()
        row.nth(1).locator("td").first.dblclick()
        assert page.evaluate(OPENED) == [
            ["document", "#/expenses/5"],
            ["document", "#/invoices/8"],
        ]
        row.nth(0).get_by_role("button").click()
        assert page.evaluate(OPENED) == [["edit", "expense", 5]]
        # a read-only sign-in has no Edit: the line opens its document all the same
        page.evaluate(
            "() => document.querySelectorAll('#rep .txn-edit').forEach(b => { b.style.display = 'none'; })"
        )
        row.nth(1).locator("td").first.dblclick()
        row.nth(1).locator("td").first.click()
        page.keyboard.press("Enter")
        assert page.evaluate(OPENED) == [["document", "#/invoices/8"]] * 2
        # an account named "View ..." opens as every account does, by Edit;
        # a row with no View or Edit button opens nothing, whatever its
        # record is called, and a click does not select it
        row.nth(2).locator("td").first.dblclick()
        assert page.evaluate(OPENED) == [["account form", 3]]
        for i in (3, 4):
            row.nth(i).locator("td").first.dblclick()
            assert page.evaluate(
                "(i) => !document.querySelectorAll('#rep tbody tr')[i].matches('.row-selected, [tabindex]')",
                i,
            )
        assert page.evaluate(OPENED) == []
    finally:
        page.close()


def test_a_card_charge_opens_by_its_view_button_a_double_click_and_enter(browser):
    """Credit Card Charges had Files and Void only: no way to open a charge.
    View opens its journal entry at the charge's own address; a double-click
    and Enter use it."""
    page = _open(browser, "#/cc-charges", "#page-content tbody tr")
    try:
        for ref in ("R-7", "R-8"):  # a void charge has it too
            assert _row(page, ref).get_by_role("button", name="View").count() == 1
        _row(page, "R-7").locator("td").nth(1).dblclick()
        page.wait_for_function(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Journal Entry #41"
        assert page.evaluate("() => location.hash") == "#/cc-charges/41"
        page.keyboard.press("Escape")
        page.wait_for_function(MODAL_GONE)
        page.wait_for_selector("#page-content tbody tr")
        _row(page, "R-7").locator("td").nth(4).click()
        assert page.evaluate(
            "() => document.querySelector('#page-content tr.row-selected').textContent.includes('R-7')"
        )
        page.keyboard.press("Enter")  # on the page after the click: the row's
        page.wait_for_function(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Journal Entry #41"
    finally:
        page.close()


# A Collections list's rows, drawn by the page's own function
COLLECTIONS = """() => { window.__went = [];
    document.addEventListener('click', (e) => { const a = e.target.closest && e.target.closest('#col a[href]');
        if (a) { window.__went.push(a.getAttribute('href')); e.preventDefault(); } }, true);
    const rows = [11, 12].map(id => CollectionsPage._rowHtml({ invoice_id: id, invoice_number: String(1000 + id),
        customer_id: 3, customer_name: 'Salt & Pine Catering Co.', date: '2026-10-01', due_date: '2026-10-16',
        balance_due: 50, days_overdue: 4 }));
    document.getElementById('page-content').innerHTML = `<table id="col"><tbody>${rows.join('')}</tbody></table>`;
}"""
WENT = "() => window.__went.splice(0)"


def test_a_collections_row_opens_its_invoice(browser):
    """A Collections row's invoice number is the way in: a double-click on
    the row and Enter on it open the invoice, not the customer."""
    page = _open(browser, "#/items", "#items-table tbody tr")
    try:
        page.evaluate(COLLECTIONS)
        row = page.locator("#col tbody tr")
        row.nth(1).locator("td").nth(2).dblclick()
        assert page.evaluate(WENT) == ["#/invoices/12"]
        row.nth(0).locator("td").nth(2).click()
        page.keyboard.press("Enter")
        assert page.evaluate(WENT) == ["#/invoices/11"]
        # the customer's link is still the customer's
        row.nth(0).locator('a[href="#/customers/3"]').click()
        assert page.evaluate(WENT) == ["#/customers/3"]
    finally:
        page.close()


def _hex_rgb(value):
    v = value.strip().lstrip("#")
    return f"rgb({int(v[0:2], 16)}, {int(v[2:4], 16)}, {int(v[4:6], 16)})"


def _rows_tab_reaches(page, start, scope, shift=False, cap=80, headings=True):
    """Each focus Tab (Shift+Tab) takes from `start` while it stays inside
    `scope`: a row by its first cell, a control by its word. `headings`
    False leaves out the sort buttons in the column headings (every record
    list's columns sort since #1647)."""
    page.focus(start) if start.startswith("#") else page.evaluate(start)
    seen = []
    for _ in range(cap):
        page.keyboard.press("Shift+Tab" if shift else "Tab")
        at = page.evaluate(
            """(scope) => { const a = document.activeElement;
                if (!a || !a.closest(scope)) return null;
                return a.tagName === 'TR' ? ['row', a.cells[0].textContent.trim()]
                    : [a.tagName, (a.textContent || a.value || '').trim()]; }""",
            scope,
        )
        if at is None:
            return seen
        if not headings and page.evaluate(
            "() => !!document.activeElement.closest('thead')"
        ):
            continue
        seen.append(at)
    raise AssertionError(f"Tab never left {scope}: {seen}")


def test_a_list_is_one_tab_stop_its_selected_row_on_the_page(browser):
    """A keyboard alone selects a row (#1317, the owner's review): the
    list's first row is its one Tab stop among the rows, Tab goes on into
    that row's buttons and through the list as before, and the stop follows
    the selection; the row Tab reaches draws the keyboard's ring."""
    page = _open(browser, "#/vendor-credits", "#page-content tbody tr")
    try:
        gold = _hex_rgb(
            page.evaluate(
                "() => getComputedStyle(document.documentElement).getPropertyValue('--focus-ring')"
            )
        )
        start = (
            "() => document.querySelector('#page-content .page-header .btn').focus()"
        )
        walk = _rows_tab_reaches(page, start, "#page-content table", headings=False)
        rows = [w for w in walk if w[0] == "row"]
        assert rows == [["row", "VC-0001"]], walk  # one stop: the first row
        assert walk[0] == ["row", "VC-0001"]  # and Tab reaches it first
        # then the row's own buttons, and every other row's as before
        assert walk[1:3] == [["BUTTON", "View"], ["BUTTON", "Apply"]], walk
        assert sum(1 for w in walk if w == ["BUTTON", "View"]) == 3, walk
        # the row Tab reached is selected and draws the ring inside its cells
        # (past the column headings' sort buttons)
        page.evaluate(start)
        page.keyboard.press("Tab")
        while not page.evaluate(ROW_OF_FOCUS):
            page.keyboard.press("Tab")
        assert page.evaluate(SELECTED) == "VC-0001"
        ring = page.evaluate(RING)
        assert ring["row"] and ring["visible"] and ring["outline"] == "none", ring
        assert gold in ring["shadow"] and "inset" in ring["shadow"], ring
        # in forced colors (Windows High Contrast) no shadow is drawn: the
        # focused row's cells draw a solid outline in the system's highlight
        page.emulate_media(forced_colors="active")
        cell = page.evaluate(
            """() => { const c = getComputedStyle(document.activeElement.cells[0]);
                return [c.outlineStyle, c.outlineWidth]; }"""
        )
        assert cell == ["solid", "2px"], cell
        page.emulate_media(forced_colors="none")
        # End, then Home: the selection and the stop follow
        page.keyboard.press("End")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0003"
        assert page.evaluate(RING)["visible"]
        page.keyboard.press("Home")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        page.keyboard.press("ArrowDown")
        assert page.evaluate(SELECTED) == "VC-0002"
        assert [r for r in page.evaluate(STOPS) if r[1] == "0"] == [["VC-0002", "0"]]
        # into the list again, from either side: the rows' one stop is the
        # selected row, reached in the list's Tab order (after the buttons of
        # the rows before it, from above), not first
        walk = _rows_tab_reaches(page, start, "#page-content table", headings=False)
        assert [w for w in walk if w[0] == "row"] == [["row", "VC-0002"]], walk
        assert walk[0] == ["BUTTON", "View"]  # the first row's buttons come first
        last = "() => [...document.querySelectorAll('#page-content tbody button')].pop().focus()"
        page.evaluate(last)
        page.keyboard.press("Tab")  # out past the list's end
        back = _rows_tab_reaches(
            page,
            "() => document.activeElement.focus()",
            "#page-content table",
            shift=True,
        )
        assert [w for w in back if w[0] == "row"] == [["row", "VC-0002"]], back
        # Enter on the row Tab reached opens it
        page.evaluate(start)
        for _ in range(12):
            page.keyboard.press("Tab")
            if page.evaluate(ROW_OF_FOCUS):
                break
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0002"
        page.keyboard.press("Enter")
        page.wait_for_function(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Vendor Credit VC-0002"
    finally:
        page.close()


# A list in a dialog, walked by the dialog's own Tab (utils.js modalKeydown)
DIALOG_LIST = """() => { window.__opened = [];
    InvoicesPage.view = (id) => { window.__opened.push(id); };
    openModal('Rows', `<p><button class="btn btn-secondary" id="before-list">Before</button></p>
        <div class="table-container"><table><tbody>${[11, 12, 13].map(id =>
            `<tr><td>Invoice ${id}</td><td><button class="btn btn-sm btn-secondary" onclick="InvoicesPage.view(${id})">View</button></td></tr>`
        ).join('')}</tbody></table></div>
        <div class="form-actions"><button class="btn btn-secondary" onclick="closeModal()">Close</button></div>`);
}"""


def test_a_list_is_one_tab_stop_on_the_invoices_page_and_in_a_dialog(browser):
    """The same on the Invoices list, whose rows have View and Edit, and in
    a dialog, where Tab is walked in script: the rows are one stop, the
    first row until another is selected, and the arrows and Enter work from
    there."""
    page = _open(browser, "#/invoices", "#page-content tr.inv-row")
    try:
        page.evaluate(LISTEN)
        # the last control of the heading row (the status filter sits
        # beside the title since #1647), then into the list
        start = "() => document.querySelector('[data-invoice-print-all]').focus()"
        walk = _rows_tab_reaches(page, start, "#page-content table")
        assert [w for w in walk if w[0] == "row"] == [["row", "1011"]], walk
        # after the column headings, ahead of the first row's buttons
        at = walk.index(["row", "1011"])
        assert walk[at + 1] == ["BUTTON", "View"], walk
        page.evaluate(start)
        page.keyboard.press("Tab")
        while not page.evaluate(ROW_OF_FOCUS):
            page.keyboard.press("Tab")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        assert page.evaluate(OPENED) == [["view", 12]]
        walk = _rows_tab_reaches(page, start, "#page-content table")
        assert [w for w in walk if w[0] == "row"] == [["row", "1012"]], walk

        # a dialog's list, walked by the dialog's Tab
        page.evaluate(DIALOG_LIST)
        page.wait_for_function(MODAL_SHOWN)
        page.focus("#before-list")
        page.keyboard.press("Tab")
        assert page.evaluate(ROW_OF_FOCUS) == "Invoice 11"
        assert page.evaluate(RING)["visible"]
        page.keyboard.press("Tab")
        assert (
            page.evaluate("() => document.activeElement.textContent.trim()") == "View"
        )
        stops = page.evaluate(
            "() => [...document.querySelectorAll('#modal tbody tr')].map(r => r.getAttribute('tabindex'))"
        )
        assert stops == ["0", None, None], stops
        page.keyboard.press("Shift+Tab")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowDown")
        assert page.evaluate(ROW_OF_FOCUS) == "Invoice 13"
        page.keyboard.press("Enter")
        assert page.evaluate("() => window.__opened.splice(0)") == [13]
    finally:
        page.close()
