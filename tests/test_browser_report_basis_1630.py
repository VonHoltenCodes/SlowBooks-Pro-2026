"""Report basis tweaks (#1630), in playwright's Chromium on the bakery's
books of tests/test_theme_contrast.py.

- Settings → Company has a Reports section holding Report Basis and PDF
  Paper Size; Invoice Defaults no longer holds them.
- A report's Basis box has two choices, Accrual and Cash, with the
  company's picked. Untouched, the report asks for no basis and its
  address carries none; picked, the choice is asked for and kept in the
  address; an address that carries a basis shows it picked. The report
  names its basis on screen, the accrual one too.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import (  # noqa: E402
    PL_URL,
    _hash,
    _open_at,
    _query,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)

BOX = """(id) => {
    const s = document.getElementById(id);
    return s && { value: s.value, choices: [...s.options].map(o => [o.value, o.textContent.trim()]) };
}"""


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


def _pl_asks(handled):
    return [h for h in handled if h.startswith("/api/reports/profit-loss?")]


def test_settings_has_a_reports_section_with_both_controls(browser, company, books):
    page, handled = _open_at(browser, company, "#/settings")
    try:
        _visit(page, handled, "#/settings")
        page.evaluate("() => SettingsPage.openGroup('company')")
        got = page.evaluate("""() => {
            const shown = el => !!el && el.getClientRects().length > 0;
            const section = document.getElementById('settings-reports');
            const holder = name => {
                const f = document.querySelector(`#settings-form [name="${name}"]`);
                const s = f && f.closest('.settings-section');
                return s && (s.querySelector('h3') || {}).textContent;
            };
            const invoice = document.getElementById('settings-h-invoice-defaults').closest('.settings-section');
            return {
                shown: shown(section),
                group: section.dataset.group,
                heading: section.querySelector('h3').textContent,
                basis: holder('report_basis'),
                paper: holder('pdf_paper_size'),
                basisShown: shown(section.querySelector('[name="report_basis"]')),
                paperShown: shown(section.querySelector('[name="pdf_paper_size"]')),
                invoiceHas: !!invoice.querySelector('[name="report_basis"], [name="pdf_paper_size"]'),
            };
        }""")
        assert got["shown"] and got["group"] == "company"
        assert got["heading"] == "Reports"
        assert got["basis"] == "Reports" and got["paper"] == "Reports"
        assert got["basisShown"] and got["paperShown"]
        assert got["invoiceHas"] is False
        # Find a setting finds them in their new place
        page.fill("#settings-find", "Report Basis")
        settle(page, handled)
        assert page.evaluate(
            "() => document.querySelector('#settings-form [name=\"report_basis\"]')"
            ".getClientRects().length > 0"
        )
    finally:
        page.close()


def test_the_box_picks_the_company_basis_and_sends_none_until_changed(
    browser, company, books
):
    _ok(company.put("/api/settings", json={"report_basis": "cash"}))
    page, handled = _open_at(browser, company, PL_URL)
    try:
        page.wait_for_selector("#report-content table")
        box = page.evaluate(BOX, "report-basis-select")
        assert box == {
            "value": "cash",
            "choices": [["accrual", "Accrual"], ["cash", "Cash"]],
        }
        asks = _pl_asks(handled)
        assert asks and all("basis=" not in a for a in asks), asks
        assert "basis" not in _query(_hash(page))
        body = page.evaluate(
            "() => document.getElementById('report-content').textContent"
        )
        assert "cash basis" in body

        # picking the other one asks for it and keeps it in the address
        handled.clear()
        page.select_option("#report-basis-select", "accrual")
        settle(page, handled)
        page.wait_for_selector("#report-content table")
        asks = _pl_asks(handled)
        assert asks and all("basis=accrual" in a for a in asks), asks
        assert _query(_hash(page))["basis"] == "accrual"
        assert page.evaluate(BOX, "report-basis-select")["value"] == "accrual"
        body = page.evaluate(
            "() => document.getElementById('report-content').textContent"
        )
        assert "accrual basis" in body and "cash basis" not in body
    finally:
        page.close()


def test_an_address_with_a_basis_shows_it_picked(browser, company, books):
    _ok(company.put("/api/settings", json={"report_basis": "cash"}))
    page, handled = _open_at(browser, company, PL_URL + "&basis=accrual")
    try:
        page.wait_for_selector("#report-content table")
        assert page.evaluate(BOX, "report-basis-select")["value"] == "accrual"
        asks = _pl_asks(handled)
        assert asks and all("basis=accrual" in a for a in asks), asks
    finally:
        page.close()


def test_the_general_ledger_box_picks_the_company_basis(browser, company, books):
    _ok(company.put("/api/settings", json={"report_basis": "cash"}))
    page, handled = _open_at(
        browser,
        company,
        "#/reports/general-ledger?start_date=2026-09-01&end_date=2026-09-30",
    )
    try:
        page.wait_for_selector("#gl-basis")
        box = page.evaluate(BOX, "gl-basis")
        assert box == {
            "value": "cash",
            "choices": [["accrual", "Accrual"], ["cash", "Cash"]],
        }
        asks = [h for h in handled if h.startswith("/api/reports/general-ledger?")]
        assert asks and all("basis=" not in a for a in asks), asks
    finally:
        page.close()
