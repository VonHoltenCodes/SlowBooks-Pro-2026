"""To review is a paged list (#1686), in playwright's Chromium on the
bakery's books of tests/test_theme_contrast.py.

A year of statement lines imported at once was drawn whole, every line with
its category, name and job pickers, and the window stopped answering: a
thousand lines took over a minute to open and froze for half a minute after
each Add. The list is now the list every other list is (#1647): the page in
view is in the document, under the one pager.

What must still hold on it: a line added leaves and the page stays full (the
next page's first line moves up), with what was typed on another row kept;
a page turned has its pickers filled and no tick carried over; and Exclude
all shown means the lines in view, not the whole list.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.app_questions import on_question
from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

EXTRA = 130


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _waiting(company, books):
    """The lines To review holds, in the order the list reads them."""
    return [
        t["id"]
        for t in _ok(
            company.get(
                f"/api/banking/transactions?bank_account_id={books['bank']}"
                "&status=unmatched&skip=0&limit=1000"
            )
        )
    ]


def _import_many(company, books):
    rows = ["Date,Description,Amount"]
    for i in range(EXTRA):
        rows.append(f"09/{(i % 28) + 1:02d}/2026,PAGER LINE {i:03d},-{i + 1}.25")
    out = _ok(
        company.post(
            f"/api/bank-import/import-csv/{books['bank']}",
            files={"file": ("many.csv", "\n".join(rows).encode(), "text/csv")},
        )
    )
    assert out["imported"] == EXTRA, out


ROWS = """() => [...document.querySelectorAll(
    '#review-list-table tbody tr[data-review-line]')].map(tr => Number(tr.dataset.reviewLine))"""
COUNT = "() => document.getElementById('review-list-count').textContent.trim()"


def _filled(page, line):
    page.wait_for_function(
        f"() => document.getElementById('cat-{line}').options.length > 1",
        timeout=5000,
    )


def test_a_long_list_is_paged_and_an_add_keeps_the_page_full(browser, company, books):
    _import_many(company, books)
    waiting = _waiting(company, books)
    n = len(waiting)
    assert n > 100
    expense = next(
        a["id"]
        for a in _ok(company.get("/api/accounts"))
        if a["account_type"] == "expense"
    )
    page, handled = _open_at(browser, company, f"#/banking/{books['checking']}")
    settle(page, handled)
    try:
        _filled(page, waiting[0])
        # one page of the list is in the document, and the pager names it all
        assert page.evaluate(ROWS) == waiting[:100]
        assert page.evaluate(COUNT) == f"Records 1–100 of {n}"
        assert f"To review — {n} statement lines" in page.text_content(
            "#reg-review .card-header"
        )
        # something typed on another row, and the row itself marked
        kept = waiting[4]
        page.fill(f"#rv-memo-{kept}", "kept while another line is added")
        page.evaluate(
            f"() => {{ document.querySelector('tr[data-review-line=\"{kept}\"]').dataset.mark = 'same row'; }}"
        )
        # the first line is added: it leaves, and the 101st moves up
        first = waiting[0]
        page.select_option(f"#cat-{first}", str(expense))
        page.click(f"tr:has(#cat-{first}) button.btn-primary:text-is('Add')")
        page.wait_for_function(
            f"() => !document.querySelector('tr[data-review-line=\"{first}\"]')"
        )
        page.wait_for_function(
            f"() => document.getElementById('review-list-count').textContent.includes('of {n - 1}')",
            timeout=10000,
        )
        left = [i for i in waiting if i != first]
        assert page.evaluate(ROWS) == left[:100]
        assert page.evaluate(COUNT) == f"Records 1–100 of {n - 1}"
        assert f"To review — {n - 1} statement lines" in page.text_content(
            "#reg-review .card-header"
        )
        # the row that was there is the same row, with what was typed on it
        assert (
            page.evaluate(
                f"""() => {{ const tr = document.querySelector('tr[data-review-line="{kept}"]');
                return [tr.dataset.mark, document.getElementById('rv-memo-{kept}').value]; }}"""
            )
            == ["same row", "kept while another line is added"]
        )
        # the line that moved up has its category picker filled
        _filled(page, left[99])

        # the next page: the rest of the list, pickers filled
        page.click("#review-list-pager [data-pager='next']")
        page.wait_for_function(
            "() => document.getElementById('review-list-count').textContent.startsWith('Records 101')"
        )
        assert page.evaluate(ROWS) == left[100:]
        assert page.evaluate(COUNT) == f"Records 101–{n - 1} of {n - 1}"
        _filled(page, left[100])
        # Next has nothing more: the keyboard is on Previous beside it
        assert (
            page.evaluate("() => document.activeElement.getAttribute('data-pager')")
            == "prev"
        )
        # a tick is on a line shown: the page left takes its ticks with it
        page.check("#review-tick-all")
        shown = len(left[100:])
        assert page.inner_text("#review-ticked") == f"{shown} ticked"
        page.click("#review-list-pager [data-pager='prev']")
        page.wait_for_function(
            "() => document.getElementById('review-list-count').textContent.startsWith('Records 1–')"
        )
        assert page.inner_text("#review-ticked") == "none ticked"
        assert page.evaluate(
            "() => { const a = document.getElementById('review-tick-all'); return [a.checked, a.indeterminate]; }"
        ) == [False, False]
        assert page.evaluate(ROWS) == left[:100]
    finally:
        page.close()


def test_exclude_all_shown_is_the_page_in_view(browser, company, books):
    _import_many(company, books)
    waiting = _waiting(company, books)
    n = len(waiting)
    page, handled = _open_at(browser, company, f"#/banking/{books['checking']}")
    settle(page, handled)
    asked = []

    def answer(dialog):
        asked.append(dialog.message)
        dialog.accept()

    on_question(page, answer)
    try:
        _filled(page, waiting[0])
        assert (
            page.get_attribute("#review-exclude-all", "aria-label")
            == "Exclude all shown: 100 statement lines"
        )
        # the last page says its own count
        page.click("#review-list-pager [data-pager='last']")
        page.wait_for_function(
            "() => document.getElementById('review-list-count').textContent.startsWith('Records 101')"
        )
        assert (
            page.get_attribute("#review-exclude-all", "aria-label")
            == f"Exclude all shown: {n - 100} statement lines"
        )
        page.click("#review-list-pager [data-pager='first']")
        page.wait_for_function(
            "() => document.getElementById('review-list-count').textContent.startsWith('Records 1–')"
        )
        page.click("#review-exclude-all")
        page.wait_for_selector(
            "#toast-container .toast:has-text('Excluded 100 statement lines')"
        )
        assert asked and "Exclude all 100 statement lines shown?" in asked[0]
        # the hundred in view went; the rest are still waiting
        assert _waiting(company, books) == waiting[100:]
        page.wait_for_function(
            f"() => document.getElementById('review-list-count').textContent === 'Records 1–{n - 100} of {n - 100}'",
            timeout=10000,
        )
        assert page.evaluate(ROWS) == waiting[100:]
    finally:
        page.close()
