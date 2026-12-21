"""The Financial Statements Pack's follow-ups (#1459): each statement beside
the prior period or the prior year, a statement of changes in equity that
ties to the Balance Sheet to the cent, the accountant's notes as the last
statement page, a darker and larger page legend, and the Balance Sheet
first as a choice.

The pages are checked as the HTML the PDF is drawn from (pdf_service's
_write_pdf captured), as tests/test_statements_pack_accountant.py does."""

import re
from datetime import date
from html import unescape
from pathlib import Path

import pytest

from app.routes.reports import pack_pages
from app.services import fiscal_calendar as fc
from app.services import fiscal_ranges
from app.services import pdf_service
from app.services import statements_pack as sp
from app.services.terminology import Terms

ROOT = Path(__file__).resolve().parents[1]
QS = "start_date=2026-01-01&end_date=2026-12-31"
PACK = f"/api/reports/financial-statements/pdf?{QS}"


@pytest.fixture
def pages(monkeypatch):
    out = []

    def write(html_str):
        out.append(html_str)
        return b"%PDF-1.7 stand-in"

    monkeypatch.setattr(pdf_service, "_write_pdf", write)
    return out


def _entry(client, day, debit, credit, amount, text):
    r = client.post(
        "/api/journal",
        json={
            "date": day,
            "description": text,
            "lines": [
                {"account_id": debit.id, "debit": amount, "credit": "0"},
                {"account_id": credit.id, "debit": "0", "credit": amount},
            ],
        },
    )
    assert r.status_code == 201, r.text


@pytest.fixture
def books(client, seed_accounts):
    """Two years of a sole proprietor's books: the owner's money in, income
    and expenses in both years, draws in both, a closing of 2025's income
    into retained earnings in 2026, and a reclass of a draw into capital
    (an entry that moves nothing in or out of equity)."""
    a = seed_accounts
    for day, debit, credit, amount, text in (
        # 2025
        ("2025-01-05", "1000", "3000", "10000.00", "Owner puts money in"),
        ("2025-03-10", "1000", "4000", "4000.00", "Consulting income"),
        ("2025-04-15", "6300", "1000", "500.00", "Insurance"),
        ("2025-06-30", "3100", "1000", "1000.00", "Owner draw"),
        # 2026
        ("2026-02-10", "1000", "4000", "900.00", "Consulting income"),
        ("2026-03-05", "6300", "1000", "120.00", "Insurance"),
        ("2026-04-01", "1000", "3000", "2500.00", "Owner puts more in"),
        ("2026-05-01", "3100", "1000", "700.00", "Owner draw"),
        ("2026-06-01", "4000", "3200", "300.00", "Close part of 2025 income"),
        ("2026-07-01", "3000", "3100", "1000.00", "Close 2025's draw into capital"),
    ):
        _entry(client, day, a[debit], a[credit], amount, text)
    return a


def _get(client, pages, url=PACK):
    pages.clear()
    r = client.get(url)
    assert r.status_code == 200, r.text
    assert len(pages) == 1
    return pages[0]


def _save(client, **values):
    r = client.put("/api/settings", json=values)
    assert r.status_code == 200, r.text
    return r.json()


def _titles(page):
    return [unescape(t) for t in re.findall(r"<h1>(.*?)</h1>", page)]


def _section(page, title):
    """One statement's page, from its title to the next title."""
    at = page.index(f"<h1>{title}</h1>")
    nxt = page.find("<h1>", at + 4)
    return page[at : nxt if nxt != -1 else len(page)]


def _row(section, words):
    """The cells of the row whose first cell is `words`."""
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", section, flags=re.S):
        cells = [
            unescape(re.sub(r"<[^>]+>", "", c)).strip()
            for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, flags=re.S)
        ]
        if cells and cells[0] == words:
            return cells[1:]
    raise AssertionError(f"no row {words!r}")


def _money(text):
    return round(float(text.replace("$", "").replace(",", "")), 2)


# ── the defaults ────────────────────────────────────────────────────────


def test_the_defaults_print_the_pack_as_before(client, books, pages):
    page = _get(client, pages)
    assert _titles(page) == ["Profit & Loss", "Balance Sheet", "Trial Balance"]
    assert "pack-notes" not in page.split("</style>", 1)[1]
    assert "Prior" not in page
    for key in (
        "statements_pack_compare",
        "statements_pack_changes_in_equity",
        "statements_pack_balance_sheet_first",
        "statements_pack_notes",
    ):
        assert key in sp.PACK_SETTINGS


# ── 1. comparative statements ───────────────────────────────────────────


def test_the_prior_period_is_the_same_length_just_before():
    months = fc.from_settings({})
    assert fiscal_ranges.prior_period_range(
        months, date(2026, 1, 1), date(2026, 12, 31)
    ) == (date(2025, 1, 1), date(2025, 12, 31))
    assert fiscal_ranges.prior_period_range(
        months, date(2026, 4, 1), date(2026, 6, 30)
    ) == (date(2026, 1, 1), date(2026, 3, 31))
    assert fiscal_ranges.prior_period_range(
        months, date(2026, 3, 1), date(2026, 3, 31)
    ) == (date(2026, 2, 1), date(2026, 2, 28))
    # any other range: its own count of days
    assert fiscal_ranges.prior_period_range(
        months, date(2026, 3, 5), date(2026, 3, 14)
    ) == (date(2026, 2, 23), date(2026, 3, 4))
    # a period calendar steps back whole fiscal periods
    weeks = fc.from_settings(
        {
            "fiscal_calendar": "periods_13",
            "fiscal_year_end_weekday": "saturday",
            "fiscal_year_end_month": "12",
            "fiscal_year_end_rule": "last",
            "fiscal_extra_week_period": "last",
        }
    )
    assert fiscal_ranges.prior_period_range(
        weeks, date(2025, 12, 28), date(2026, 12, 26)
    ) == (date(2024, 12, 29), date(2025, 12, 27))
    p = fc.period_of(weeks, date(2026, 3, 1))
    assert fiscal_ranges.prior_period_range(weeks, p.start, p.end) == (
        date(2026, 1, 25),
        date(2026, 2, 21),
    )


def test_comparative_prints_both_columns_with_totals(client, books, pages):
    page = _get(client, pages, PACK + "&compare=prior_year")
    pl = _section(page, "Profit &amp; Loss")
    heads = re.findall(r"<th[^>]*>(.*?)</th>", pl)
    assert heads == ["", "Current", "Prior Year"]
    assert "compared with 2025-01-01 — 2025-12-31" in pl
    assert _row(pl, "Net Income") == ["$480.00", "$3,500.00"]
    # no change columns on the pack: two columns of figures, no wider
    assert "$ Change" not in page and "% Change" not in page
    bs = _section(page, "Balance Sheet")
    assert re.findall(r"<th[^>]*>(.*?)</th>", bs) == ["", "Current", "Prior Year"]
    assert "compared with 2025-12-31" in bs
    totals = _row(bs, "Total Equity")
    assert len(totals) == 2 and all(t.startswith("$") for t in totals)


def test_an_account_with_an_amount_in_only_one_period_still_prints(
    client, books, pages
):
    # 6000 has an amount only in the prior period
    _entry(client, "2025-08-01", books["6000"], books["1000"], "250.00", "Once")
    page = _get(client, pages, PACK + "&compare=prior_year")
    pl = _section(page, "Profit &amp; Loss")
    rows = [
        r for r in re.findall(r"<tr[^>]*>(.*?)</tr>", pl, flags=re.S) if "$250.00" in r
    ]
    assert rows and "$0.00" in rows[0]


def test_the_prior_period_is_the_default_comparison_word(client, books, pages):
    _save(client, statements_pack_compare="prior_period")
    page = _get(
        client,
        pages,
        PACK.replace("2026-01-01", "2026-04-01").replace("2026-12-31", "2026-06-30"),
    )
    pl = _section(page, "Profit &amp; Loss")
    assert re.findall(r"<th[^>]*>(.*?)</th>", pl) == ["", "Current", "Prior Period"]
    assert "compared with 2026-01-01 — 2026-03-31" in pl
    bs = _section(page, "Balance Sheet")
    assert "compared with 2026-03-31" in bs
    # one print's own choice over the saved one
    page = _get(client, pages, PACK + "&compare=none")
    assert "Prior" not in page


def test_comparative_cash_flows(client, books, pages):
    page = _get(client, pages, PACK + "&compare=prior_year&cash_flows=true")
    flows = _section(page, "Statement of Cash Flows")
    assert re.findall(r"<th[^>]*>(.*?)</th>", flows) == ["", "Current", "Prior Year"]
    end = _row(flows, "Cash at end of period")
    assert len(end) == 2
    begin = _row(flows, "Cash at beginning of period")
    # the prior year's end is this year's beginning
    assert begin[0] == end[1]


def test_a_bad_comparison_is_refused(client, books):
    assert client.get(PACK + "&compare=prior_decade").status_code == 422
    r = client.put("/api/settings", json={"statements_pack_compare": "decade"})
    assert r.status_code == 422


# ── 2. the statement of changes in equity ───────────────────────────────


def test_changes_in_equity_ties_to_the_balance_sheet_to_the_cent(client, books, pages):
    page = _get(client, pages, PACK + "&changes_in_equity=true")
    assert _titles(page) == [
        "Profit & Loss",
        "Statement of Changes in Equity",
        "Balance Sheet",
        "Trial Balance",
    ]
    ce = _section(page, "Statement of Changes in Equity")
    opening = _money(_row(ce, "Equity, beginning of period")[0])
    income = _money(_row(ce, "Net Income")[0])
    put_in = _money(_row(ce, "Contributions")[0])
    drawn = _money(_row(ce, "Draws and distributions")[0])
    other = _money(_row(ce, "Other changes in retained earnings")[0])
    closing = _money(_row(ce, "Equity, end of period")[0])
    # 2025: 10,000 in, 3,500 income, 1,000 drawn
    assert opening == 12500.00
    # 2026's income is after the 300 closed into retained earnings
    assert income == 480.00
    assert put_in == 2500.00
    # the 1,000 draw closed into capital moved nothing out of equity
    assert drawn == -700.00
    assert other == 300.00
    assert round(opening + income + put_in + drawn + other, 2) == closing
    # the Balance Sheet's total equity, to the cent
    bs = client.get("/api/reports/balance-sheet?as_of_date=2026-12-31").json()
    assert closing == round(bs["total_equity"], 2) == 15080.00
    assert _money(_row(_section(page, "Balance Sheet"), "Total Equity")[0]) == closing


def test_the_owner_lines_follow_the_entity(client, books, pages):
    _save(client, entity_type="sole_proprietor")
    ce = _section(
        _get(client, pages, PACK + "&changes_in_equity=true"),
        "Statement of Changes in Equity",
    )
    assert _row(ce, "Owner contributions") and _row(ce, "Owner draws")
    _save(client, entity_type="s_corp")
    ce = _section(
        _get(client, pages, PACK + "&changes_in_equity=true"),
        "Statement of Changes in Equity",
    )
    assert _row(ce, "Capital contributions") and _row(ce, "Shareholder distributions")


def test_changes_in_equity_compared_shows_both_periods(client, books, pages):
    page = _get(client, pages, PACK + "&changes_in_equity=true&compare=prior_year")
    ce = _section(page, "Statement of Changes in Equity")
    assert re.findall(r"<th[^>]*>(.*?)</th>", ce) == ["", "Current", "Prior Year"]
    opening = _row(ce, "Equity, beginning of period")
    closing = _row(ce, "Equity, end of period")
    # the prior year ends where this one begins
    assert closing[1] == opening[0] == "$12,500.00"
    assert opening[1] == "$0.00"
    assert _row(ce, "Net Income") == ["$480.00", "$3,500.00"]
    assert _row(ce, "Contributions") == ["$2,500.00", "$10,000.00"]
    assert _row(ce, "Draws and distributions") == ["-$700.00", "-$1,000.00"]
    # a line of only one period still prints
    assert _row(ce, "Other changes in retained earnings") == ["$300.00", "$0.00"]


def test_a_nonprofits_changes_in_net_assets(client, books, pages):
    _save(client, company_type="nonprofit")
    page = _get(client, pages, PACK + "&changes_in_equity=true&compare=prior_year")
    titles = _titles(page)
    assert "Statement of Changes in Net Assets" in titles
    ce = _section(page, "Statement of Changes in Net Assets")
    assert "Equity" not in ce
    for words in ("Contributions", "Draws and distributions"):
        with pytest.raises(AssertionError):
            _row(ce, words)
    opening = _money(_row(ce, "Net Assets, beginning of period")[0])
    change = _money(_row(ce, "Change in Net Assets")[0])
    other = _money(_row(ce, "Other changes in net assets")[0])
    closing = _money(_row(ce, "Net Assets, end of period")[0])
    assert round(opening + change + other, 2) == closing
    position = _section(page, "Statement of Financial Position")
    assert _money(_row(position, "Total Net Assets")[0]) == closing
    assert re.findall(r"<th[^>]*>(.*?)</th>", position) == [
        "",
        "Current",
        "Prior Year",
    ]


def test_the_terms_name_the_statement():
    assert Terms("nonprofit")(pack_pages.CHANGES_TITLE) == (
        "Statement of Changes in Net Assets"
    )
    assert Terms()(pack_pages.CHANGES_TITLE) == pack_pages.CHANGES_TITLE


# ── 3. notes to the financial statements ────────────────────────────────


NOTES = (
    "1. Summary of significant accounting policies\n"
    "The company keeps its books on the accrual basis.\n\n"
    "2. Line of credit\n<b>Not bold</b> & {{ 7*7 }}"
)


def test_notes_print_as_the_last_statement_page(client, books, pages):
    _save(client, statements_pack_notes=NOTES)
    page = _get(client, pages, PACK + "&cover=true&cash_flows=true")
    assert _titles(page) == [
        "Profit & Loss",
        "Balance Sheet",
        "Statement of Cash Flows",
        sp.NOTES_TITLE,
        "Trial Balance",
    ]
    notes = _section(page, sp.NOTES_TITLE)
    paragraphs = re.findall(r"<p>(.*?)</p>", notes, flags=re.S)
    assert paragraphs[0].startswith("1. Summary of significant accounting policies\n")
    assert (
        paragraphs[1]
        == "2. Line of credit\n&lt;b&gt;Not bold&lt;/b&gt; &amp; {{ 7*7 }}"
    )
    assert "<b>" not in notes and "49" not in notes
    # named in the cover's contents
    cover = page[page.index('class="pack-front pack-cover"') : page.index("<h1>")]
    assert sp.NOTES_TITLE in re.findall(r"<li>(.*?)</li>", cover)
    # emptied, no page
    _save(client, statements_pack_notes="  \n\n ")
    assert sp.NOTES_TITLE not in _titles(_get(client, pages))


def test_notes_keep_their_lines_and_have_a_cap(client):
    saved = _save(client, statements_pack_notes="One\r\nTwo  \n\nThree")
    assert saved["statements_pack_notes"] == "One\nTwo\n\nThree"
    r = client.put("/api/settings", json={"statements_pack_notes": "x" * 20001})
    assert r.status_code == 422


# ── 4. the page legend ──────────────────────────────────────────────────


def _footer(page):
    style = "".join(re.findall(r"<style>(.*?)</style>", page, flags=re.S))
    return re.search(r"@bottom-center\s*{(.*?)}", style, flags=re.S).group(1)


def _ratio(fg, bg=(255, 255, 255)):
    from tests.test_css_hidden_and_contrast import _ratio as ratio

    return ratio(fg, bg)


def test_the_legend_prints_darker_and_at_the_body_print_size(client, books, pages):
    from tests.test_css_hidden_and_contrast import _hex

    page = _get(client, pages, PACK + "&legend=See+the+report")
    foot = _footer(page)
    size = float(re.search(r"font-size:\s*([\d.]+)px", foot).group(1))
    color = re.search(r"color:\s*#([0-9a-fA-F]{3,6});", foot).group(1)
    if len(color) == 3:
        color = "".join(c * 2 for c in color)
    # the smallest running text the report prints (its heading's meta line)
    theme = (ROOT / "app/templates/_report_theme.html").read_text(encoding="utf-8")
    meta = float(re.search(r"\.report-meta \{ font-size: ([\d.]+)px", theme).group(1))
    assert size >= meta
    assert _ratio(_hex(color)) >= 4.5
    # every other report's footer is as it was
    other = _footer(_get(client, pages, f"/api/reports/profit-loss/pdf?{QS}"))
    assert "8px" in other and "#888" in other


# ── 5. statement order ──────────────────────────────────────────────────


def test_the_balance_sheet_first(client, books, pages):
    page = _get(
        client, pages, PACK + "&balance_sheet_first=true&changes_in_equity=true"
    )
    assert _titles(page) == [
        "Balance Sheet",
        "Profit & Loss",
        "Statement of Changes in Equity",
        "Trial Balance",
    ]
    _save(client, statements_pack_balance_sheet_first="true")
    assert _titles(_get(client, pages))[0] == "Balance Sheet"
    assert _titles(_get(client, pages, PACK + "&balance_sheet_first=false"))[0] == (
        "Profit & Loss"
    )
    # the report's {statements} names the Balance Sheet as of the end date
    # whatever the order
    _save(
        client,
        statements_pack_report="compilation",
        statements_pack_report_text="We compiled {statements}.",
    )
    page = _get(client, pages)
    assert "the Balance Sheet as of December 31, 2026, and the related" in page


def test_a_nonprofit_pack_puts_its_position_first(client, books, pages):
    _save(client, company_type="nonprofit", statements_pack_balance_sheet_first="true")
    assert _titles(_get(client, pages))[:2] == [
        "Statement of Financial Position",
        "Statement of Activities",
    ]


# ── the screen ──────────────────────────────────────────────────────────


def test_the_dialog_offers_the_new_choices_with_names_and_hints():
    js = (ROOT / "app/static/js/reports.js").read_text(encoding="utf-8")
    start = js.index("ReportsPage.financialStatementsPdf = ")
    pack = js[start : js.index("ReportsPage.packSave = ")]
    save = js[js.index("ReportsPage.packSave = ") :][:3000]
    for id_, key in (
        ("pack-compare", "compare"),
        ("pack-changes-in-equity", "changes_in_equity"),
        ("pack-balance-sheet-first", "balance_sheet_first"),
        ("pack-notes", "notes"),
    ):
        assert id_ in pack, id_
        # a hint, tied to the field
        assert f'id="{id_}-hint" class="hint"' in pack, id_
        assert f"'{id_}-hint'" in pack or f'aria-describedby="{id_}-hint"' in pack
        assert f"statements_pack_{key}" in save, key
    for words in ("Prior period", "Prior year", "Notes to the financial statements"):
        assert words in pack
    # the notes are the administrator's, saved like the report's text
    assert re.search(r'<textarea id="pack-notes"[^>]*data-admin', pack)
    # one print's choices go in the address
    query = js[js.index("ReportsPage.packQuery = ") :][:1200]
    for key in ("compare", "changes_in_equity", "balance_sheet_first"):
        assert key in query
