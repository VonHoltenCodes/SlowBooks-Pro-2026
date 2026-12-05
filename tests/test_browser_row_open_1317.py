"""A list row opens on a double-click and on Enter, in a real browser (#1317).

The page is the real index.html with the real scripts and stylesheets; the
API answers from the fixtures below (as tests/test_browser_ui.py's). Vendor
Credits is driven whole: its row had no way to open, and has a View button
now, which a double-click and Enter use. On Invoices (View and Edit) and
Items (Edit alone) the page's own functions are listened to, so what a
double-click calls is told apart from what the row's other buttons call. A
bank register's rows and a transaction report's lines are drawn by the
page's own functions (BankingPage._memoCell and _editButton, TxnEdit.button)
and opened by the link the list names (the review of #1335)."""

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
# the row selected, and the one row drawn as selected (they are the same)
SELECTED = """() => { const drawn = [...document.querySelectorAll('tr.row-selected')];
    if (drawn.length > 1 || (drawn[0] || null) !== RowOpen.selected) return 'astray';
    return drawn.length ? drawn[0].cells[0].textContent.trim() : null; }"""
NOTHING_FOCUSED = "() => document.activeElement === document.body"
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

        # one click selects the row and opens nothing; the focus is not
        # moved to the row, which stays unfocusable (Tab goes on from the
        # point clicked, as before #1317)
        _row(page, "VC-0002").locator("td").nth(1).click()
        assert page.evaluate(SELECTED) == "VC-0002"
        assert page.evaluate(MODAL_GONE)
        assert page.evaluate(NOTHING_FOCUSED)
        assert page.evaluate(
            "() => !document.querySelector('#page-content tr[tabindex]')"
        )
        # the selected row is drawn as one: the hovered row's ground
        page.mouse.move(2, 2)
        ground = page.evaluate(
            "() => getComputedStyle(RowOpen.selected).backgroundColor"
        )
        assert ground == "rgb(232, 240, 248)"
        # the arrows move the selection, and stop at the list's ends; the
        # row the keyboard chose has the focus and is never a Tab stop
        page.keyboard.press("ArrowUp")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        assert page.evaluate(SELECTED) == "VC-0001"
        assert page.evaluate("() => document.activeElement.tabIndex") == -1
        assert (
            page.evaluate(
                "() => document.querySelectorAll('#page-content tr[tabindex]').length"
            )
            == 1
        )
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
        # Tab from a row the arrows chose goes on to that row's own buttons,
        # and the focus on a button ends the selection: Enter is the button's
        _row(page, "VC-0003").locator("td").nth(2).click()
        page.keyboard.press("ArrowUp")
        page.keyboard.press("ArrowUp")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        page.keyboard.press("Tab")
        assert page.evaluate(where) == ["BUTTON", "View", "VC-0001"]
        assert page.evaluate(SELECTED) is None
        assert page.evaluate(
            "() => !document.querySelector('#page-content tr[tabindex]')"
        )
        # Tab after a click goes on from the point clicked (the review of
        # #1335): on a row the keyboard had left focusable too. Clicked past
        # its View, the next control is Apply, not the row's first button
        _row(page, "VC-0001").locator("td").nth(2).click()
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowUp")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        view = _row(page, "VC-0001").get_by_role("button", name="View").bounding_box()
        page.mouse.click(view["x"] + view["width"] + 2, view["y"] + view["height"] / 2)
        assert page.evaluate(NOTHING_FOCUSED)
        assert page.evaluate(SELECTED) == "VC-0001"
        page.keyboard.press("Tab")
        assert page.evaluate(where) == ["BUTTON", "Apply", "VC-0001"]
        # a click off the list ends the selection: Enter then opens nothing
        _row(page, "VC-0001").locator("td").nth(2).click()
        page.locator(".page-header h2, #page-content h2").first.click()
        assert page.evaluate(SELECTED) is None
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
        # nor does a click on a button select the row
        assert page.evaluate(SELECTED) is None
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
            assert page.evaluate(SELECTED) is None
        assert page.evaluate(OPENED) == []
    finally:
        page.close()
