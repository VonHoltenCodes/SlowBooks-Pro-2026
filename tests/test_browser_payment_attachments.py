"""A payment's view: its Attachments box.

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


def test_a_file_attaches_from_a_payment_view(browser, company, client, books, tmp_path):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": books["customer"],
            "date": "2026-09-10",
            "amount": "75.00",
            "method": "Check",
            "check_number": "8801",
            "allocations": [],
        },
    )
    assert r.status_code == 201, r.text
    pid = r.json()["id"]
    doc = tmp_path / "cheque-8801.pdf"
    doc.write_bytes(b"%PDF-1.4 cheque")
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/payments")
        page.evaluate(f"async () => {{ await PaymentsPage.view({pid}); }}")
        settle(page, handled)
        box = page.locator("#modal-body .record-attachments")
        assert box.count() == 1
        page.wait_for_function(
            "() => /No attachments/.test(document.querySelector('.record-attachments-list').textContent)"
        )
        box.locator("input[type=file]").set_input_files(str(doc))
        box.locator("button", has_text="Attach").evaluate("b => b.click()")
        page.wait_for_function(
            "() => /cheque-8801\\.pdf/.test(document.querySelector('.record-attachments-list').textContent)"
        )
        listed = client.get(f"/api/attachments/payment/{pid}").json()
        assert [a["filename"] for a in listed] == ["cheque-8801.pdf"]
        page.evaluate("() => closeModal()")
    finally:
        page.close()
