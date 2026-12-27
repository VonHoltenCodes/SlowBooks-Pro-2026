"""The "New lines and items are taxable" setting (#486) on the page, in
playwright's Chromium on the bakery's books of tests/test_theme_contrast.py.

Off, a new invoice's lines (the first and one added) and a new estimate's
line start with the Tax box clear, and the Items form's Taxable box starts
clear; an item that is taxable still ticks its line when picked. On (the
default), the boxes start ticked as before. Settings shows the choice as a
labelled select.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)
BOXES = "(sel) => [...document.querySelectorAll(sel)].map(b => b.checked)"


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _open_form(browser, company, page_hash, call):
    page, handled = _open_at(browser, company, page_hash)
    page.evaluate(f"async () => {{ await {call}; }}")
    page.wait_for_function(MODAL_SHOWN, timeout=5000)
    settle(page, handled)
    return page, handled


def test_off_new_sales_lines_and_items_start_untaxed(browser, company, books):
    _ok(company.put("/api/settings", json={"new_lines_taxable": "false"}))
    taxed = _ok(
        company.post(
            "/api/items",
            json={
                "name": "Taxed tin",
                "item_type": "product",
                "rate": 5,
                "is_taxable": True,
            },
        )
    )
    page, handled = _open_form(
        browser, company, "#/invoices", "InvoicesPage.showForm()"
    )
    try:
        first = page.evaluate(BOXES, "#inv-lines .line-taxable")
        page.click("#invoice-form button:has-text('+ Add Line')")
        settle(page, handled)
        both = page.evaluate(BOXES, "#inv-lines .line-taxable")
        # a taxable item still ticks the line it is picked on
        page.evaluate(
            """(id) => { const s = document.querySelector('#inv-lines tr:nth-child(2) select.line-item');
                s.value = String(id); s.dispatchEvent(new Event('change')); }""",
            taxed["id"],
        )
        settle(page, handled)
        picked = page.evaluate(BOXES, "#inv-lines .line-taxable")
    finally:
        page.close()
    page, handled = _open_form(
        browser, company, "#/estimates", "EstimatesPage.showForm()"
    )
    try:
        estimate = page.evaluate(BOXES, "#modal-body .line-taxable")
    finally:
        page.close()
    page, handled = _open_form(browser, company, "#/items", "ItemsPage.showForm()")
    try:
        item_box = page.evaluate(
            "() => document.querySelector('#modal-body [name=is_taxable]').checked"
        )
    finally:
        page.close()
    page, handled = _open_at(browser, company, "#/settings")
    try:
        setting = page.get_by_label("New lines and items are taxable", exact=True)
        chosen = setting.input_value()
    finally:
        page.close()

    assert first == [False]
    assert both == [False, False]
    assert picked == [False, True]
    assert estimate and not any(estimate)
    assert item_box is False
    assert chosen == "false"


def test_on_new_sales_lines_and_items_start_taxed(browser, company, books):
    page, handled = _open_form(
        browser, company, "#/invoices", "InvoicesPage.showForm()"
    )
    try:
        first = page.evaluate(BOXES, "#inv-lines .line-taxable")
    finally:
        page.close()
    page, handled = _open_form(browser, company, "#/items", "ItemsPage.showForm()")
    try:
        item_box = page.evaluate(
            "() => document.querySelector('#modal-body [name=is_taxable]').checked"
        )
    finally:
        page.close()
    assert first == [True]
    assert item_box is True


# ── whole quantities (#1885), on the same books ─────────────────────

WIDGET = "Tin takes whole quantities, and 2.5 is not one."
LINE = """() => {
    const row = document.querySelector('#inv-lines tr');
    const box = row.querySelector('.line-qty');
    const note = row.querySelector('.line-whole-qty');
    return {
        step: box.getAttribute('step'),
        invalid: box.getAttribute('aria-invalid'),
        valid: box.checkValidity(),
        message: box.validationMessage,
        note: note ? note.textContent : null,
        role: note ? note.getAttribute('role') : null,
        described: note ? (box.getAttribute('aria-describedby') || '').split(' ').includes(note.id) : null,
        colour: note ? getComputedStyle(note).color : null,
    };
}"""


def _whole_tin(company):
    return _ok(
        company.post(
            "/api/items",
            json={
                "name": "Tin",
                "item_type": "product",
                "rate": 5,
                "allows_fractional_quantity": False,
            },
        )
    )


def _pick(page, handled, item_id):
    page.evaluate(
        """(id) => { const s = document.querySelector('#inv-lines tr select.line-item');
            s.focus(); s.value = String(id);
            s.dispatchEvent(new Event('change', { bubbles: true })); }""",
        item_id,
    )
    settle(page, handled)


def _type_quantity(page, handled, value):
    box = page.locator("#inv-lines tr .line-qty").first
    box.fill(value)
    settle(page, handled)


def test_a_whole_only_items_quantity_says_so_on_the_line(browser, company, books):
    tin = _whole_tin(company)
    page, handled = _open_form(
        browser, company, "#/invoices", "InvoicesPage.showForm()"
    )
    try:
        before = page.evaluate(LINE)
        _pick(page, handled, tin["id"])
        picked = page.evaluate(LINE)
        _type_quantity(page, handled, "2.5")
        fraction = page.evaluate(LINE)
        _type_quantity(page, handled, "3")
        whole = page.evaluate(LINE)
        # back on no item, the box is as it was
        _type_quantity(page, handled, "2.5")
        _pick(page, handled, "")
        cleared = page.evaluate(LINE)
    finally:
        page.close()
    assert before["step"] == "0.0001" and before["note"] is None
    assert picked["step"] == "1" and picked["note"] is None and picked["valid"]
    assert fraction["note"] == WIDGET and fraction["message"] == WIDGET
    assert fraction["role"] == "alert" and fraction["described"] is True
    assert fraction["invalid"] == "true" and fraction["valid"] is False
    assert whole["note"] is None and whole["invalid"] is None and whole["valid"]
    assert cleared["step"] == "0.0001" and cleared["note"] is None
    assert cleared["valid"] is True


def test_a_saved_fraction_is_left_alone_on_the_form(browser, company, books):
    """An invoice saved with 2.5 before the item's box was turned off opens
    and saves as it is; only a changed quantity is held to whole numbers."""
    tin = _ok(company.post("/api/items", json={"name": "Tin", "item_type": "product"}))
    customer = _ok(company.get("/api/customers"))[0]
    invoice = _ok(
        company.post(
            "/api/invoices",
            json={
                "customer_id": customer["id"],
                "date": "2026-04-15",
                "tax_rate": "0",
                "lines": [
                    {
                        "item_id": tin["id"],
                        "description": "Tin",
                        "quantity": "2.5",
                        "rate": "5",
                    }
                ],
            },
        )
    )
    _ok(
        company.put(
            f"/api/items/{tin['id']}", json={"allows_fractional_quantity": False}
        )
    )
    page, handled = _open_form(
        browser, company, "#/invoices", f"InvoicesPage.showForm({invoice['id']})"
    )
    try:
        page.locator("#inv-lines tr .line-qty").first.focus()
        settle(page, handled)
        opened = page.evaluate(LINE)
        _type_quantity(page, handled, "3.5")
        changed = page.evaluate(LINE)
        _type_quantity(page, handled, "2.5")
        back = page.evaluate(LINE)
    finally:
        page.close()
    assert opened["note"] is None and opened["valid"] is True
    assert opened["step"] == "0.0001"
    assert changed["note"] == "Tin takes whole quantities, and 3.5 is not one."
    assert changed["step"] == "1" and changed["valid"] is False
    assert back["note"] is None and back["valid"] is True


@pytest.mark.parametrize("theme", ["light", "dark"], ids=["light", "dark"])
def test_the_lines_sentence_reads_in_both_themes(browser, company, books, theme):
    from tests.test_theme_contrast import _theme, contrast

    tin = _whole_tin(company)
    page, handled = _open_form(
        browser, company, "#/invoices", "InvoicesPage.showForm()"
    )
    try:
        _theme(page, theme)
        _pick(page, handled, tin["id"])
        _type_quantity(page, handled, "2.5")
        colours = page.evaluate("""() => {
                const note = document.querySelector('#inv-lines .line-whole-qty');
                let el = note, back = 'rgba(0, 0, 0, 0)';
                while (el && /rgba\\(0, 0, 0, 0\\)|transparent/.test(back)) {
                    back = getComputedStyle(el).backgroundColor; el = el.parentElement;
                }
                return [getComputedStyle(note).color, back];
            }""")
    finally:
        page.close()
    assert contrast(*colours) >= 4.5, (theme, colours)


def test_the_item_form_and_settings_ask_about_fractions(browser, company, books):
    stocked = _ok(
        company.post(
            "/api/items",
            json={
                "name": "Loose flour",
                "item_type": "product",
                "cost": 2,
                "track_inventory": True,
                "quantity_on_hand": "2.5",
            },
        )
    )
    _ok(
        company.put(
            f"/api/items/{stocked['id']}", json={"allows_fractional_quantity": False}
        )
    )
    form = """() => {
        const f = document.getElementById('item-form');
        const box = f.allows_fractional_quantity;
        const note = document.getElementById('item-fraction-on-hand');
        return {
            box: box ? box.checked : null,
            label: box ? box.closest('label').textContent.trim().split('\\n')[0].trim() : null,
            step: f.quantity_on_hand.getAttribute('step'),
            valid: f.checkValidity(),
            note: note && !note.hidden ? note.textContent : null,
        };
    }"""
    page, handled = _open_form(browser, company, "#/items", "ItemsPage.showForm()")
    try:
        new_item = page.evaluate(form)
        page.locator("#fractional-qty-chk").uncheck()
        settle(page, handled)
        unticked = page.evaluate(form)
    finally:
        page.close()
    page, handled = _open_form(
        browser, company, "#/items", f"ItemsPage.showForm({stocked['id']})"
    )
    try:
        with_fraction = page.evaluate(form)
        page.locator("#fractional-qty-chk").check()
        settle(page, handled)
        ticked_again = page.evaluate(form)
    finally:
        page.close()
    page, handled = _open_at(browser, company, "#/settings")
    try:
        page.click("#settings-tab-sales")
        settle(page, handled)
        allow = page.get_by_label("Allow fractional quantities", exact=True)
        new_items = page.get_by_label(
            "New items allow fractional quantities", exact=True
        )
        start = (allow.is_checked(), new_items.is_checked(), new_items.is_visible())
        hint = page.evaluate(
            "() => document.getElementById('allow-fractional-quantities-help')"
            ".textContent"
        )
        allow.uncheck()
        settle(page, handled)
        off = new_items.is_visible()
        allow.check()
        settle(page, handled)
        on_again = new_items.is_visible()
    finally:
        page.close()
    # the company's setting off: the item's box is not shown, and the form
    # still says a count is not whole
    _ok(company.put("/api/settings", json={"allow_fractional_quantities": "false"}))
    page, handled = _open_form(
        browser, company, "#/items", f"ItemsPage.showForm({stocked['id']})"
    )
    try:
        company_off = page.evaluate(form)
    finally:
        page.close()

    assert new_item["box"] is True and new_item["step"] == "any"
    assert new_item["label"].startswith("Allow fractional quantities")
    assert unticked["box"] is False and unticked["step"] == "1"
    assert unticked["note"] is None  # a new item has no count yet
    note = (
        "The quantity on hand, 2.5, is not a whole number. An inventory "
        "adjustment can make it one."
    )
    # the count saved with a fraction keeps a box that takes it, so the form
    # saves with the count as it is
    assert with_fraction == {
        "box": False,
        "label": new_item["label"],
        "step": "any",
        "valid": True,
        "note": note,
    }
    assert ticked_again["note"] is None and ticked_again["step"] == "any"
    assert start == (True, True, True)
    assert "services and hours billed" in hint
    assert off is False and on_again is True
    assert company_off["box"] is None and company_off["note"] == note
    assert company_off["step"] == "any" and company_off["valid"] is True
