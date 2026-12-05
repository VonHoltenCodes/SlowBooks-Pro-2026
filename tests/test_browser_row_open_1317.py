"""A list row opens on a double-click and on Enter, in a real browser (#1317).

The page is the real index.html with the real scripts and stylesheets; the
API answers from the fixtures below (as tests/test_browser_ui.py's). Vendor
Credits is driven whole: its row had no way to open, and has a View button
now, which a double-click and Enter use. On Invoices (View and Edit) and
Items (Edit alone) the page's own functions are listened to, so what a
double-click calls is told apart from what the row's other buttons call."""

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

        # one click selects the row and opens nothing; it is no Tab stop
        _row(page, "VC-0002").locator("td").nth(1).click()
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0002"
        assert page.evaluate(MODAL_GONE)
        assert page.evaluate("() => document.activeElement.tabIndex") == -1
        assert page.evaluate(
            "() => !document.querySelector('#page-content tr[tabindex=\"0\"]')"
        )
        # the arrows move the selection, and stop at the list's ends
        page.keyboard.press("ArrowUp")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        page.keyboard.press("ArrowUp")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0001"
        page.keyboard.press("ArrowDown")
        page.keyboard.press("ArrowDown")
        assert page.evaluate(ROW_OF_FOCUS) == "VC-0003"
        page.keyboard.press("ArrowUp")
        # the selected row is drawn as one: the hovered row's ground
        ground = page.evaluate(
            "() => getComputedStyle(document.activeElement).backgroundColor"
        )
        assert ground == "rgb(232, 240, 248)"
        # Enter opens the selected row
        page.keyboard.press("Enter")
        page.wait_for_function(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Vendor Credit VC-0002"
        # Tab from a selected row goes on to the row's first button
        page.keyboard.press("Escape")
        page.wait_for_function(MODAL_GONE)
        page.wait_for_selector("#page-content tbody tr")
        _row(page, "VC-0001").locator("td").nth(2).click()
        page.keyboard.press("Tab")
        assert page.evaluate(
            "() => [document.activeElement.tagName, document.activeElement.textContent.trim(),"
            " document.activeElement.closest('tr').cells[0].textContent.trim()]"
        ) == ["BUTTON", "View", "VC-0001"]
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
        assert page.evaluate(ROW_OF_FOCUS) is None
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
        assert page.evaluate(ROW_OF_FOCUS) == "Sourdough Loaf"
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Enter")
        assert page.evaluate(OPENED) == [["showForm", 2]]
        # the search box above the list is not a row: Enter in it opens nothing
        page.focus("#items-search")
        page.keyboard.press("Enter")
        assert page.evaluate(OPENED) == []
    finally:
        page.close()
