"""A new chart account from a journal entry's line and from "+ Add item", in
playwright's Chromium on the bakery's books of tests/test_theme_contrast.py.

A journal line's Account box had no Add button, so an account missing from
the chart meant leaving the entry, and an item added from an invoice or a
bill could only use an account that was already there. Both now open the
panel the bill's Account cell has (account_quick_add.js).

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_browser_items_quick_add import _choose_add  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _theme,
    below_threshold,
    browser_fixture,
    company_fixture,
    settle,
    sweep_of,
)

MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)
JE1 = "#je-lines tr:nth-child(1)"
JE2 = "#je-lines tr:nth-child(2)"
JE_LINE = """(n) => { const r = document.querySelector(`#je-lines tr:nth-child(${n})`);
    const s = r.querySelector('select.je-account');
    const box = r.querySelector('.cbx--je-account .cbx-input');
    return { value: s.value, title: s.title, box: box.value,
        width: box.getBoundingClientRect().width,
        focus: document.activeElement === box,
        right: r.closest('table').getBoundingClientRect().right,
        limit: document.getElementById('modal-body').getBoundingClientRect().right,
        options: [...s.options].map(o => o.textContent), panel: !!r.querySelector('.aqa-panel') }; }"""


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _account(company, name):
    made = [a for a in _ok(company.get("/api/accounts")) if a["name"] == name]
    assert len(made) == 1, made
    return made[0]


def _form(browser, company, route, form):
    page, handled = _open_at(browser, company, route)
    page.evaluate(f"async () => {{ await {form}; }}")
    page.wait_for_function(MODAL_SHOWN, timeout=5000)
    settle(page, handled)
    return page, handled


def _pick_account(page, row, account_id):
    page.evaluate(
        f"""(id) => {{ const s = document.querySelector('{row} select.je-account');
            s.value = String(id); s.dispatchEvent(new Event('change', {{ bubbles: true }})); }}""",
        account_id,
    )


def test_an_account_added_from_a_journal_line_is_picked_there_and_posts(
    browser, company, books
):
    chart = _ok(company.get("/api/accounts"))
    cash = next(a for a in chart if a["account_number"] == "1000")
    parent = next(a for a in chart if a["account_number"] == "6100")
    page, handled = _form(browser, company, "#/journal", "JournalPage.showForm()")
    try:
        _pick_account(page, JE2, cash["id"])
        page.fill(f"{JE1} .je-desc", "Diesel for the van")
        page.click(f"{JE1} .aqa-add")
        page.wait_for_selector(f"{JE1} .aqa-panel .aqa-name")
        types = page.evaluate(
            f"() => [...document.querySelector('{JE1} .aqa-type').options].map(o => o.value)"
        )
        sweeps = {}
        for theme in ("dark", "light"):
            _theme(page, theme)
            sweeps[(theme, "journal line")] = page.evaluate(
                sweep_of(f"document.querySelector('{JE1} .aqa-panel')")
            )
        page.select_option(f"{JE1} .aqa-parent", str(parent["id"]))
        page.fill(f"{JE1} .aqa-name", "Van Diesel")
        page.fill(f"{JE1} .aqa-number", "6107")
        # Enter saves the account, not the entry
        page.press(f"{JE1} .aqa-number", "Enter")
        page.wait_for_selector(f"{JE1} .aqa-panel", state="detached", timeout=5000)
        settle(page, handled)
        still_open = page.evaluate(MODAL_SHOWN)
        first, second = page.evaluate(JE_LINE, 1), page.evaluate(JE_LINE, 2)
        desc = page.input_value(f"{JE1} .je-desc")
        page.fill("#modal-body input[name=description]", "Van fuel")
        page.fill(f"{JE1} .je-debit", "40")
        page.fill(f"{JE2} .je-credit", "40")
        page.click("#je-submit")
        page.wait_for_function(f"!({MODAL_SHOWN})()", timeout=5000)
        settle(page, handled)
    finally:
        page.close()

    assert types == ["expense", "income", "cogs", "asset", "liability", "equity"]
    assert all(sweeps.values()) and below_threshold(sweeps) == []
    made = _account(company, "Van Diesel")
    assert (made["account_type"], made["parent_id"]) == ("expense", parent["id"])
    name = "6107 - Auto & Truck Expense: Van Diesel"
    assert still_open is True and desc == "Diesel for the van"
    assert first["value"] == str(made["id"]) and first["panel"] is False
    assert first["box"] == name and first["title"] == name and first["focus"]
    assert first["width"] >= 120 and first["right"] <= first["limit"], first
    # the other line keeps its choice and offers it under its parent
    assert second["value"] == str(cash["id"])
    assert second["options"].index(name) == 1 + second["options"].index(
        "6100 - Auto & Truck Expense"
    )
    entries = _ok(company.get("/api/journal"))["entries"]
    entry = _ok(company.get(f"/api/journal/{max(e['id'] for e in entries)}"))
    assert [(ln["account_id"], float(ln["debit"])) for ln in entry["lines"]] == [
        (made["id"], 40.0),
        (cash["id"], 0.0),
    ]


def test_the_memorized_journal_entry_has_it_and_escape_closes_the_panel_only(
    browser, company, books
):
    page, handled = _form(
        browser, company, "#/memorized", "MemorizedPage.showJournalForm()"
    )
    try:
        page.click(f"{JE2} .aqa-add")
        page.wait_for_selector(f"{JE2} .aqa-panel .aqa-name")
        page.keyboard.type("Not this one")
        page.keyboard.press("Escape")
        settle(page, handled)
        escaped, open_after = page.evaluate(JE_LINE, 2), page.evaluate(MODAL_SHOWN)
        page.click(f"{JE2} .aqa-add")
        page.fill(f"{JE2} .aqa-name", "Memorized Dues")
        page.click(f"{JE2} .aqa-save")
        page.wait_for_selector(f"{JE2} .aqa-panel", state="detached", timeout=5000)
        settle(page, handled)
        line = page.evaluate(JE_LINE, 2)
    finally:
        page.close()
    assert escaped["panel"] is False and escaped["focus"] and open_after is True
    assert line["value"] == str(_account(company, "Memorized Dues")["id"])
    names = [a["name"] for a in _ok(company.get("/api/accounts"))]
    assert "Not this one" not in names


@pytest.mark.parametrize(
    "route, form, lines, item, account, kind, field",
    [
        (
            "#/invoices",
            "InvoicesPage.showForm()",
            "#inv-lines",
            "Oven rental",
            "Rental Income",
            "income",
            "income_account_id",
        ),
        (
            "#/bills",
            "BillsPage.showForm()",
            "#bill-lines",
            "Rye hulls",
            "Grain Byproducts",
            "cogs",
            "expense_account_id",
        ),
    ],
)
def test_an_item_added_on_a_document_can_have_a_new_account(
    browser, company, books, route, form, lines, item, account, kind, field
):
    row = f"{lines} tr:nth-child(1)"
    page, handled = _form(browser, company, route, form)
    try:
        _choose_add(page, page.locator(f"{row} .cbx--line-item .cbx-input"), item)
        page.wait_for_selector(f"{row} .iqa-form .iqa-name")
        page.fill(f"{row} .iqa-name", item)
        page.wait_for_function(
            f"() => document.querySelector('{row} .iqa-account').options.length > 1",
            timeout=5000,
        )
        page.click(f"{row} .iqa-form .aqa-add")
        page.wait_for_selector(f"{row} .iqa-form .aqa-panel .aqa-name")
        types = page.evaluate(
            f"() => [...document.querySelector('{row} .iqa-form .aqa-type').options].map(o => o.value)"
        )
        page.fill(f"{row} .iqa-form .aqa-name", account)
        # Enter in the panel saves the account, not the item around it
        page.press(f"{row} .iqa-form .aqa-name", "Enter")
        page.wait_for_selector(
            f"{row} .iqa-form .aqa-panel", state="detached", timeout=5000
        )
        settle(page, handled)
        # the item's type no longer moves the account that was made for it
        page.select_option(f"{row} .iqa-type", "material")
        picked = page.evaluate(
            f"""() => {{ const s = document.querySelector('{row} .iqa-account');
                return s.options[s.selectedIndex].textContent; }}"""
        )
        early = _ok(company.get("/api/items", params={"q": item}))
        page.click(f"{row} .iqa-save")
        page.wait_for_selector(f"{row} .iqa-form", state="detached", timeout=5000)
        settle(page, handled)
        on_line = page.evaluate(
            f"() => {{ const s = document.querySelector('{row} select.line-account'); return s && s.value; }}"
        )
    finally:
        page.close()
    made = _account(company, account)
    assert types == [kind] and made["account_type"] == kind
    assert picked == account and early == []
    items = _ok(company.get("/api/items", params={"q": item}))
    assert [i[field] for i in items] == [made["id"]]
    # a bill's line takes the item's account, which its picker now offers
    assert on_line == (str(made["id"]) if kind == "cogs" else None)
