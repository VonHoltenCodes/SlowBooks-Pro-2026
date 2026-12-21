"""#1458: a carried-over bill offers no line changes, and says why.

The QuickBooks Online A/P Aging Detail carry-over makes a bill with one
line on the payable control account and no posting of its own (#713), so
its lines and amount stay as they came. The Edit form used to draw the
shared line grid with Insert line above/below (and the move/remove
controls, Add Line, editable fields), so a person could insert a line and
only find out on Save that a carried bill's lines cannot change. The edit
form now shows the carried lines locked, with no line controls or Add Line,
and says why.
"""

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_qbo_ap_aging_713 import _files  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)


def _carried(client):
    data = client.post("/api/migration/qbo_export/import", files=_files()).json()
    assert data["ok"] is True, data["errors"]
    bills = client.get("/api/bills").json()
    return next(b for b in bills if b["bill_number"] == "B-100")


def test_a_carried_bill_is_marked_carried_on_its_read(client, seed_accounts):
    bill = _carried(client)
    got = client.get(f"/api/bills/{bill['id']}").json()
    assert got["carried_over"] is True
    # a bill entered here is not
    acct = client.get("/api/accounts").json()
    expense = next(a for a in acct if str(a.get("account_number")) == "6000")
    vendor = client.get("/api/vendors").json()[0]
    r = client.post(
        "/api/bills",
        json={
            "vendor_id": vendor["id"],
            "date": "2026-09-01",
            "lines": [
                {
                    "description": "Supplies",
                    "account_id": expense["id"],
                    "quantity": 1,
                    "rate": 10,
                }
            ],
        },
    )
    assert r.status_code == 201, r.text
    normal = client.get(f"/api/bills/{r.json()['id']}").json()
    assert normal["carried_over"] is False


def _open_carried(browser, company):
    bill = _carried(company)
    page, handled = _open_at(browser, company, "#/bills", height=900)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.evaluate("async (id) => { await BillsPage.showForm(id); }", bill["id"])
    page.wait_for_function(MODAL_SHOWN)
    page.locator("#bill-lines tr").first.wait_for(state="attached")
    settle(page, handled)
    return page, bill, errors


FORM_STATE = """() => {
    const body = document.getElementById('bill-lines');
    const rows = [...body.querySelectorAll(':scope > tr')];
    const fields = [...body.querySelectorAll('input, select, textarea')];
    const quick = [...body.querySelectorAll('.aqa-add, .np-split')];
    const add = [...document.querySelectorAll('#bill-form button')]
        .find(b => /Add Line/i.test(b.textContent.trim()));
    const notes = [...document.querySelectorAll('#modal-body [role="status"], #modal-body .hint')]
        .map(n => n.textContent.trim()).join(' ');
    return {
        rows: rows.length,
        controls: body.querySelectorAll('[data-line-order]').length,
        fields: fields.length,
        enabledFields: fields.filter(f => !f.disabled).length,
        quick: quick.length,
        add: !!add && add.offsetParent !== null && !add.disabled,
        notes,
    };
}"""


def test_a_carried_bills_edit_form_offers_no_line_changes_and_says_why(
    browser, company
):
    page, bill, errors = _open_carried(browser, company)
    try:
        state = page.evaluate(FORM_STATE)
        assert state["rows"] == 1, state
        assert state["controls"] == 0, state
        assert state["fields"] > 0 and state["enabledFields"] == 0, state
        assert state["quick"] == 0, state
        assert state["add"] is False, state
        assert "carried over from QuickBooks Online" in state["notes"], state
        assert "lines and amount stay as they came" in state["notes"], state

        # the insert and move keys do nothing on its locked line
        page.evaluate(
            "() => document.querySelector('#bill-lines .line-desc').focus()"
        )
        for key in (
            "Alt+Enter",
            "Alt+Shift+Enter",
            "Alt+ArrowUp",
            "Alt+ArrowDown",
        ):
            page.keyboard.press(key)
        assert page.evaluate(FORM_STATE)["rows"] == 1

        # the carried line is still collected as it came (its id and account)
        sent = page.evaluate("() => BillsPage.collectLines().lines")
        assert len(sent) == 1, sent
        assert sent[0]["id"] == bill["lines"][0]["id"], sent
        assert sent[0]["account_id"] == bill["lines"][0]["account_id"], sent
        assert errors == [], errors
    finally:
        page.close()
