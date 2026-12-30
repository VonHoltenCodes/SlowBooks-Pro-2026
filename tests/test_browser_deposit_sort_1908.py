"""Make Deposits: the payments waiting sort by their headings (#1908), in
playwright's Chromium against the real routes.

The list opens newest first. One press on Method puts the cash payments
together; the heading says how it is sorted (aria-sort) and keeps the
keyboard, as every list's headings do; Enter on a heading sorts too. A row
ticked stays ticked through a sort, and the total with it. Make Deposit
sends the payments in the order the list shows, and the deposit lists them
in that order; from a list no heading sorted it lists them oldest first, as
it always has.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_list_pager_1647 import _in_the_app  # noqa: E402

ROWS = """() => [...document.querySelectorAll('#dep-pending-table tbody tr')]
    .map(tr => [...tr.cells].map(td => td.textContent.trim()))"""
TICKED = """() => [...document.querySelectorAll('#dep-pending-table .dep-check')]
    .filter(cb => cb.checked).map(cb => Number(cb.dataset.lineid))"""
LINES = """() => [...document.querySelectorAll('#dep-pending-table .dep-check')]
    .map(cb => Number(cb.dataset.lineid))"""
SORTED = """() => [...document.querySelectorAll('#dep-pending-table thead th[aria-sort]')]
    .filter(th => th.getAttribute('aria-sort') !== 'none')
    .map(th => [th.textContent.trim().replace(/\\s*[▲▼]$/, ''), th.getAttribute('aria-sort')])"""


def _receive(client, cid, amount, date, check=None, method="Check"):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": cid,
            "date": date,
            "amount": amount,
            "method": method,
            "check_number": check,
            "allocations": [],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _waiting(client):
    """Checks and cash, turn about, from three customers."""
    who = {
        name: client.post("/api/customers", json={"name": name}).json()["id"]
        for name in ("Acme Diner", "Birch Bakery", "Cedar Cafe")
    }
    _receive(client, who["Cedar Cafe"], "332.30", "2026-09-10", check="4420")
    _receive(client, who["Acme Diner"], "25.00", "2026-09-11", method="Cash")
    _receive(client, who["Birch Bakery"], "100.00", "2026-09-12", check="99")
    _receive(client, who["Acme Diner"], "60.00", "2026-09-13", method="Cash")
    pending = client.get("/api/deposits/pending").json()
    return {float(p["amount"]): p["transaction_line_id"] for p in pending}


def test_the_headings_sort_and_the_ticks_stay(client, seed_accounts):
    line = _waiting(client)

    def test(page):
        page.locator("#dep-pending-table .dep-check").first.wait_for()
        # newest first, and no heading says it is sorted
        assert [r[5] for r in page.evaluate(ROWS)] == ["Cash", "Check", "Cash", "Check"]
        assert page.evaluate(SORTED) == []
        # the oldest check and the newest cash are ticked
        page.check(f".dep-check[data-lineid='{line[332.30]}']")
        page.check(f".dep-check[data-lineid='{line[60.00]}']")
        assert "Selected: $392.30 (2 items)" in page.inner_text("#deposit-total")
        # one press on Method: the cash together, then the checks
        page.locator("#dep-pending-table th button.th-sort", has_text="Method").click()
        assert [r[5] for r in page.evaluate(ROWS)] == ["Cash", "Cash", "Check", "Check"]
        assert page.evaluate(SORTED) == [["Method", "ascending"]]
        # the keyboard is still on the heading pressed
        assert page.evaluate("() => document.activeElement.textContent.trim()") == (
            "Method ▲"
        )
        # the same two rows are ticked, and the total stands
        assert sorted(page.evaluate(TICKED)) == sorted([line[332.30], line[60.00]])
        assert "Selected: $392.30 (2 items)" in page.inner_text("#deposit-total")
        # the heading box says some, not all, are ticked
        assert page.evaluate(
            "() => { const a = document.getElementById('dep-select-all');"
            " return [a.checked, a.indeterminate]; }"
        ) == [False, True]
        # Enter on a heading sorts as a click does: Amount, smallest first
        page.locator("#dep-pending-table th button.th-sort", has_text="Amount").focus()
        page.keyboard.press("Enter")
        assert [r[6] for r in page.evaluate(ROWS)] == [
            "$25.00",
            "$60.00",
            "$100.00",
            "$332.30",
        ]
        assert page.evaluate(SORTED) == [["Amount", "ascending"]]
        # Check # / Ref by the number: check 99 before check 4420
        page.locator("#dep-pending-table th button.th-sort", has_text="Check #").click()
        assert [r[4] for r in page.evaluate(ROWS)] == [
            "",
            "",
            "Check 99",
            "Check 4420",
        ]
        # Received From, then Date (newest first on its first press)
        page.locator(
            "#dep-pending-table th button.th-sort", has_text="Received From"
        ).click()
        assert [r[2] for r in page.evaluate(ROWS)] == [
            "Acme Diner",
            "Acme Diner",
            "Birch Bakery",
            "Cedar Cafe",
        ]
        page.locator("#dep-pending-table th button.th-sort", has_text="Date").click()
        assert page.evaluate(SORTED) == [["Date", "descending"]]
        assert sorted(page.evaluate(TICKED)) == sorted([line[332.30], line[60.00]])

    _in_the_app(client, "#/deposits", test)


def test_the_deposit_lists_them_in_the_order_sorted(client, seed_accounts):
    line = _waiting(client)

    def test(page):
        page.locator("#dep-pending-table .dep-check").first.wait_for()
        page.locator("#dep-pending-table th button.th-sort", has_text="Method").click()
        # every payment, by the box in the heading
        page.check("#dep-select-all")
        assert "Selected: $517.30 (4 items)" in page.inner_text("#deposit-total")
        shown = page.evaluate(LINES)
        # cash first: the newest cash is above the older, as the list had them
        assert shown == [line[60.00], line[25.00], line[100.00], line[332.30]]
        page.click("button:text-is('Make Deposit')")
        page.locator("#toast-container .toast", has_text="Deposited $517.30").wait_for()
        made = client.get("/api/deposits?limit=5").json()
        dep = client.get(f"/api/deposits/{made[0]['id']}").json()
        assert [p["transaction_line_id"] for p in dep["payments"]] == shown
        assert [p["method"] for p in dep["payments"]] == [
            "Cash",
            "Cash",
            "Check",
            "Check",
        ]

    _in_the_app(client, "#/deposits", test)


def test_a_list_nobody_sorted_deposits_oldest_first_as_before(client, seed_accounts):
    line = _waiting(client)

    def test(page):
        page.locator("#dep-pending-table .dep-check").first.wait_for()
        page.check("#dep-select-all")
        # on the page, newest first
        assert page.evaluate(LINES) == [
            line[60.00],
            line[100.00],
            line[25.00],
            line[332.30],
        ]
        page.click("button:text-is('Make Deposit')")
        page.locator("#toast-container .toast", has_text="Deposited $517.30").wait_for()
        made = client.get("/api/deposits?limit=5").json()
        dep = client.get(f"/api/deposits/{made[0]['id']}").json()
        assert [p["transaction_line_id"] for p in dep["payments"]] == [
            line[332.30],
            line[25.00],
            line[100.00],
            line[60.00],
        ]

    _in_the_app(client, "#/deposits", test)
