"""Save buttons (#1316), in playwright's Chromium.

- A form's main button reads "Save" and the thing saved, new or edited.
- Save & New, on a new record's form, saves and opens a fresh form of the
  same kind; a form opened to change a record has no Save & New.
- Ctrl+Enter (Cmd+Enter on a Mac) saves from any field, a notes box
  included. Plain Enter never saves: in a notes box it breaks the line, in
  any other field it stays where it is.

The page is the real one; the API is stubbed (tests/test_browser_ui.py).
"""

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_ui import ORIGIN, _open_raw  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixture)
    browser_fixture,
)

MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)
MODAL_GONE = (
    "() => document.getElementById('modal-overlay').classList.contains('hidden')"
)
TITLE = "() => document.getElementById('modal-title').textContent"
SUBMITS = """() => [...document.querySelectorAll('#customer-form button[type=submit]')]
    .map(b => ({ text: b.textContent.trim(), more: b.hasAttribute('data-save-new'),
                 keys: b.getAttribute('aria-keyshortcuts'), title: b.title }))"""

STORED = {
    "id": 5,
    "name": "Harbor Supply",
    "is_active": True,
    "is_taxable": True,
    "notes": "",
}


def _page(browser, posted, puts=None):
    page = _open_raw(browser, 1280, 800)

    def _customers(route):
        if route.request.method == "POST":
            posted.append(route.request.post_data_json)
            return route.fulfill(status=201, json={"id": 100 + len(posted)})
        return route.fulfill(json=[])

    def _one(route):
        if route.request.method == "PUT":
            if puts is not None:
                puts.append(route.request.post_data_json)
            return route.fulfill(json=STORED)
        return route.fulfill(json=STORED)

    page.route("**/api/customers", _customers)
    page.route("**/api/customers?*", _customers)
    page.route("**/api/customers/5", _one)
    page.goto(f"{ORIGIN}/#/customers")
    page.wait_for_function("window.App && document.readyState === 'complete'")
    page.click("#splash-dismiss")
    return page


def _new(page):
    page.evaluate("() => CustomersPage.showForm()")
    page.wait_for_selector("#customer-form [name=name]")
    page.wait_for_function(MODAL_SHOWN)


def test_the_new_form_reads_save_customer_with_save_and_new_beside_it(browser):
    page = _page(browser, [])
    try:
        _new(page)
        assert page.evaluate(TITLE) == "New Customer"
        assert page.evaluate(SUBMITS) == [
            {
                "text": "Save Customer",
                "more": False,
                "keys": "Control+Enter",
                "title": "Save Customer (Ctrl+Enter)",
            },
            {
                "text": "Save & New",
                "more": True,
                "keys": None,
                "title": "Save this customer and start the next one",
            },
        ]
    finally:
        page.close()


def test_an_edit_reads_save_customer_too_and_has_no_save_and_new(browser):
    puts = []
    page = _page(browser, [], puts)
    try:
        page.evaluate("() => CustomersPage.showForm(5)")
        page.wait_for_selector("#customer-form [name=name]")
        assert [b["text"] for b in page.evaluate(SUBMITS)] == ["Save Customer"]
        # Ctrl+Enter saves the edit as the button does
        page.focus("#customer-form [name=name]")
        page.keyboard.press("Control+Enter")
        page.wait_for_function(MODAL_GONE)
        assert len(puts) == 1 and puts[0]["name"] == "Harbor Supply"
    finally:
        page.close()


def test_plain_enter_never_saves_and_ctrl_enter_does(browser):
    posted = []
    page = _page(browser, posted)
    try:
        _new(page)
        page.fill("#customer-form [name=name]", "Pine Street Bakery")
        page.focus("#customer-form [name=name]")
        page.keyboard.press("Enter")
        page.wait_for_timeout(150)
        assert posted == [] and page.evaluate(MODAL_SHOWN)
        assert page.evaluate("() => document.activeElement.name") == "name"
        # a notes box keeps Enter for its new line
        page.focus("#customer-form [name=notes]")
        page.keyboard.type("one")
        page.keyboard.press("Enter")
        page.keyboard.type("two")
        assert page.input_value("#customer-form [name=notes]") == "one\ntwo"
        assert posted == []
        # Ctrl+Enter saves from the notes box, once, through Save Customer
        page.keyboard.press("Control+Enter")
        page.wait_for_function(MODAL_GONE)
        assert len(posted) == 1
        assert posted[0]["name"] == "Pine Street Bakery"
        assert posted[0]["notes"] == "one\ntwo"
    finally:
        page.close()


def test_cmd_enter_saves_on_a_mac(browser):
    posted = []
    page = _page(browser, posted)
    try:
        page.evaluate("() => { App.isMac = () => true; }")
        _new(page)
        main = page.evaluate(SUBMITS)[0]
        assert main["keys"] == "Meta+Enter" and main["title"].endswith("(⌘Return)")
        page.fill("#customer-form [name=name]", "Pine Street Bakery")
        page.focus("#customer-form [name=name]")
        page.keyboard.press("Meta+Enter")
        page.wait_for_function(MODAL_GONE)
        assert len(posted) == 1
    finally:
        page.close()


def test_save_and_new_saves_and_opens_a_fresh_form(browser):
    posted = []
    page = _page(browser, posted)
    try:
        _new(page)
        page.fill("#customer-form [name=name]", "Pine Street Bakery")
        page.fill("#customer-form [name=notes]", "wholesale")
        page.click("#customer-form button[data-save-new]")
        page.wait_for_function(
            "() => { const f = document.querySelector('#customer-form [name=name]');"
            " return f && f.value === ''; }"
        )
        assert len(posted) == 1 and posted[0]["name"] == "Pine Street Bakery"
        assert page.evaluate(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "New Customer"
        assert page.input_value("#customer-form [name=notes]") == ""
        assert page.evaluate("location.hash") == "#/customers"
        # the fresh form is a new record's: Save & New is there again
        assert [b["text"] for b in page.evaluate(SUBMITS)] == [
            "Save Customer",
            "Save & New",
        ]
        page.fill("#customer-form [name=name]", "Quarry Road Diner")
        page.click("#customer-form button[data-save-new]")
        page.wait_for_function(
            "() => { const f = document.querySelector('#customer-form [name=name]');"
            " return f && f.value === ''; }"
        )
        assert [p["name"] for p in posted] == [
            "Pine Street Bakery",
            "Quarry Road Diner",
        ]
    finally:
        page.close()


def test_receive_payment_reads_save_payment_and_keeps_its_own_ctrl_enter(browser):
    """Record Payment had Save & New first (#1006), with Ctrl+Enter on it:
    the main button is renamed and does not claim the key."""
    page = _page(browser, [])
    try:
        page.evaluate("() => PaymentsPage.showForm()")
        page.wait_for_selector("#payment-form [name=amount]")
        got = page.evaluate(
            """() => [...document.querySelectorAll('#payment-form button[type=submit]')]
            .map(b => [b.textContent.trim(), b.getAttribute('aria-keyshortcuts')])"""
        )
        assert got == [["Save Payment", None], ["Save & New", "Control+Enter"]]
        # plain Enter in a field records nothing there either
        page.fill("#payment-form [name=reference]", "1001")
        page.keyboard.press("Enter")
        page.wait_for_timeout(100)
        assert page.evaluate(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Record Payment"
    finally:
        page.close()
