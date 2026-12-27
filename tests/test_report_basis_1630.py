"""Report basis tweaks (#1630).

- Settings has a Reports section of its own (in the Company group, after
  Closing Date) holding Report Basis and PDF Paper Size, moved out of
  Invoice Defaults with the same setting keys and choices.
- A report names the basis it ran on, the accrual one as the cash one:
  " (accrual basis)" wherever " (cash basis)" is, in the PDF's period line
  and the CSV's preamble. A report that has no basis (an aging) says
  neither.

The Basis box on the reports is tests/js/report_basis_1630.test.cjs, and
the page itself tests/test_browser_report_basis_1630.py.
"""

import re
from pathlib import Path

import pytest

from app.services.cash_basis import basis_words
from tests.test_cash_basis_reports import (  # noqa: F401  (fixtures)
    _get,
    pdf_sections_fixture,
    scene_fixture,
)

ROOT = Path(__file__).resolve().parents[1]
SETTINGS_JS = (ROOT / "app" / "static" / "js" / "settings.js").read_text(
    encoding="utf-8"
)

YEAR = dict(start_date="2026-01-01", end_date="2026-12-31")
AS_OF = dict(as_of_date="2026-12-31")

# Every report that named the cash basis before #1630, with its dates.
REPORTS = [
    ("profit-loss", YEAR),
    ("balance-sheet", AS_OF),
    ("trial-balance", YEAR),
    ("general-ledger", YEAR),
    ("profit-loss-detail", YEAR),
    ("profit-loss-by-class", YEAR),
    ("profit-loss-by-job", YEAR),
    ("job-profitability", YEAR),
    ("sales-tax", YEAR),
    ("income-by-customer", YEAR),
    ("sales-by-item", YEAR),
    ("statement-of-activities", YEAR),
    ("statement-of-financial-position", AS_OF),
    ("functional-expenses", YEAR),
]


def test_basis_words():
    assert basis_words("cash") == " (cash basis)"
    assert basis_words("accrual") == " (accrual basis)"
    for none in (None, "", "ledger", "Modified Cash Basis"):
        assert basis_words(none) == ""


def test_settings_has_a_reports_section_with_both_controls():
    start = SETTINGS_JS.index('id="settings-reports"')
    tag = SETTINGS_JS[SETTINGS_JS.rindex("<div", 0, start) : start + 200]
    assert 'data-group="company"' in tag
    assert 'aria-labelledby="settings-h-reports"' in tag
    reports = SETTINGS_JS[start:]
    reports = reports[: reports.index('class="settings-section"')]
    assert '<h3 id="settings-h-reports">Reports</h3>' in reports
    # the same names and choices as before the move
    assert 'name="report_basis"' in reports
    assert re.search(
        r'<option value="accrual"[^>]*>Accrual \(income when billed\)', reports
    )
    assert re.search(r'<option value="cash"[^>]*>Cash \(income when paid\)', reports)
    assert 'name="pdf_paper_size"' in reports
    assert re.search(r'<option value="letter"[^>]*>US Letter', reports)
    assert re.search(r'<option value="a4"[^>]*>A4', reports)
    # each name is on the page once
    assert SETTINGS_JS.count('name="report_basis"') == 1
    assert SETTINGS_JS.count('name="pdf_paper_size"') == 1
    # it follows Closing Date in the Company group
    assert SETTINGS_JS.index('id="settings-closing-date"') < start


def test_invoice_defaults_no_longer_holds_them():
    start = SETTINGS_JS.index('aria-labelledby="settings-h-invoice-defaults"')
    rest = SETTINGS_JS[start:]
    invoice_defaults = rest[: rest.index('class="settings-section"')]
    assert "report_basis" not in invoice_defaults
    assert "pdf_paper_size" not in invoice_defaults
    assert "PDF Paper Size" not in invoice_defaults


@pytest.mark.parametrize("path,dates", REPORTS, ids=[p for p, _ in REPORTS])
def test_each_report_names_its_basis_in_the_pdf_and_csv(
    client, scene, pdf_sections, path, dates
):
    for asked, said in ((None, "accrual"), ("accrual", "accrual"), ("cash", "cash")):
        other = "cash" if said == "accrual" else "accrual"
        pdf_sections.clear()
        r = _get(client, f"{path}/pdf", basis=asked, **dates)
        assert r.headers["content-type"] == "application/pdf"
        periods = " ".join(str(s.get("period")) for s in pdf_sections)
        assert f"({said} basis)" in periods, (path, asked, periods)
        assert f"({other} basis)" not in periods, (path, asked, periods)
        csv = _get(client, f"{path}/csv", basis=asked, **dates).text
        assert f"({said} basis)" in csv, (path, asked)
        assert f"({other} basis)" not in csv, (path, asked)
    # a company on the cash basis: a report asked for no basis says cash
    assert client.put("/api/settings", json={"report_basis": "cash"}).status_code == 200
    csv = _get(client, f"{path}/csv", **dates).text
    assert "(cash basis)" in csv and "(accrual basis)" not in csv


def test_a_report_with_no_basis_names_none(client, scene, pdf_sections):
    for path in ("ar-aging", "ap-aging"):
        pdf_sections.clear()
        _get(client, f"{path}/pdf", **AS_OF)
        periods = " ".join(str(s.get("period")) for s in pdf_sections)
        csv = _get(client, f"{path}/csv", **AS_OF).text
        for text in (periods, csv):
            assert "accrual basis" not in text and "cash basis" not in text
