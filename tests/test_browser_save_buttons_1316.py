"""Save buttons (#1316), in playwright's Chromium.

- A form's main button reads "Save" and the thing saved, new or edited.
- Save & New, on a new record's form, saves and opens a fresh form of the
  same kind; a form opened to change a record has no Save & New.
- Ctrl+Enter (Cmd+Enter on a Mac) saves from any field, a notes box
  included, and from a type-ahead picker: a closed one, or an open one with
  a highlighted name (taken first, and the save waits for what it fills
  in); typed words that match no name save nothing. Plain Enter never saves a record: in a notes box it breaks the
  line, in any other field it stays where it is, or with the Enter
  preference on moves on, and from the last field to the Save button.
- Ctrl+S (Cmd+S on a Mac) saves the open dialog's form; Quick Entry's
  Save & Next answers Cmd+Enter on a Mac and names it.
- Save & New on a new invoice or bill opens the next one on the date just
  used.
- A form whose main button is not "Save <Thing>" (Pay Bills, a statement's
  Generate PDF) is sent by plain Enter, as the browser does it.

The page is the real one; the API is stubbed (tests/test_browser_ui.py).
"""

import secrets
from datetime import date, timedelta

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_browser_ui import ORIGIN, _open_raw  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)
MODAL_GONE = (
    "() => document.getElementById('modal-overlay').classList.contains('hidden')"
)
TITLE = "() => document.getElementById('modal-title').textContent"
# openModal gives its first control focus a tick after it returns. A test
# that opens a dialog by hand waits for that landing before it moves focus
# itself; otherwise a late landing takes focus back from where the test put
# it, and the next key goes to the first field.
LANDED = "() => document.activeElement === _modalLanding()"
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


def test_record_payment_and_the_card_charge_save_with_ctrl_enter(browser):
    """Record Payment (#1006) and the card charge (#1011) had Ctrl+Enter on
    Save & New; it is the main button's now, as on every other form, and
    Save & New has no key."""
    page = _page(browser, [])
    try:
        page.evaluate("() => CCChargesPage.showForm()")
        page.wait_for_selector("#modal-body form [name=amount]")
        got = page.evaluate(
            """() => [...document.querySelectorAll('#modal-body form button[type=submit]')]
            .map(b => [b.textContent.trim(), b.getAttribute('aria-keyshortcuts'), b.title])"""
        )
        assert got == [
            ["Save Charge", "Control+Enter", "Save Charge (Ctrl+Enter)"],
            [
                "Save & New",
                None,
                "Save this charge and start the next one on the same card",
            ],
        ]
        page.evaluate(SPY)
        page.focus("#modal-body form [name=amount]")
        page.keyboard.press("Control+Enter")
        page.wait_for_function("() => window.__sent.length === 1")
        assert page.evaluate("window.__sent") == ["form:Save Charge"]
        page.evaluate("() => closeModal()")
        page.wait_for_function(MODAL_GONE)
        page.evaluate("() => PaymentsPage.showForm()")
        page.wait_for_selector("#payment-form [name=amount]")
        got = page.evaluate(
            """() => [...document.querySelectorAll('#payment-form button[type=submit]')]
            .map(b => [b.textContent.trim(), b.getAttribute('aria-keyshortcuts')])"""
        )
        assert got == [["Save Payment", "Control+Enter"], ["Save & New", None]]
        page.evaluate("() => { window.__sent = []; }")
        page.focus("#payment-form [name=reference]")
        page.keyboard.press("Control+Enter")
        page.wait_for_function("() => window.__sent.length === 1")
        assert page.evaluate("window.__sent") == ["payment-form:Save Payment"]
        page.evaluate("() => { window.__sent = []; }")
        # plain Enter in a field records nothing there either
        page.fill("#payment-form [name=reference]", "1001")
        page.keyboard.press("Enter")
        page.wait_for_timeout(100)
        assert page.evaluate(MODAL_SHOWN)
        assert page.evaluate(TITLE) == "Record Payment"
    finally:
        page.close()


# Every requestSubmit a key causes, as "form id (or its first words): button".
SPY = """() => {
    window.__sent = [];
    const real = HTMLFormElement.prototype.requestSubmit;
    HTMLFormElement.prototype.requestSubmit = function (button) {
        window.__sent.push((this.id || 'form') + ':' + (button ? button.textContent.trim() : '-'));
    };
    void real;
}"""


def test_ctrl_enter_in_a_dialog_over_quick_entry_saves_the_dialog_only(browser):
    """Quick Entry's own Ctrl+Enter is the page's: with a form open over it
    the key saves that form and the rows under the dialog are left alone."""
    page = _page(browser, [])
    try:
        page.goto(f"{ORIGIN}/#/quick-entry")
        page.wait_for_selector("#qe-form")
        _new(page)
        page.evaluate(SPY)
        page.fill("#customer-form [name=name]", "Pine Street Bakery")
        page.focus("#customer-form [name=name]")
        page.keyboard.press("Control+Enter")
        page.wait_for_timeout(100)
        assert page.evaluate("window.__sent") == ["customer-form:Save Customer"]
        # from a button in the dialog (no field of a form): nothing under it
        page.evaluate("() => { window.__sent = []; }")
        page.focus("#modal button")
        page.keyboard.press("Control+Enter")
        page.wait_for_timeout(100)
        assert page.evaluate("window.__sent") == []
        # with the dialog closed the key is Quick Entry's again
        page.evaluate("() => closeModal()")
        page.wait_for_function(MODAL_GONE)
        page.focus("#qe-form input, #qe-form select")
        page.keyboard.press("Control+Enter")
        page.wait_for_timeout(100)
        assert page.evaluate("window.__sent") == ["qe-form:-"]
        # the closing-date prompt over the page: the key answers the prompt
        page.evaluate(
            "() => { window.__sent = []; API.askClosingDatePassword('Closed.', false); }"
        )
        page.wait_for_selector("form[aria-labelledby=closing-pw-title] input")
        page.focus("form[aria-labelledby=closing-pw-title] input")
        page.keyboard.press("Control+Enter")
        page.wait_for_timeout(100)
        sent = page.evaluate("window.__sent")
        assert len(sent) == 1 and not sent[0].startswith("qe-form"), sent
    finally:
        page.close()


EDIT_MAIN = """() => { const b = document.querySelector('#modal-body form button[type=submit]');
    return [b.textContent.trim(), b.getAttribute('aria-keyshortcuts'), b.title]; }"""


def test_ctrl_enter_saves_a_payment_or_card_charge_opened_to_edit(browser):
    """An edit has no Save & New, so Ctrl+Enter is the main button's there
    as on every form, and the button says so."""
    page = _page(browser, [])
    try:
        # what PaymentsPage.replace and CCChargesPage.replace do to the form
        cases = [
            ("PaymentsPage", "payment", "[name=date]"),
            ("CCChargesPage", "cc_charge", "[name=date]"),
        ]
        for owner, kind, field in cases:
            page.evaluate(f"() => {owner}.showForm()")
            page.wait_for_selector(f"#modal-body form {field}")
            page.evaluate(
                """(kind) => { const form = document.querySelector('#modal-body form');
                    form.querySelector('[data-save-new]')?.remove();
                    Replace.mark(form, kind, 7); }""",
                kind,
            )
            assert page.evaluate(EDIT_MAIN) == [
                "Void and Replace",
                "Control+Enter",
                "Void and Replace (Ctrl+Enter)",
            ], owner
            page.evaluate(SPY)
            page.focus(f"#modal-body form {field}")
            page.keyboard.press("Control+Enter")
            page.wait_for_timeout(100)
            sent = page.evaluate("window.__sent")
            assert len(sent) == 1 and sent[0].endswith(":Void and Replace"), owner
            # plain Enter still saves nothing
            page.evaluate("() => { window.__sent = []; }")
            page.keyboard.press("Enter")
            page.wait_for_timeout(100)
            assert page.evaluate("window.__sent") == [], owner
            page.evaluate("() => closeModal()")
            page.wait_for_function(MODAL_GONE)
    finally:
        page.close()


def test_the_edit_paths_take_save_and_new_off_before_marking_the_form():
    """An edit of a payment or charge is one record: Save & New is taken
    off before Replace.mark relabels the main button."""
    from pathlib import Path

    js = Path(__file__).resolve().parent.parent / "app" / "static" / "js"
    for name, kind in (("payments.js", "payment"), ("cc_charges.js", "cc_charge")):
        src = (js / name).read_text(encoding="utf-8")
        gone = src.index("form.querySelector('[data-save-new]')?.remove();")
        marked = src.index(f"Replace.mark(form, '{kind}', id);")
        assert gone < marked, name


def test_enter_answers_a_prompt_that_saves_no_record(browser):
    """Set your password and the closing-date password prompt are answered
    with Enter, as sign-in is: they are not record forms."""
    page = _page(browser, [])
    try:
        # Set your password, the page an invited sign-in gets first
        page.evaluate(
            """() => { window.__saved = 0;
                App.savePassword = (e) => { e.preventDefault(); window.__saved += 1; };
                document.getElementById('page-content').innerHTML = App._passwordChangeHtml(); }"""
        )
        phrase = secrets.token_urlsafe(12)  # made at run time, never a literal
        page.fill("#page-content [name=new_password]", phrase)
        page.fill("#page-content [name=again]", phrase)
        page.keyboard.press("Enter")
        page.wait_for_function("() => window.__saved === 1")
        # the closing-date prompt: Enter gives the typed password back
        page.evaluate("""() => { window.__answer = undefined;
                API.askClosingDatePassword('This date is in a closed period.', false)
                    .then(v => { window.__answer = v; }); }""")
        box = "form[aria-labelledby=closing-pw-title]"
        page.wait_for_selector(f"{box} input")
        page.fill(f"{box} input", phrase)
        page.keyboard.press("Enter")
        page.wait_for_function("() => window.__answer !== undefined")
        assert page.evaluate("window.__answer") == phrase
        # a record form is not a prompt: Enter still saves nothing there
        _new(page)
        page.fill("#customer-form [name=name]", "Pine Street Bakery")
        page.keyboard.press("Enter")
        page.wait_for_timeout(100)
        assert page.evaluate(MODAL_SHOWN)
    finally:
        page.close()


# A dialog with a vendor picker (the real type-ahead box, utils.js SaveKeys
# and openModal), a memo and a main button; each save records the vendor
# the form was sent with.
PICKER_FORM = """(button) => {
    window.__saves = [];
    openModal('Pick a vendor', `<form id="pick-form" onsubmit="event.preventDefault();
            window.__saves.push(this.vendor_id.value)">
        <div class="form-group"><label for="pick-vendor">Vendor *</label>
            <select id="pick-vendor" name="vendor_id" required>
                <option value="">Select...</option>
                <option value="1">Ace Hardware</option>
                <option value="2">Birch Lumber</option>
                <option value="3">Cedar Paint</option>
            </select></div>
        <div class="form-group"><label for="pick-memo">Memo</label>
            <input id="pick-memo" name="memo"></div>
        <div class="form-actions"><button type="submit" class="btn btn-primary">${button}</button></div>
    </form>`);
}"""
BOX = "#pick-vendor-box"
LIST_OPEN = (
    f"() => document.querySelector('{BOX}').getAttribute('aria-expanded') === 'true'"
)


def _picker(page, button="Save Vendor Pick"):
    page.evaluate(PICKER_FORM, button)
    page.wait_for_selector(BOX)
    page.wait_for_function(MODAL_SHOWN)
    page.wait_for_function(LANDED)


def test_ctrl_enter_saves_from_a_closed_picker(browser):
    page = _page(browser, [])
    try:
        _picker(page)
        page.select_option("#pick-vendor", "2")
        page.focus(BOX)
        assert not page.evaluate(LIST_OPEN)
        page.keyboard.press("Control+Enter")
        page.wait_for_function("() => window.__saves.length === 1")
        assert page.evaluate("window.__saves") == ["2"]
    finally:
        page.close()


def test_ctrl_enter_in_an_open_list_takes_the_highlighted_name_then_saves(browser):
    page = _page(browser, [])
    try:
        _picker(page)
        page.fill(BOX, "ced")
        page.wait_for_function(LIST_OPEN)
        page.keyboard.press("Control+Enter")
        page.wait_for_function("() => window.__saves.length === 1")
        assert page.evaluate("window.__saves") == ["3"]
        assert page.input_value(BOX) == "Cedar Paint"
        assert not page.evaluate(LIST_OPEN)
        # Cmd+Enter on a Mac does the same
        page.evaluate("() => { App.isMac = () => true; }")
        page.fill(BOX, "bir")
        page.wait_for_function(LIST_OPEN)
        page.keyboard.press("Meta+Enter")
        page.wait_for_function("() => window.__saves.length === 2")
        assert page.evaluate("window.__saves") == ["3", "2"]
    finally:
        page.close()


def test_ctrl_enter_with_words_that_match_nothing_saves_nothing(browser):
    page = _page(browser, [])
    try:
        _picker(page)
        page.select_option("#pick-vendor", "1")
        page.fill(BOX, "zzq")
        page.wait_for_function(LIST_OPEN)
        page.keyboard.press("Control+Enter")
        page.wait_for_timeout(150)
        assert page.evaluate("window.__saves") == []
        # the picker is left as it was: the words, the list, the old choice
        assert page.input_value(BOX) == "zzq"
        assert page.evaluate(LIST_OPEN)
        assert page.input_value("#pick-vendor") == "1"
        assert page.evaluate("() => document.activeElement.id") == "pick-vendor-box"
        # plain Enter in a picker still only picks: it never saves
        page.keyboard.press("Escape")
        page.fill(BOX, "ace")
        page.wait_for_function(LIST_OPEN)
        page.keyboard.press("Enter")
        page.wait_for_timeout(150)
        assert page.input_value(BOX) == "Ace Hardware"
        assert page.evaluate("window.__saves") == []
        assert page.evaluate(MODAL_SHOWN)
    finally:
        page.close()


def test_an_unmatched_name_in_record_payment_does_not_set_off_save_and_new(browser):
    """Record Payment's Ctrl+Enter honours the picker too."""
    page = _page(browser, [])
    try:
        page.evaluate("() => PaymentsPage.showForm()")
        page.wait_for_selector("#payment-form [name=amount]")
        box = "#payment-form [role=combobox]"
        page.wait_for_selector(box)
        page.evaluate(SPY)
        page.fill(box, "zzq")
        page.keyboard.press("Control+Enter")
        page.wait_for_timeout(150)
        assert page.evaluate("window.__sent") == []
        assert page.evaluate(MODAL_SHOWN)
    finally:
        page.close()


def test_plain_enter_sends_a_form_that_saves_no_record(browser):
    """The split is read off the main button: "Save <Thing>" holds plain
    Enter back, any other words (Pay Selected Bills) leave it to the
    browser, which sends the form."""
    page = _page(browser, [])
    try:
        _picker(page, "Pay Selected Bills")
        page.select_option("#pick-vendor", "2")
        page.fill("#pick-memo", "net 30")
        page.focus("#pick-memo")
        page.keyboard.press("Enter")
        page.wait_for_function("() => window.__saves.length === 1")
        page.evaluate("() => closeModal()")
        page.wait_for_function(MODAL_GONE)
        # the same form whose button saves a record: Enter is held back
        _picker(page, "Save Transfer")
        page.select_option("#pick-vendor", "2")
        page.fill("#pick-memo", "net 30")
        page.focus("#pick-memo")
        page.keyboard.press("Enter")
        page.wait_for_timeout(150)
        assert page.evaluate("window.__saves") == []
        assert page.evaluate(MODAL_SHOWN)
    finally:
        page.close()


def test_plain_enter_generates_a_customer_statement(browser):
    """A real one: the statement picker's Generate PDF answers Enter."""
    page = _page(browser, [])
    try:
        page.route(
            "**/api/customers?*",
            lambda route: route.fulfill(json=[dict(STORED)]),
        )
        page.evaluate("""() => { window.__opened = 0;
                ReportsPage.openStatement = (e) => { e.preventDefault(); window.__opened += 1; };
                ReportsPage.customerStatementPicker(); }""")
        page.wait_for_selector("#modal-body [name=as_of_date]")
        page.select_option("#modal-body select[name=customer_id]", "5")
        page.focus("#modal-body [name=as_of_date]")
        page.keyboard.press("Enter")
        page.wait_for_function("() => window.__opened === 1")
    finally:
        page.close()


def test_ctrl_enter_from_an_open_list_saves_what_the_name_fills_in(
    browser, company, books
):
    """On the real New Invoice, on the bakery's books: the customer taken
    from an open list brings its own terms, and the due date the server
    works out from them. The save waits for both, so it never goes out with
    the customer's terms and the default terms' due date."""
    made = company.post(
        "/api/customers", json={"name": "Quillfeather Studio", "terms": "Net 15"}
    )
    assert made.status_code in (200, 201), made.text
    customer_id = made.json()["id"]
    page, handled = _open_at(browser, company, "#/invoices", width=1280, height=900)
    try:
        page.evaluate("async () => { await InvoicesPage.showForm(); }")
        settle(page, handled)
        before = page.input_value("#invoice-form [name=due_date]")
        assert before, "a new invoice starts with the default terms' due date"
        # what the form's own save would read, taken as it is sent
        page.evaluate("""() => { window.__sent = [];
            window.addEventListener('submit', (e) => {
                const f = e.target;
                if (f.id !== 'invoice-form') return;
                e.preventDefault();
                e.stopImmediatePropagation();
                window.__sent.push({ customer: f.customer_id.value, date: f.date.value,
                                     terms: f.terms.value, due: f.due_date.value });
            }, true); }""")
        box = "#inv-customer-select-box"
        page.fill(box, "quillf")
        page.wait_for_function(
            f"() => document.querySelector('{box}').getAttribute('aria-expanded') === 'true'"
        )
        page.keyboard.press("Control+Enter")
        page.wait_for_function("() => window.__sent.length === 1")
        sent = page.evaluate("window.__sent[0]")
        assert sent["customer"] == str(customer_id)
        assert sent["terms"] == "Net 15"
        dated = date.fromisoformat(sent["date"])
        assert sent["due"] == (dated + timedelta(days=15)).isoformat()
        assert sent["due"] != before
    finally:
        page.close()


def test_enter_in_a_last_select_sends_a_form_that_saves_no_record(browser):
    """With "Enter key moves between fields" on, Enter walks a form that
    saves no record and, from its last field, a select, sends it (a
    select's Enter never sends a form by itself). On a form that saves a
    record the same key goes on to the Save button, and a second Enter
    presses it."""
    page = _page(browser, [])
    try:
        form = """(button) => {
            DataEntryPrefs.enter_moves = true;
            window.__saves = [];
            openModal('Statement', `<form id="period-form" onsubmit="event.preventDefault();
                    window.__saves.push(this.period.value)">
                <div class="form-group"><label for="period-from">From</label>
                    <input id="period-from" name="from"></div>
                <div class="form-group"><label for="period-pick">Period</label>
                    <select id="period-pick" name="period">
                        <option value="month">This month</option>
                        <option value="year">This year</option>
                    </select></div>
                <div class="form-actions"><button type="submit" class="btn btn-primary">${button}</button></div>
            </form>`);
        }"""
        page.evaluate(form, "Generate PDF")
        page.wait_for_selector("#period-pick")
        page.wait_for_function(LANDED)
        page.focus("#period-from")
        page.keyboard.press("Enter")
        assert page.evaluate("() => document.activeElement.id") == "period-pick"
        page.select_option("#period-pick", "year")
        page.focus("#period-pick")
        page.keyboard.press("Enter")
        page.wait_for_function("() => window.__saves.length === 1")
        assert page.evaluate("window.__saves") == ["year"]
        page.evaluate("() => closeModal()")
        page.wait_for_function(MODAL_GONE)
        page.evaluate(form, "Save Period")
        page.wait_for_selector("#period-pick")
        page.wait_for_function(LANDED)
        page.focus("#period-from")
        page.keyboard.press("Enter")
        assert page.evaluate("() => document.activeElement.id") == "period-pick"
        page.keyboard.press("Enter")
        assert page.evaluate("() => document.activeElement.textContent") == (
            "Save Period"
        )
        assert page.evaluate("window.__saves") == []
        assert page.evaluate(MODAL_SHOWN)
        # Enter on the focused button presses it, as on any button
        page.keyboard.press("Enter")
        page.wait_for_function("() => window.__saves.length === 1")
    finally:
        page.close()


def test_a_notes_box_last_keeps_its_new_line_with_the_preference_on(browser):
    """New Customer ends with its notes box: with "Enter key moves between
    fields" on, Enter walks into it and there breaks the line, as a notes
    box always does; it does not go on to Save Customer, and nothing is
    saved."""
    posted = []
    page = _page(browser, posted)
    try:
        page.evaluate("() => { DataEntryPrefs.enter_moves = true; }")
        _new(page)
        page.fill("#customer-form [name=name]", "Pine Street Bakery")
        page.focus("#customer-form [name=monthly_statement]")
        page.keyboard.press("Enter")
        assert page.evaluate("() => document.activeElement.name") == "notes"
        page.keyboard.type("one")
        page.keyboard.press("Enter")
        page.keyboard.type("two")
        assert page.input_value("#customer-form [name=notes]") == "one\ntwo"
        assert page.evaluate("() => document.activeElement.name") == "notes"
        assert posted == [] and page.evaluate(MODAL_SHOWN)
    finally:
        page.close()


def test_cmd_s_and_ctrl_s_save_the_open_form_on_a_mac(browser):
    posted = []
    page = _page(browser, posted)
    try:
        page.evaluate("() => { App.isMac = () => true; }")
        _new(page)
        page.fill("#customer-form [name=name]", "Pine Street Bakery")
        page.keyboard.press("Meta+s")
        page.wait_for_function(MODAL_GONE)
        assert [p["name"] for p in posted] == ["Pine Street Bakery"]
        # Ctrl+S keeps working on a Mac
        _new(page)
        page.fill("#customer-form [name=name]", "Quarry Road Diner")
        page.keyboard.press("Control+s")
        page.wait_for_function(MODAL_GONE)
        assert len(posted) == 2
    finally:
        page.close()


def test_quick_entry_answers_cmd_enter_on_a_mac_and_names_it(browser):
    page = _page(browser, [])
    try:
        page.evaluate("() => { App.isMac = () => true; }")
        page.goto(f"{ORIGIN}/#/quick-entry")
        page.wait_for_selector("#qe-form")
        page.evaluate("() => App.navigate('#/quick-entry')")
        page.wait_for_function(
            "() => [...document.querySelectorAll('#qe-form button[type=submit]')]"
            ".some(b => b.textContent.trim() === 'Save & Next (⌘Return)')"
        )
        page.evaluate(SPY)
        page.focus("#qe-form input, #qe-form select")
        page.keyboard.press("Meta+Enter")
        page.wait_for_function("() => window.__sent.length === 1")
        assert page.evaluate("window.__sent") == ["qe-form:-"]
    finally:
        page.close()


def _save_and_new_keeps_the_date(page, handled, form, when):
    """Save & New on `form` with the date `when`: the fresh form starts on
    it, and a form opened afresh after that starts on today again."""
    page.fill(f"{form} [name=date]", when)
    page.dispatch_event(f"{form} [name=date]", "change")
    settle(page, handled)
    page.click(f"{form} button[data-save-new]")
    # the fresh form: a new record's, nothing typed in it
    page.wait_for_function(
        f"""() => {{ const f = document.querySelector('{form} .line-desc');
            return f && f.value === ''
                && document.querySelector('{form} [name=date]').value === '{when}'; }}"""
    )
    settle(page, handled)


def _due_from(company, when, terms, kind):
    """The due date `terms` give a new `kind` dated `when`, by the server's
    one terms parser (the one the form asks)."""
    r = company.get(
        "/api/payment-terms/dates",
        params={"date": when, "terms": terms, "document": kind},
    )
    assert r.status_code == 200, r.text
    return r.json()["due_date"]


def test_save_and_new_on_an_invoice_keeps_the_date(browser, company, books):
    customer = company.get("/api/customers").json()[0]["id"]
    when = (date.today() - timedelta(days=2)).isoformat()
    page, handled = _open_at(browser, company, "#/invoices", width=1280, height=900)
    try:
        page.evaluate("async () => { await InvoicesPage.showForm(); }")
        settle(page, handled)
        page.evaluate(
            """(id) => { const s = document.getElementById('inv-customer-select');
                s.value = String(id); s.dispatchEvent(new Event('change', { bubbles: true })); }""",
            customer,
        )
        settle(page, handled)
        page.fill("#invoice-form .line-desc", "Sourdough loaves")
        page.fill("#invoice-form .line-rate", "12")
        page.dispatch_event("#invoice-form .line-rate", "input")
        _save_and_new_keeps_the_date(page, handled, "#invoice-form", when)
        assert page.input_value("#invoice-form [name=customer_id]") == ""
        # the due date follows the kept date, not today: exactly what the
        # form's terms give from the kept date
        terms = page.input_value("#invoice-form [name=terms]")
        due = page.input_value("#invoice-form [name=due_date]")
        assert due == _due_from(company, when, terms, "invoice")
        assert due != _due_from(company, date.today().isoformat(), terms, "invoice")
        # a form opened afresh starts on today
        page.evaluate("() => closeModal()")
        page.evaluate("async () => { await InvoicesPage.showForm(); }")
        settle(page, handled)
        assert page.input_value("#invoice-form [name=date]") != when
    finally:
        page.close()


def test_save_and_new_on_a_bill_keeps_the_date(browser, company, books):
    vendor = company.get("/api/vendors").json()[0]["id"]
    when = (date.today() - timedelta(days=2)).isoformat()
    page, handled = _open_at(browser, company, "#/bills", width=1280, height=900)
    try:
        page.evaluate("async () => { await BillsPage.showForm(); }")
        settle(page, handled)
        page.evaluate(
            """(id) => { const s = document.getElementById('bill-vendor');
                s.value = String(id); s.dispatchEvent(new Event('change', { bubbles: true })); }""",
            vendor,
        )
        settle(page, handled)
        page.evaluate(
            """() => { const s = document.querySelector('#bill-form .line-account');
                if (!s.value) s.value = [...s.options].find(o => o.value).value;
                s.dispatchEvent(new Event('change', { bubbles: true })); }"""
        )
        page.fill("#bill-form .line-desc", "Flour")
        page.fill("#bill-form .line-amt", "40")
        page.dispatch_event("#bill-form .line-amt", "input")
        _save_and_new_keeps_the_date(page, handled, "#bill-form", when)
        assert page.input_value("#bill-vendor") == ""
        # the terms hint's due date follows the kept date, not today
        terms = page.input_value("#bill-form [name=terms]")
        due = _due_from(company, when, terms, "bill")
        shown = page.evaluate("(d) => formatDate(d)", due)
        page.wait_for_function(
            "(s) => (document.getElementById('bill-terms-hint').textContent || '').includes(s)",
            arg=f"Due {shown}",
        )
        today_due = _due_from(company, date.today().isoformat(), terms, "bill")
        assert due != today_due
        page.evaluate("() => closeModal()")
        page.evaluate("async () => { await BillsPage.showForm(); }")
        settle(page, handled)
        assert page.input_value("#bill-form [name=date]") != when
    finally:
        page.close()
