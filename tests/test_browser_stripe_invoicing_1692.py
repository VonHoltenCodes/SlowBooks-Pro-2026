"""An invoice sent through Stripe from its own window (#1692), in
playwright's Chromium, with the made-up Stripe of tests/stripe_double.py
behind the app: what the panel says before and after, that the question is
asked first, that it is one request, and that it can be reached from the
keyboard in a small window at the largest text size, light and dark.

Skipped where playwright or its Chromium is not installed.
"""

import os

import pytest

pytest.importorskip("playwright.sync_api")

from tests.stripe_double import stripe_fixture  # noqa: E402,F401
from tests.test_browser_text_size import _open  # noqa: E402
from tests.test_stripe_invoicing_1692 import (  # noqa: E402,F401
    customer,
    goods,
    invoice,
    labor,
    make,
)
from tests.test_theme_contrast import browser_fixture, settle  # noqa: E402,F401

SHOTS = os.environ.get("STRIPE_INVOICING_SHOTS")
PANEL = "#inv-stripe"


def _shot(page, name):
    if SHOTS:
        page.screenshot(path=os.path.join(SHOTS, name + ".png"))


def _view(page, handled, invoice):  # noqa: F811
    page.evaluate("async (id) => { await InvoicesPage.view(id); }", invoice["id"])
    settle(page, handled)


@pytest.mark.parametrize("theme, size", [("light", "100"), ("dark", "150")])
def test_sent_from_the_invoice(  # noqa: F811
    browser, client, stripe, invoice, theme, size  # noqa: F811
):
    page, handled = _open(
        browser, client, "#/invoices", size, width=900, height=600, theme=theme
    )
    try:
        _view(page, handled, invoice)
        ask = page.locator(PANEL).get_by_role("button", name="Send through Stripe…")
        ask.wait_for()
        assert "Test key" in page.text_content(PANEL)
        ask.focus()
        _shot(page, f"before-{theme}")
        page.keyboard.press("Enter")
        question = page.get_by_role("alertdialog")
        question.wait_for()
        assert "can't be changed here" in question.inner_text()
        _shot(page, f"question-{theme}")
        page.keyboard.press("Escape")
        question.wait_for(state="detached")
        assert not [h for h in handled if h.endswith("/send")]

        ask.click()
        question.wait_for()
        question.get_by_role("button", name="OK").click()
        page.wait_for_function(
            "() => document.querySelector('#inv-stripe')?.innerText.includes('Sent by Stripe')"
        )
        settle(page, handled)
        assert len([h for h in handled if h.endswith("/send")]) == 1
        panel = page.locator(PANEL)
        panel.scroll_into_view_if_needed()
        _shot(page, f"after-{theme}")
        kept = client.get(f"/api/invoices/{invoice['id']}").json()
        assert kept["stripe_invoice_number"] in panel.inner_text()
        window = page.inner_text("#modal")
        assert f"{float(kept['total']):,.2f}" in window
        # Stripe sent it: no email of the app's own, and no pay link
        assert "Email Invoice" not in window
        assert "Copy Payment Link" not in window
        # nothing runs past the side of the dialog
        assert page.evaluate(
            "() => { const p = document.getElementById('inv-stripe');"
            " return p.scrollWidth <= p.clientWidth + 1; }"
        )
    finally:
        page.close()


def test_what_is_missing_is_listed_and_nothing_can_be_sent(  # noqa: F811
    browser, client, stripe, seed_accounts, goods  # noqa: F811
):
    bare = client.post("/api/customers", json={"name": "Bare"}).json()
    line = {"item_id": goods["id"], "quantity": "1", "rate": "100"}
    invoice = make(client, bare, [line])  # noqa: F811
    page, handled = _open(browser, client, "#/invoices", "100")
    try:
        _view(page, handled, invoice)
        page.wait_for_selector(f"{PANEL} li")
        assert "ZIP" in page.inner_text(PANEL)
        assert "Send through Stripe" not in page.inner_text(PANEL)
    finally:
        page.close()


def test_a_company_that_never_turned_it_on_sees_none_of_it(  # noqa: F811
    browser, client, invoice, customer, goods  # noqa: F811
):
    page, handled = _open(browser, client, "#/invoices", "100")
    try:
        _view(page, handled, invoice)
        assert page.query_selector(PANEL) is None
        page.evaluate("async (id) => { await ItemsPage.showForm(id); }", goods["id"])
        settle(page, handled)
        assert page.query_selector("[name=stripe_tax_code]") is None
        page.evaluate(
            "async (id) => { await CustomersPage.showForm(id); }", customer["id"]
        )
        settle(page, handled)
        assert page.query_selector("[name=stripe_customer_id]") is None
        assert not [h for h in handled if "stripe-invoicing" in h]
    finally:
        page.close()


def test_the_item_and_the_settings(browser, client, stripe, goods):  # noqa: F811
    page, handled = _open(browser, client, "#/items", "100")
    try:
        page.evaluate("async (id) => { await ItemsPage.showForm(id); }", goods["id"])
        page.fill("[name=stripe_tax_code]", "txcd_20030000")
        page.get_by_role("button", name="Save Item").click()
        page.wait_for_selector("#modal-overlay.hidden", state="attached")
        settle(page, handled)
        assert (
            client.get(f"/api/items/{goods['id']}").json()["stripe_tax_code"]
            == "txcd_20030000"
        )

        page.evaluate("async () => { await App.navigate('#/settings'); }")
        page.wait_for_function(
            "() => document.getElementById('stripe-invoicing-mode')?.textContent"
        )
        assert page.text_content("#stripe-invoicing-mode").strip() == "(test key saved)"
        assert page.input_value("[name=stripe_invoicing_key]") == "********"
        assert stripe.key not in page.content()
        page.evaluate(
            "() => { SettingsPage.showSetting(document.querySelector("
            "'[name=stripe_invoicing_key]')); }"
        )
        page.get_by_role("button", name="Check connection").click()
        page.wait_for_function(
            "() => /Stripe Tax/.test(document.getElementById('stripe-invoicing-check').textContent)"
        )
        _shot(page, "settings")
        assert "is ready" in page.text_content("#stripe-invoicing-check")
    finally:
        page.close()
