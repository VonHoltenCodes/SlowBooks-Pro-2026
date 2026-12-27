"""Exercise each attachment list through the app's own record view."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_keyboard import _no_splash  # noqa: E402
from tests.test_field_tickets import LABOR, _construction, _ticket  # noqa: E402
from tests.test_incoming_lien_waivers_1569 import _waiver  # noqa: E402
from tests.test_register_edit_entry import _entry  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401
    _open,
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)


def test_preview_from_each_record_view(browser, company, books, seed_accounts):
    _construction(company)
    job = books["job"]
    entry = _entry(company, seed_accounts)
    ticket = _ticket(company, job, [LABOR])
    waiver = _waiver(company, books["vendor"], job_id=job)
    assert waiver.status_code == 201, waiver.text
    notice = company.post(
        "/api/lien-notices",
        json={
            "job_id": job,
            "sender_name": "Gravel & Stone Supply",
            "notice_kind": "preliminary",
        },
    )
    assert notice.status_code == 201, notice.text
    cases = [
        ("bill", books["bill"], "#/bills", "id => BillsPage.view(id)"),
        ("invoice", books["sent"], "#/invoices", "id => InvoicesPage.view(id)"),
        ("payment", books["payment"], "#/payments", "id => PaymentsPage.view(id)"),
        (
            "expense",
            books["expense"],
            "#/expenses",
            "id => ExpensesPage.showDetail(id)",
        ),
        (
            "cc_charge",
            books["cc_charge"],
            "#/cc-charges",
            "id => CCChargesPage.showFiles(id)",
        ),
        ("journal_entry", books["journal"], "#/journal", "id => JournalPage.view(id)"),
        (
            "bank_entry",
            entry["id"],
            "#/banking",
            f"id => BankingPage.editEntry(id, {books['checking']})",
        ),
        (
            "incoming_lien_waiver",
            waiver.json()["id"],
            f"#/jobs/{job}",
            "id => LienPapers.waiverForm(id)",
        ),
        (
            "lien_notice",
            notice.json()["id"],
            f"#/jobs/{job}",
            f"id => LienPapers.noticeForm(id, {job})",
        ),
        (
            "field_ticket",
            ticket["id"],
            f"#/jobs/{job}",
            """async id => {
            await JobsPage.setTab('fieldtickets');
            await FieldTickets.edit(id);
        }""",
        ),
    ]
    page, handled = _open(browser, company)
    try:
        _no_splash(page)
        image = page.screenshot(clip={"x": 0, "y": 0, "width": 64, "height": 64})
        for kind, record_id, route, open_record in cases:
            name = f"{kind} receipt.png"
            upload = company.post(
                f"/api/attachments/{kind}/{record_id}",
                files={"file": (name, image, "image/png")},
            )
            assert upload.status_code == 201, upload.text
            _visit(page, handled, route)
            page.evaluate(open_record, record_id)
            settle(page, handled)
            link = page.get_by_role("link", name=name, exact=True)
            expected_path = f"/api/attachments/download/{upload.json()['id']}"
            assert link.get_attribute("href", timeout=5000) == expected_path
            link.click(timeout=5000)
            panel = page.locator(".file-preview")
            assert panel.locator("strong").text_content(timeout=5000) == name
            assert panel.get_by_text("Download").get_attribute("href") == link.evaluate(
                "a => a.href"
            )
            page.wait_for_function(
                "() => document.querySelector('.file-preview img')?.naturalWidth === 64",
                timeout=5000,
            )
            page.keyboard.press("Escape")
            assert panel.count() == 0, kind
            assert link.evaluate("a => a === document.activeElement"), kind
    finally:
        page.close()
