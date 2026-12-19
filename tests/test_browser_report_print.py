"""Reports: Print beside Save PDF, in the page (#683).

A report with a PDF route shows a Print button, named Print, beside Save
PDF. The agings were the reports with only a CSV (#393) and showed none;
since #808 they print and save as PDF too, so every report has the pair.

The printed page carries the footer Save PDF draws (#1483): Chromium, which
prints the Windows window's Print and a browser's, has no string(), and the
footer that named the company with it was dropped whole, the Financial
Statements Pack's legend with it."""

import shutil
import subprocess

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_statements_pack_accountant import (  # noqa: E402
    FOOTER_NAME,
    QS,
    _compilation,
    _save,
    footer_problems,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    company_fixture,
)

PL_URL = "#/reports/profit-loss?start_date=2026-09-01&end_date=2026-09-30"


def _buttons(page):
    return page.eval_on_selector_all(
        "#report-content button",
        "els => els.map(e => e.textContent.trim())",
    )


def test_print_is_beside_save_pdf_on_every_report_with_one(browser, company, books):
    page, handled = _open_at(browser, company, PL_URL)
    try:
        page.wait_for_selector("#report-content table")
        assert page.get_by_role("button", name="Print", exact=True).count() == 1
        assert page.get_by_role("button", name="Save PDF").count() == 1
        labels = _buttons(page)
        assert labels.index("Print") + 1 == labels.index("Save PDF"), labels
        onclick = page.get_attribute(
            "#report-content button:text-is('Print')", "onclick"
        )
        assert "/api/reports/profit-loss/print?start_date=2026-09-01" in onclick

        # The agings were the reports with only a CSV, and so no Print; since
        # #808 they print and save as PDF too, so no report is without one.
        _visit(page, handled, "#/reports/ar-aging?period=this_year_to_date")
        page.wait_for_selector("#report-content table")
        assert page.get_by_role("button", name="Save CSV").count() == 1
        assert page.get_by_role("button", name="Print", exact=True).count() == 1
        assert page.get_by_role("button", name="Save PDF").count() == 1
        labels = _buttons(page)
        assert labels.index("Print") + 1 == labels.index("Save PDF"), labels
    finally:
        page.close()


def _printed_text(browser, client, url, tmp_path):
    """The print page at `url` as Chromium prints it, read back as text
    (pages split at form feeds)."""
    r = client.get(url)
    assert r.status_code == 200, r.text
    page = browser.new_page()
    try:
        # the page's own print-on-load would open no dialog here
        page.set_content(r.text.replace("window.print()", "void 0"))
        pdf = page.pdf(prefer_css_page_size=True)
    finally:
        page.close()
    path = tmp_path / "printed.pdf"
    path.write_bytes(pdf)
    return subprocess.run(
        ["pdftotext", str(path), "-"], capture_output=True, text=True, check=True
    ).stdout


def test_print_draws_the_footer_save_pdf_draws(browser, company, tmp_path):
    if not shutil.which("pdftotext"):
        pytest.skip("pdftotext is not installed")
    _save(company, company_name=FOOTER_NAME)
    _compilation(company, "To Management\n{company}\n\n{statements}.")
    # the pack: no footer on the cover and the accountant's report, the
    # compilation's legend and "<company> — page N of M" on every statement
    text = _printed_text(
        browser,
        company,
        f"/api/reports/financial-statements/print?{QS}&cash_flows=true&cover=true",
        tmp_path,
    )
    assert footer_problems(text) == []
    # every report on the shared theme prints the footer, once a page
    text = _printed_text(
        browser, company, f"/api/reports/profit-loss/print?{QS}", tmp_path
    )
    pages = [p for p in text.split("\f") if p.strip()]
    for n, page in enumerate(pages, 1):
        assert page.count(f"{FOOTER_NAME} — page {n} of {len(pages)}") == 1, page
        assert page.count(" — page ") == 1, page
