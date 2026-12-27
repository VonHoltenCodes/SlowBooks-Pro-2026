"""The Financial Statements Pack's accountant's choices (#1446): the
Statement of Cash Flows and the Trial Balance as choices, a cover page, an
accountant's report ahead of the statements, a page legend on every
statement page and basis wording under each title, remembered per company.

The pages are checked as the HTML the PDF is drawn from (pdf_service's
_write_pdf captured), not by reading PDFs."""

import re
import secrets
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote

import pytest

from app.models.settings import DEFAULT_SETTINGS
from app.models.users import User
from app.services import auth as auth_service
from app.services import pdf_service
from app.services import statements_pack as sp

ROOT = Path(__file__).resolve().parents[1]
QS = "start_date=2026-01-01&end_date=2026-12-31"
PACK = f"/api/reports/financial-statements/pdf?{QS}"


@pytest.fixture
def pages(monkeypatch):
    """Every page rendered, as HTML, in place of the PDF."""
    out = []

    def write(html_str):
        out.append(html_str)
        return b"%PDF-1.7 stand-in"

    monkeypatch.setattr(pdf_service, "_write_pdf", write)
    return out


@pytest.fixture
def books(client, seed_accounts):
    """A year with income, an expense and a loan: every section of the
    statements has a figure."""
    for day, debit, credit, amount, text in (
        ("2026-02-10", "1000", "4000", "900.00", "Consulting income"),
        ("2026-03-05", "6300", "1000", "120.00", "Insurance paid"),
    ):
        r = client.post(
            "/api/journal",
            json={
                "date": day,
                "description": text,
                "lines": [
                    {
                        "account_id": seed_accounts[debit].id,
                        "debit": amount,
                        "credit": "0",
                    },
                    {
                        "account_id": seed_accounts[credit].id,
                        "debit": "0",
                        "credit": amount,
                    },
                ],
            },
        )
        assert r.status_code == 201, r.text
    return seed_accounts


def _titles(page: str) -> list[str]:
    return re.findall(r"<h1>(.*?)</h1>", page)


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


# ── the defaults: the pack as it was ────────────────────────────────────


def test_the_defaults_print_the_pack_as_before(client, books, pages):
    page = _get(client, pages)
    assert _titles(page) == ["Profit &amp; Loss", "Balance Sheet", "Trial Balance"]
    assert "pack-front" not in page
    assert "report-basis" not in page
    assert '"\\A"' not in page
    for key, value in sp.PACK_SETTINGS.items():
        assert DEFAULT_SETTINGS[key] == value


def test_the_default_pack_is_the_accountants_package_page(client, books, pages):
    """The Accountant's Package (#343) draws its own pack, with none of
    these choices: with the defaults the two pages are the same page, and
    with every choice saved the package's page does not change."""
    default = _get(client, pages)
    pages.clear()
    r = client.get(f"/api/reports/accountants-package?{QS}")
    assert r.status_code == 200, r.text
    package_page = pages[0]
    assert package_page == default

    _save(
        client,
        statements_pack_cash_flows="true",
        statements_pack_trial_balance="false",
        statements_pack_cover="true",
        statements_pack_report="compilation",
        statements_pack_report_text="To Management\n{company}",
        statements_pack_basis_wording="Income Tax Basis",
    )
    pages.clear()
    client.get(f"/api/reports/accountants-package?{QS}")
    assert pages[0] == package_page
    assert "pack-front" not in pages[0]
    assert "See accountant" not in pages[0]


# ── the statements chosen ───────────────────────────────────────────────


def test_cash_flows_when_chosen(client, books, pages):
    page = _get(client, pages, PACK + "&cash_flows=true")
    assert _titles(page) == [
        "Profit &amp; Loss",
        "Balance Sheet",
        "Statement of Cash Flows",
        "Trial Balance",
    ]
    flows = page[page.index("Statement of Cash Flows</h1>") :]
    for words in (
        "Operating Activities",
        "Net Income",
        "Investing Activities",
        "Financing Activities",
        "Net Change in Cash",
        "Cash at beginning of period",
        "Cash at end of period",
        "$780.00",
    ):
        assert words in flows, words

    # saved, it is the company's choice without the parameter
    _save(client, statements_pack_cash_flows="true")
    assert "Statement of Cash Flows" in _titles(_get(client, pages))
    # and the parameter overrides the saved choice for one print
    assert "Statement of Cash Flows" not in _titles(
        _get(client, pages, PACK + "&cash_flows=false")
    )


def test_cash_flows_are_left_out_of_a_cash_basis_pack(client, books, pages):
    page = _get(client, pages, PACK + "&cash_flows=true&basis=cash")
    assert "Statement of Cash Flows" not in _titles(page)
    _save(client, report_basis="cash", statements_pack_cash_flows="true")
    assert "Statement of Cash Flows" not in _titles(_get(client, pages))


def test_trial_balance_can_be_left_out(client, books, pages):
    page = _get(client, pages, PACK + "&trial_balance=false")
    assert _titles(page) == ["Profit &amp; Loss", "Balance Sheet"]
    _save(client, statements_pack_trial_balance="false")
    assert "Trial Balance" not in _titles(_get(client, pages))


def test_a_nonprofit_pack_uses_its_own_words(client, books, pages):
    _save(client, company_type="nonprofit")
    page = _get(client, pages, PACK + "&cash_flows=true")
    titles = _titles(page)
    assert "Statement of Cash Flows" in titles
    flows = page[page.index("Statement of Cash Flows</h1>") :]
    assert "Change in Net Assets" in flows
    assert "Net Income" not in flows


# ── the accountant's report, the legend, the cover, the basis ───────────


def _compilation(client, text, **more):
    _save(
        client,
        statements_pack_report="compilation",
        statements_pack_report_text=text,
        statements_pack_firm_name="Ledgerline Accounting",
        statements_pack_firm_location="Springfield, IL",
        statements_pack_signature="Pat Example, CPA",
        statements_pack_report_date="2027-02-15",
        **more,
    )


def test_the_report_prints_before_the_statements_with_placeholders(
    client, books, pages
):
    _save(client, company_name="Bluebird Workshop")
    _compilation(
        client,
        "To Management\n{company}\n\nWe compiled {statements}, in accordance "
        "with the {basis}.\n\nAs of {as_of}; period {period}. {unknown} stays.",
        statements_pack_basis_wording="Income Tax Basis",
    )
    page = _get(client, pages, PACK + "&cash_flows=true")
    letter = page.index('class="pack-front pack-letter"')
    assert letter < page.index("<h1>")
    body = page[letter : page.index("<h1>")]
    assert "Ledgerline Accounting" in body and "Springfield, IL" in body
    assert "Pat Example, CPA" in body
    assert "February 15, 2027" in body
    assert "To Management\nBluebird Workshop" in body
    assert (
        "the Balance Sheet as of December 31, 2026, and the related Profit "
        "&amp; Loss and Statement of Cash Flows for the period January 1, 2026 "
        "through December 31, 2026" in body
    )
    assert "Income Tax Basis." in body
    assert "As of December 31, 2026; period January 1, 2026 through" in body
    assert "{unknown} stays." in body
    # the compilation's default legend on the statement pages, and the
    # basis wording under each title
    assert sp.css_string("See accountant's compilation report.") in page
    assert page.count('<p class="report-basis">Income Tax Basis</p>') == 4


def test_the_report_text_is_escaped_and_never_a_template(client, books, pages):
    name = "Fox <b>&</b> {{ 7*7 }} {period} Co"
    _save(client, company_name=name)
    _compilation(client, "{company}\n\n<i>it</i> {% if 1 %}x{% endif %}")
    page = _get(client, pages)
    body = page[page.index('class="pack-front pack-letter"') : page.index("<h1>")]
    assert "Fox &lt;b&gt;&amp;&lt;/b&gt; {{ 7*7 }} {period} Co" in body
    assert "&lt;i&gt;it&lt;/i&gt; {% if 1 %}x{% endif %}" in body
    assert "<i>" not in body and "49" not in body


def test_resolve_is_literal_and_one_pass():
    values = {"company": "{period}", "period": "P", "statements": "S"}
    assert sp.resolve("{company} {period} {Company} {statements", values) == (
        "{period} P {Company} {statements"
    )
    assert sp.resolve("", values) == ""


def test_the_legend_prints_only_on_this_pack_and_only_when_set(client, books, pages):
    legend = 'Unaudited "draft" </style><b>x</b> \\ {}'
    page = _get(client, pages, PACK + "&legend=" + quote(legend))
    css = sp.css_string(legend)
    assert css in page
    style = page[page.index("<style>") : page.index("</style>")]
    assert css in style
    # nothing in the string ends it or the style block
    assert re.fullmatch(r'"[A-Za-z0-9 \\]*"', css)
    # saved, the pack carries it; every other report does not
    _save(client, statements_pack_legend="Prepared without audit")
    assert sp.css_string("Prepared without audit") in _get(client, pages)
    other = _get(client, pages, f"/api/reports/profit-loss/pdf?{QS}") + _get(
        client, pages, "/api/reports/balance-sheet/pdf?as_of_date=2026-12-31"
    )
    assert "Prepared" not in other and '"\\A"' not in other


def test_preparation_prints_the_no_assurance_legend_and_no_letter(client, books, pages):
    page = _get(client, pages, PACK + "&accountant_report=preparation")
    assert sp.css_string(sp.DEFAULT_LEGENDS["preparation"]) in page
    assert 'class="pack-front pack-letter"' not in page
    # a legend of the accountant's own replaces the standard one
    page = _get(
        client, pages, PACK + "&accountant_report=preparation&legend=Our+own+line"
    )
    assert sp.css_string("Our own line") in page
    assert sp.css_string(sp.DEFAULT_LEGENDS["preparation"]) not in page


def test_a_compilation_with_no_text_prints_no_report_page(client, books, pages):
    _compilation(client, "")
    page = _get(client, pages)
    assert 'class="pack-front pack-letter"' not in page
    # the legend is the compilation's all the same
    assert sp.css_string(sp.DEFAULT_LEGENDS["compilation"]) in page
    page = _get(client, pages, PACK + "&cover=true")
    assert "Compilation Report" not in page


def test_the_cover_page(client, books, pages):
    _save(client, company_name="Bluebird Workshop")
    _compilation(client, "Text")
    page = _get(client, pages, PACK + "&cover=true&basis_wording=Cash+Basis")
    cover = page[
        page.index('class="pack-front pack-cover"') : page.index(
            'class="pack-front pack-letter"'
        )
    ]
    assert "Bluebird Workshop" in cover and "Financial Statements" in cover
    assert "January 1, 2026 through December 31, 2026" in cover
    assert "Cash Basis" in cover
    contents = re.findall(r"<li>(.*?)</li>", cover)
    assert contents == [
        "Accountant&#39;s Compilation Report",
        "Profit &amp; Loss",
        "Balance Sheet",
        "Trial Balance",
    ]


def test_a_bad_report_kind_is_refused(client, books):
    assert client.get(PACK + "&accountant_report=audit").status_code == 422


# ── the settings ────────────────────────────────────────────────────────


def test_the_choices_round_trip_through_settings(client):
    values = {
        "statements_pack_cash_flows": "true",
        "statements_pack_trial_balance": "false",
        "statements_pack_cover": "true",
        "statements_pack_report": "compilation",
        "statements_pack_legend": "See accountant's compilation report.",
        "statements_pack_basis_wording": "Income Tax Basis",
        "statements_pack_report_text": "To Management\n{company}\n\nBody.",
        "statements_pack_firm_name": "Ledgerline Accounting",
        "statements_pack_firm_location": "Springfield, IL",
        "statements_pack_signature": "Pat Example, CPA",
        "statements_pack_report_date": "2027-02-15",
        "statements_pack_omit_disclosures": "true",
        "statements_pack_other_basis": "true",
        "statements_pack_not_independent": "true",
        # #1459
        "statements_pack_compare": "prior_period",
        "statements_pack_changes_in_equity": "true",
        "statements_pack_balance_sheet_first": "true",
        "statements_pack_notes": "1. Basis\nThe books are kept on the cash basis.",
    }
    assert set(values) == set(sp.PACK_SETTINGS)
    _save(client, **values)
    saved = client.get("/api/settings").json()
    assert {k: saved[k] for k in values} == values


def test_bad_values_are_refused_and_lines_folded(client):
    for key, value in (
        ("statements_pack_report", "review"),
        ("statements_pack_cover", "yes"),
        ("statements_pack_legend", "x" * 201),
        ("statements_pack_report_date", "15 Feb"),
    ):
        r = client.put("/api/settings", json={key: value})
        assert r.status_code == 422, (key, r.text)
    saved = _save(client, statements_pack_legend="  See the\nreport  ")
    assert saved["statements_pack_legend"] == "See the report"


def test_saving_the_choices_is_the_administrators_printing_is_everyones(
    client, books, pages, db_session
):
    _save(client, statements_pack_cover="true")
    password = secrets.token_urlsafe(16)
    db_session.add(
        User(
            username="keeper",
            display_name="Keeper",
            password_hash=auth_service.hash_password(password),
            role="bookkeeper",
            is_active=True,
        )
    )
    db_session.commit()
    client.post("/api/auth/logout")
    r = client.post(
        "/api/auth/login", json={"username": "keeper", "password": password}
    )
    assert r.status_code == 200, r.text
    r = client.put("/api/settings", json={"statements_pack_cover": "false"})
    assert r.status_code == 403
    page = _get(client, pages)
    assert 'class="pack-front pack-cover"' in page  # the saved choice, printed
    page = _get(client, pages, PACK + "&cover=false")
    assert "pack-cover" not in page  # and one print's own choice


@pytest.mark.skipif(
    not __import__("tests.conftest", fromlist=["x"]).WEASYPRINT_AVAILABLE,
    reason="WeasyPrint is not installed",
)
def test_the_whole_pack_renders_as_a_pdf(client, books, tmp_path):
    _save(client, company_name=FOOTER_NAME)
    _compilation(client, "To Management\n{company}\n\n{statements}.")
    r = client.get(PACK + "&cash_flows=true&cover=true&basis_wording=Income+Tax+Basis")
    assert r.status_code == 200, r.text
    assert r.content[:5] == b"%PDF-"
    # the footer as Save PDF draws it (#1483): none on the cover and the
    # report, the legend and "<company> — page N of M" on every statement
    if not shutil.which("pdftotext"):
        return
    path = tmp_path / "pack.pdf"
    path.write_bytes(r.content)
    text = subprocess.run(
        ["pdftotext", str(path), "-"], capture_output=True, text=True, check=True
    ).stdout
    assert footer_problems(text) == []


# a company name with what could end a CSS string or the style block
FOOTER_NAME = 'Signs & "Co" \\ Works </style> 100%'
LEGEND = "See accountant's compilation report."


def footer_problems(text: str) -> list[str]:
    """What is wrong with a printed pack's page footers (pdftotext's text,
    pages split at form feeds), cover and accountant's report first: the
    PDF here and Chromium's print (tests/test_browser_report_print.py)."""
    pages = [p for p in text.split("\f") if p.strip()]
    total, wrong = len(pages), []
    if total < 3:
        return [f"{total} pages, expected a cover, a report and statements"]
    for n, page in enumerate(pages, 1):
        if n <= 2:
            if " — page " in page or LEGEND in page:
                wrong.append(f"page {n} (cover or report) has a footer")
            continue
        foot = f"{FOOTER_NAME} — page {n} of {total}"
        if page.count(foot) != 1 or page.count(" — page ") != 1:
            wrong.append(f"page {n}: no single {foot!r}")
        if page.count(LEGEND) != 1:
            wrong.append(f"page {n}: no single legend")
    return wrong


# ── the screen ──────────────────────────────────────────────────────────


def test_the_dialog_offers_the_choices_with_labels():
    js = (ROOT / "app/static/js/reports.js").read_text(encoding="utf-8")
    start = js.index("ReportsPage.financialStatementsPdf = ")
    pack = js[start : js.index("ReportsPage.packSave = ")]
    for words in (
        "Statement of Cash Flows",
        "Trial Balance",
        "Cover page",
        "Page legend",
        "Basis wording",
        "Accountant&#39;s report",
        "Firm name",
        "City and state",
        "Signature line",
        "Use standard wording",
        "Save choices",
        "The wording of the report is the accountant&#39;s responsibility; "
        "SlowBooks Pro prints what is entered.",
        "Statements on Standards ",
        "for Accounting and Review Services promulgated by the Accounting and "
        "Review Services Committee of the AICPA",
        "Management has elected to omit substantially all of",
        "which is a basis of accounting other than",
        "We are not independent with respect to {company}.",
        "{company}",
        "{statements}",
        "{as_of}",
        "{period}",
        "{basis}",
    ):
        assert words in pack, words
    # each field drawn by the panel's helpers is labelled by its id
    assert '<label for="${id}"' in pack
    assert 'id="${id}"' in pack
    helped = re.findall(r"(?:box|field)\('(pack-[a-z-]+)'", pack)
    assert len(helped) >= 10
    # and each field written out has its label
    for i in re.findall(r'<(?:input|select|textarea)[^>]*id="(pack-[a-z-]+)"', pack):
        assert f'for="{i}"' in pack, i
    # Print beside Save PDF (#683), with the choices shown
    assert "/api/reports/financial-statements/print?${qs}" in pack


def test_the_cover_names_a_fiscal_year_of_weeks_on_a_period_calendar(
    client, books, pages
):
    """#1504: on a period calendar a pack for exactly the fiscal year says
    so in weeks; any other range keeps the dates."""
    _save(
        client,
        company_name="Bluebird Workshop",
        fiscal_calendar="periods_13",
        fiscal_year_end_weekday="saturday",
        fiscal_year_end_month="12",
        fiscal_year_end_rule="last",
        fiscal_extra_week_period="last",
    )
    url = "/api/reports/financial-statements/pdf?start_date={}&end_date={}&cover=true"
    page = _get(client, pages, url.format("2025-12-28", "2026-12-26"))
    cover = page[page.index('class="pack-front pack-cover"') :]
    assert "For the 52 weeks ended December 26, 2026 (FY2026)" in cover
    page = _get(client, pages, url.format("2026-01-01", "2026-12-31"))
    cover = page[page.index('class="pack-front pack-cover"') :]
    assert "January 1, 2026 through December 31, 2026" in cover
    assert "weeks ended" not in cover
