"""A bill payment's view: Check no. / reference, changed in place.

Reuses the contrast sweep's books and harness (tests/test_theme_contrast.py).
Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _open,
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)


def test_the_number_is_saved_from_the_payments_view(browser, company, client):
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/bills")
        pid = page.evaluate(
            "async () => { const p = (await API.get('/bill-payments')).find(x => !x.is_voided); return p && p.id; }"
        )
        assert pid, "the books have a bill payment"
        page.evaluate(f"async () => {{ await BillsPage.viewPayment({pid}); }}")
        settle(page, handled)
        page.fill("#bill-payment-number", "EFT")
        page.evaluate(
            "async () => { document.querySelector('#bill-payment-number + button').click();"
            " await new Promise(r => setTimeout(r, 600)); }"
        )
        settle(page, handled)
        assert client.get(f"/api/bill-payments/{pid}").json()["check_number"] == "EFT"
        # the view came back on the same payment, showing it
        assert page.input_value("#bill-payment-number") == "EFT"
        page.evaluate("() => closeModal()")
    finally:
        page.close()
