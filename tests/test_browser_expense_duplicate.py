"""Duplicate an expense, and keep a late receipt scan for review.

Duplicate (QuickBooks' Edit -> Duplicate Check): the Expenses list offers
Duplicate on each expense. It opens Enter Expense filled in with the same
payee, paid-from account, lines, class, job and memo, dated today with the
reference blank. Nothing is saved until Save, the original is untouched, and
a void expense can be copied too.

A late scan: a receipt scan still reading when its form is cancelled, or
when another form opens, no longer lands in the form open by then. The
stored image stays available for review.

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

FORM = """() => {
    const f = document.querySelector('#expense-form');
    if (!f) return null;
    return {
        date: f.date.value,
        reference: f.reference.value,
        memo: f.memo.value,
        paid_from: f.paid_from_account_id.value,
        amount: f.amount.value,
        replacing: f.hasAttribute('data-replace-of'),
        lines: [...document.querySelectorAll('#expense-lines tr')].map(r => ({
            account: r.querySelector('.line-account').value,
            memo: r.querySelector('.line-desc').value,
            amount: r.querySelector('.line-amt').value,
        })),
    };
}"""


@pytest.fixture(autouse=True)
def _no_edit_question(company):
    company.put(
        "/api/settings",
        json={"warn_edit_transaction": "false", "warn_date_past": "false"},
    )


@pytest.fixture
def paid(client, seed_accounts):
    a = {n: acct.id for n, acct in seed_accounts.items()}
    lines = [
        {"account_id": a["6300"], "amount": "40.00", "description": "Coffee"},
        {"account_id": a["6400"], "amount": "12.50", "description": "Paper"},
    ]
    r = client.post(
        "/api/expenses",
        json={
            "date": "2026-09-10",
            "payee": "Corner Supply Co.",
            "paid_from_account_id": a["1000"],
            "amount": "52.50",
            "reference": "1042",
            "memo": "Office run",
            "lines": lines,
        },
    )
    assert r.status_code in (200, 201), r.text
    return {"id": r.json()["id"], "lines": lines, "a": a}


def test_duplicate_opens_a_new_expense_dated_today_with_the_same_details(
    browser, company, client, paid
):
    before = len(client.get("/api/expenses").json())  # the books have their own
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/expenses")
        page.evaluate(f"""async () => {{
            document.querySelector("button[onclick='ExpensesPage.duplicate({paid['id']})']").click();
            await new Promise(r => setTimeout(r, 300)); }}""")
        settle(page, handled)
        got = page.evaluate(FORM)
        today = page.evaluate("() => todayISO()")
        assert got["date"] == today
        assert got["reference"] == ""
        assert got["memo"] == "Office run"
        assert got["paid_from"] == str(paid["a"]["1000"])
        assert got["replacing"] is False  # a new expense, not an edit
        assert [(l["account"], l["memo"], l["amount"]) for l in got["lines"]] == [
            (str(l["account_id"]), l["description"], l["amount"]) for l in paid["lines"]
        ]
        # nothing saved yet; the original is as it was
        assert len(client.get("/api/expenses").json()) == before
        page.evaluate("() => closeModal()")
    finally:
        page.close()
    original = client.get(f"/api/expenses/{paid['id']}").json()
    assert original["status"] != "void" and original["reference"] == "1042"


def test_a_void_expense_can_be_duplicated(browser, company, client, paid):
    assert client.post(f"/api/expenses/{paid['id']}/void").status_code == 200
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/expenses")
        assert (
            page.locator(
                f"button[onclick='ExpensesPage.duplicate({paid['id']})']"
            ).count()
            == 1
        )
        page.evaluate(f"async () => {{ await ExpensesPage.duplicate({paid['id']}); }}")
        settle(page, handled)
        assert page.evaluate(FORM)["memo"] == "Office run"
        page.evaluate("() => closeModal()")
    finally:
        page.close()


def test_a_late_scan_is_kept_without_filling_the_next_form(browser, company):
    """The scan's answer is held back until after Cancel and a new form:
    it must not fill that form, and its stored image is kept."""
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/expenses")
        page.evaluate("""() => {
            window._deleted = [];
            const realFetch = window.fetch;
            window.fetch = (url, opts) => {
                if (String(url).includes('/api/ocr/receipt')) {
                    return new Promise(res => { window._answer = () => res(new Response(
                        JSON.stringify({ state: 'waiting', intake_id: 77 }),
                        { status: 200, headers: { 'Content-Type': 'application/json' } })); });
                }
                if (String(url).includes('/api/ocr/intake/')
                        && (opts || {}).method === 'DELETE') {
                    window._deleted.push(String(url));
                    return Promise.resolve(new Response('{}', { status: 200 }));
                }
                return realFetch(url, opts);
            };
        }""")
        page.evaluate("async () => { await ExpensesPage.showForm(); }")
        settle(page, handled)
        page.evaluate(
            """() => { window._applied = 0;
               window._scanning = ScanHelper.scan(new Blob(['x']), () => { window._applied++; }); }"""
        )
        page.evaluate("async () => { await ScanHelper.discard(); closeModal(); }")
        page.evaluate("async () => { await ExpensesPage.showForm(); }")
        settle(page, handled)
        page.evaluate("async () => { window._answer(); await window._scanning; }")
        assert page.evaluate("() => window._applied") == 0
        assert page.evaluate("() => window._deleted") == []
        page.evaluate("() => closeModal()")
    finally:
        page.close()


def test_closed_form_receipt_opens_from_corner_and_dashboard(
    browser, company, monkeypatch
):
    from tests.test_company_files import _scan
    from tests.splash import NO_SPLASH

    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/expenses")
        page.evaluate(NO_SPLASH)
        page.evaluate("async () => { await ExpensesPage.showForm(); }")

        key = _scan(company, monkeypatch)
        page.evaluate(
            """key => {
            ScanHelper.upload = async () => ({state:'waiting', intake_id:key});
            ScanHelper.scan(null, ExpensesPage._applyScan);
            closeModal();
        }""",
            key,
        )
        notice = page.locator("#toast-container .toast").filter(
            has_text="Your receipt from ACME OFFICE SUPPLY is ready"
        )
        notice.get_by_text("Open").click(timeout=8000)
        page.wait_for_function(
            "() => document.querySelector('#expense-form [name=amount]')?.value === '76.93'"
        )
        page.evaluate("() => closeModal()")
        _visit(page, handled, "#/")
        page.evaluate("""async () => {
            const data = await API.get('/dashboard/data?ids=receipts_review');
            document.querySelector('#page-content').innerHTML = DashboardPage.renderers.receipts_review(data.receipts_review);
        }""")
        row = page.locator("[data-receipt-id]")
        assert "Ready" in row.inner_text()
        row.get_by_text("Bill", exact=True).click()
        page.wait_for_function(
            "key => !!document.querySelector('#bill-form') && ScanHelper._intakeId === key",
            arg=key,
        )
    finally:
        page.close()


def test_multi_receipt_upload_review_discard_and_open(
    browser, company, monkeypatch, tmp_path
):
    from app.services import ocr_engines
    from tests.splash import NO_SPLASH
    from tests.test_company_files import PNG_ACME

    class _FakeEngine:
        def unavailable_reason(self):
            return None

        def recognize(self, _data):
            return ocr_engines.OcrResult(
                text="ACME OFFICE SUPPLY\n08/14/2026\nTOTAL $76.93\n",
                words=[],
                engine="fake",
                language="eng",
            )

    monkeypatch.setattr(ocr_engines, "get_engine", lambda *_a, **_k: _FakeEngine())
    monkeypatch.setattr(
        ocr_engines,
        "engine_status",
        lambda *_a, **_k: {
            "available": True,
            "version": "1.0",
            "languages": ["eng"],
            "engine": "fake",
        },
    )

    f1 = tmp_path / "receipt-one.png"
    f2 = tmp_path / "receipt-two.png"
    f1.write_bytes(PNG_ACME)
    f2.write_bytes(PNG_ACME)

    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/expenses")
        page.evaluate(NO_SPLASH)
        page.evaluate("() => { ScanHelper._uploadPaceMs = 10; }")
        page.get_by_role("button", name="Scan Receipts").click()
        page.locator("#receipt-exp-files").set_input_files([str(f1), str(f2)])

        page.locator(".receipt-batch-progress", has_text="2 of 2 ready").wait_for(
            timeout=10000
        )
        rows = page.locator("#expenses-receipt-review [data-receipt-id]")
        assert rows.count() == 2
        assert "Ready" in rows.nth(0).inner_text()
        assert "ACME OFFICE SUPPLY" in rows.nth(0).inner_text()

        # Discard the first receipt after confirming.
        rows.nth(0).get_by_text("Discard", exact=True).click()
        page.locator(".choice-overlay").get_by_role("button", name="OK").click()
        page.locator(
            "#toast-container .toast", has_text="Receipt scan discarded"
        ).wait_for(timeout=5000)
        page.wait_for_function(
            "() => document.querySelectorAll('#expenses-receipt-review [data-receipt-id]').length === 1"
        )

        # Open the remaining ready receipt into an Expense form.
        rows.nth(0).get_by_text("Expense", exact=True).click()
        page.wait_for_function(
            "() => document.querySelector('#expense-form [name=amount]')?.value === '76.93'"
        )
        page.evaluate("() => closeModal()")
    finally:
        page.close()
