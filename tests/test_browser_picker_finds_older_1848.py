"""A picker's box finds a row older than its list shows (#1848), in a real
browser.

The purchase order form's Fills invoice list and the invoice's Link a PO
list show the newest page of invoices or orders. When that page comes back
full, a box over the list asks the server by number or name and puts what
it finds in the list; cleared, the list is as it opened and what was chosen
stays chosen. A list that came back whole has no box.

On the bakery's books, with the page taken to be full at one row so the box
shows without five hundred invoices."""

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests import test_browser_text_size as text_size  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
)

# two invoices for two customers and an open order, made through the API
BOOKS = """async () => {
    const vendors = await API.get('/vendors');
    const mk = async (name) => {
        const c = await API.post('/customers', { name });
        return API.post('/invoices', { customer_id: c.id, date: '2026-03-02',
            lines: [{ description: 'Work', quantity: 1, rate: 100 }] });
    };
    const old = await mk('Quillfeather Trading');
    const other = await mk('Zephyr Bindery');
    const po = await API.post('/purchase-orders', { vendor_id: vendors[0].id, date: '2026-03-02',
        lines: [{ description: 'Stock', quantity: 1, rate: 40 }] });
    return { old, other, po, vendor: vendors[0].name };
}"""

OPTIONS = """(id) => Array.from(document.getElementById(id).options)
    .map(o => ({ value: o.value, text: o.textContent.trim(), chosen: o.selected }))"""


def _options(page, select_id):
    return page.evaluate(OPTIONS, select_id)


def _offers(page, select_id, value):
    """The search has answered and the list holds this row."""
    page.wait_for_function(
        "([id, v]) => /^\\d+ found\\./.test(document.getElementById(id + '-found').textContent)"
        " && Array.from(document.getElementById(id).options).some(o => o.value === v)",
        arg=[select_id, str(value)],
    )


def _found(page, select_id, text):
    page.wait_for_function(
        "([id, text]) => document.getElementById(id + '-found').textContent.includes(text)",
        arg=[select_id, text],
    )


def test_the_order_form_finds_an_invoice_its_list_does_not_show(browser, company):
    page, handled = text_size._open(browser, company, "#/purchase-orders", "100")
    try:
        made = page.evaluate(BOOKS)
        old = made["old"]

        # a list that came back whole has no box
        page.evaluate("PurchaseOrdersPage.showForm()")
        page.wait_for_selector("#po-invoice-id")
        assert page.locator("#po-invoice-id-find").count() == 0
        page.evaluate("closeModal(true)")

        page.evaluate("FindOlder.PAGE = 1")
        page.evaluate("PurchaseOrdersPage.showForm()")
        box = page.locator("#po-invoice-id-find")
        box.wait_for()
        opened = _options(page, "po-invoice-id")
        assert opened[0] == {"value": "", "text": "None", "chosen": True}

        # by the customer's name, any case
        box.fill("quillfeather")
        _found(page, "po-invoice-id", "1 found.")
        found = _options(page, "po-invoice-id")
        assert [o["value"] for o in found] == ["", str(old["id"])], found
        assert found[1]["text"] == f"#{old['invoice_number']} · Quillfeather Trading"

        # Enter looks at once and does not save the form
        box.fill(old["invoice_number"])
        box.press("Enter")
        _offers(page, "po-invoice-id", old["id"])
        assert page.locator("#po-invoice-id").is_visible()
        assert str(old["id"]) in [o["value"] for o in _options(page, "po-invoice-id")]

        page.select_option("#po-invoice-id", str(old["id"]))

        # nothing by that name: the choice is still there, and still chosen
        box.fill("no customer by this name")
        _found(page, "po-invoice-id", "None found.")
        none = _options(page, "po-invoice-id")
        assert [o["value"] for o in none] == ["", str(old["id"])], none
        assert none[1]["chosen"]

        # cleared: the list as it opened, the choice kept
        box.fill("")
        _found(page, "po-invoice-id", "The list shows the newest.")
        back = _options(page, "po-invoice-id")
        assert {o["value"] for o in opened} <= {o["value"] for o in back}
        chosen = [o["value"] for o in back if o["chosen"]]
        assert chosen == [str(old["id"])], back
        assert page.evaluate(
            "document.querySelector('#modal form').invoice_id.value"
        ) == str(old["id"])
    finally:
        page.close()


def test_an_invoice_finds_an_order_its_list_does_not_show(browser, company):
    page, handled = text_size._open(browser, company, "#/invoices", "100")
    try:
        made = page.evaluate(BOOKS)
        page.evaluate("FindOlder.PAGE = 1")
        page.evaluate("id => InvoicesPage.view(id)", made["old"]["id"])
        page.get_by_role("button", name="Link a PO…").click()
        box = page.locator("#inv-po-pick-find")
        box.wait_for()

        box.fill(made["po"]["po_number"])
        _offers(page, "inv-po-pick", made["po"]["id"])
        values = [o["value"] for o in _options(page, "inv-po-pick")]
        assert str(made["po"]["id"]) in values, values

        box.fill("no vendor by this name")
        _found(page, "inv-po-pick", "None found.")

        # by the vendor's name
        box.fill(made["vendor"])
        _offers(page, "inv-po-pick", made["po"]["id"])
        values = [o["value"] for o in _options(page, "inv-po-pick")]
        assert str(made["po"]["id"]) in values, values
    finally:
        page.close()
