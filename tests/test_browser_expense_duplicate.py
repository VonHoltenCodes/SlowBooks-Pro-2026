"""Duplicate an expense, and a late receipt scan is dropped.

Duplicate (QuickBooks' Edit -> Duplicate Check): the Expenses list offers
Duplicate on each expense. It opens Enter Expense filled in with the same
payee, paid-from account, lines, class, job and memo, dated today with the
reference blank. Nothing is saved until Save, the original is untouched, and
a void expense can be copied too.

A late scan: a receipt scan still reading when its form is cancelled, or
when another form opens, no longer lands in the form open by then. The
result is dropped and its stored image deleted.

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
        page.evaluate(
            f"""async () => {{
            document.querySelector("button[onclick='ExpensesPage.duplicate({paid['id']})']").click();
            await new Promise(r => setTimeout(r, 300)); }}"""
        )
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


def test_a_scan_still_reading_when_the_form_is_cancelled_is_dropped(browser, company):
    """The scan's answer is held back until after Cancel and a new form:
    it must not fill that form, and its stored image is deleted."""
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/expenses")
        page.evaluate(
            """() => {
            window._deleted = [];
            const realFetch = window.fetch;
            window.fetch = (url, opts) => {
                if (String(url).includes('/api/ocr/receipt')) {
                    return new Promise(res => { window._answer = () => res(new Response(
                        JSON.stringify({ ocr_available: true, intake_id: 77,
                                         vendor: 'Late Scan Ltd', total: 999.99 }),
                        { status: 200, headers: { 'Content-Type': 'application/json' } })); });
                }
                if (String(url).includes('/api/ocr/intake/')
                        && (opts || {}).method === 'DELETE') {
                    window._deleted.push(String(url));
                    return Promise.resolve(new Response('{}', { status: 200 }));
                }
                return realFetch(url, opts);
            };
        }"""
        )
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
        assert page.evaluate(
            "() => window._deleted.some(u => u.endsWith('/api/ocr/intake/77'))"
        )
        page.evaluate("() => closeModal()")
    finally:
        page.close()
