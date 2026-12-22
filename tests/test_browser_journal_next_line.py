"""A journal entry keeps a blank line under its last one, in playwright's
Chromium on the bakery's books of tests/test_theme_contrast.py.

Every line after the second needed + Add Line. Starting the last line now
opens the next, on the journal entry and the memorized journal entry, so
the keyboard walks from one line to the next. Blank lines are not saved,
and a blank line never makes the "no class is chosen" question ask.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.app_questions import on_question  # noqa: E402
from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

MODAL_SHOWN = (
    "() => !document.getElementById('modal-overlay').classList.contains('hidden')"
)
COUNT = "() => document.querySelectorAll('#je-lines tr').length"
FOCUS = """() => { const a = document.activeElement; const r = a.closest('#je-lines tr');
    return [r ? [...r.parentElement.children].indexOf(r) + 1 : 0,
        a.closest('.cbx--je-account') ? 'account' : a.className.split(' ')[0]]; }"""


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _form(browser, company, route, form):
    page, handled = _open_at(browser, company, route)
    page.evaluate(f"async () => {{ await {form}; }}")
    page.wait_for_function(MODAL_SHOWN, timeout=5000)
    settle(page, handled)
    return page, handled


def _row(n):
    return f"#je-lines tr:nth-child({n})"


def _latest(company):
    entries = _ok(company.get("/api/journal"))["entries"]
    return _ok(company.get(f"/api/journal/{max(e['id'] for e in entries)}"))


def test_the_keyboard_enters_a_whole_entry_without_add_line(browser, company, books):
    typed = [("6000", "debit", "10"), ("6100", "debit", "20"), ("1000", "credit", "30")]
    page, handled = _form(browser, company, "#/journal", "JournalPage.showForm()")
    counts, places = [page.evaluate(COUNT)], []
    try:
        page.fill("#modal-body input[name=description]", "Three lines, no mouse")
        page.focus(f"{_row(1)} .cbx--je-account .cbx-input")
        for number, side, amount in typed:
            settle(page, handled)
            places.append(page.evaluate(FOCUS))
            page.keyboard.type(number)
            page.wait_for_selector("#cbx-listbox [role=option][aria-selected=true]")
            page.keyboard.press("Tab")  # takes the account, on to the next box
            row = f"document.activeElement.closest('tr').querySelector('.je-{side}')"
            while not page.evaluate(f"() => document.activeElement === {row}"):
                page.keyboard.press("Tab")
            page.keyboard.press("ControlOrMeta+a")
            page.keyboard.type(amount)
            counts.append(page.evaluate(COUNT))
            # past the credit and Remove line, on to the next line's account
            while page.evaluate(FOCUS)[0] == len(places):
                page.keyboard.press("Tab")
        settle(page, handled)
        places.append(page.evaluate(FOCUS))
        page.click("#je-submit")
        page.wait_for_function(f"!({MODAL_SHOWN})()", timeout=5000)
        settle(page, handled)
    finally:
        page.close()
    # two to start with; the second and third lines each open one, once
    assert counts == [2, 2, 3, 4]
    assert places == [[n, "account"] for n in (1, 2, 3, 4)]
    entry = _latest(company)
    assert entry["description"] == "Three lines, no mouse"
    assert [(float(ln["debit"]), float(ln["credit"])) for ln in entry["lines"]] == [
        (10, 0),
        (20, 0),
        (0, 30),
    ]


def test_an_entry_opened_to_edit_has_a_blank_line_and_saves_as_it_was(
    browser, company, books
):
    chart = {a["account_number"]: a["id"] for a in _ok(company.get("/api/accounts"))}
    made = _ok(
        company.post(
            "/api/journal",
            json={
                "date": _latest(company)["date"],
                "description": "Two lines",
                "lines": [
                    {"account_id": chart["6000"], "debit": 5, "credit": 0},
                    {"account_id": chart["1000"], "debit": 0, "credit": 5},
                ],
            },
        )
    )
    page, handled = _form(
        browser, company, "#/journal", f"JournalPage.editEntry({made['id']})"
    )
    on_question(page, lambda d: d.accept())
    try:
        opened = page.evaluate(COUNT)
        # a change to a line that is not the last opens nothing
        page.fill(f"{_row(1)} .je-desc", "Ads")
        after = page.evaluate(COUNT)
        page.click("#modal-body button[type=submit]")
        page.wait_for_function(f"!({MODAL_SHOWN})()", timeout=5000)
        settle(page, handled)
    finally:
        page.close()
    assert (opened, after) == (3, 3)
    lines = _ok(company.get(f"/api/journal/{made['id']}"))["lines"]
    assert [ln["description"] or "" for ln in lines] == ["Ads", ""]


def test_the_memorized_journal_entry_keeps_one_too(browser, company, books):
    page, handled = _form(
        browser, company, "#/memorized", "MemorizedPage.showJournalForm()"
    )
    try:
        counts = [page.evaluate(COUNT)]
        for n in (2, 3):
            page.fill(f"{_row(n)} .je-debit", "1")
            counts.append(page.evaluate(COUNT))
        # a zero is not an amount
        page.fill(f"{_row(4)} .je-debit", "0")
        counts.append(page.evaluate(COUNT))
    finally:
        page.close()
    assert counts == [2, 3, 4, 4]


def test_a_blank_line_does_not_ask_for_a_class(browser, company, books):
    page, _ = _form(browser, company, "#/journal", "JournalPage.showForm()")
    try:
        asked = page.evaluate("""async () => {
                const row = (cls, amount) => { const tr = document.createElement('tr');
                    tr.innerHTML = `<td><input class="je-debit" value="${amount}"><input class="x-fund" value="${cls}"></td>`;
                    return tr; };
                const body = document.createElement('tbody'); body.id = 'cw-lines';
                const table = document.createElement('table'); table.append(body);
                document.body.append(table);
                const asks = window.askConfirm, on = App.settings.class_warn_blank;
                let n = 0; window.askConfirm = async () => { n += 1; return true; };
                App.settings.class_warn_blank = 'true';
                const seen = [];
                const form = { class_id: { value: '' } };
                const lines = { rows: '#cw-lines tr', cls: 'x', used: JournalPage.lineStarted };
                for (const rows of [[['7', '5'], ['', '0']], [['7', '5'], ['', '5']]]) {
                    n = 0; body.replaceChildren(...rows.map(r => row(...r)));
                    await ClassWarn.ok(form, lines); seen.push(n);
                }
                window.askConfirm = asks; App.settings.class_warn_blank = on; table.remove();
                return seen; }""")
    finally:
        page.close()
    # a blank line under classed ones is quiet; a real one without a class asks
    assert asked == [0, 1]


@pytest.mark.parametrize("editing", [False, True], ids=["new", "edit"])
def test_a_value_opens_the_line_landing_does_not_and_the_cursor_stays(
    browser, company, books, editing
):
    """The owner's three points on #1688, on a new entry and an edited one:
    the first value on the last line opens the next, the cursor only landing
    there does not, and typing goes on in the box it started in."""
    form = "JournalPage.showForm()"
    if editing:
        chart = {
            a["account_number"]: a["id"] for a in _ok(company.get("/api/accounts"))
        }
        made = _ok(
            company.post(
                "/api/journal",
                json={
                    "date": _latest(company)["date"],
                    "description": "To edit",
                    "lines": [
                        {"account_id": chart["6000"], "debit": 5, "credit": 0},
                        {"account_id": chart["1000"], "debit": 0, "credit": 5},
                    ],
                },
            )
        )
        form = f"JournalPage.editEntry({made['id']})"
    page, handled = _form(browser, company, "#/journal", form)
    try:
        start = page.evaluate(COUNT)
        last = _row(start)
        page.click(f"{last} .cbx--je-account .cbx-input")
        page.keyboard.press("Escape") if page.is_visible("#cbx-listbox") else None
        for cls in (".je-desc", ".je-debit", ".je-credit"):
            page.click(f"{last} {cls}")
        landed = page.evaluate(COUNT)
        page.click(f"{last} .je-debit")
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.type("125.50")
        settle(page, handled)
        typed = page.input_value(f"{last} .je-debit")
        focus, end = page.evaluate(FOCUS), page.evaluate(COUNT)
    finally:
        page.close()
    assert landed == start
    assert typed == "125.50" and focus == [start, "je-debit"]
    assert end == start + 1
