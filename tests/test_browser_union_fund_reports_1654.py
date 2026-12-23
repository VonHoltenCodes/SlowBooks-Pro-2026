"""Union fund reports (#1654, piece 3) in playwright's Chromium: on the
Union Payroll page the Fund Reports section picks a local, a fund office
and a month, shows the report as a frozen wide table with the last four of
each Social Security number, and Make Bill bills it once: the report then
says it is billed and links the bill. The page's logic is
tests/js/union_fund_reports_1654.test.cjs; the report itself is
tests/test_union_fund_reports_1654.py. Every name and number is made up.
Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.app_questions import on_question
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)
from tests.test_union_fund_reports_1654 import _processed_week  # noqa: E402
from tests.test_union_pay_runs_1654 import _ok, book  # noqa: E402


def test_the_report_is_shown_and_billed_once(browser, client, seed_accounts):
    b = book(client)
    _processed_week(client, b, ssn_last_four="0042")
    rep = _ok(
        client.get(
            "/api/union/fund-reports",
            params={
                "local_id": b["local"],
                "vendor_id": b["office"],
                "month": "2026-07",
            },
        )
    )
    due = f"${rep['total_due']:,.2f}"
    page, handled = _open_at(browser, client, "#/hr/union")
    on_question(page, lambda d: d.accept())
    try:
        _visit(page, handled, "#/hr/union")
        page.get_by_role("heading", name="Fund Reports").wait_for()
        page.wait_for_selector(
            f"#ufr-office option[value='{b['office']}']", state="attached"
        )
        page.locator("#ufr-office").select_option(str(b["office"]))
        page.locator("#ufr-month").fill("2026-07")
        page.get_by_role("button", name="Show Report").click()
        grid = page.get_by_role(
            "table", name="Fund report: Test Fund Office, July 2026"
        )
        grid.wait_for()
        settle(page, handled)
        assert page.locator("#page-content.page-content--wide").count() == 1
        text = grid.inner_text()
        assert "•••-••-0042" in text
        assert "Journeyman" in text and "Foreman" in text and "Member total" in text
        assert grid.get_by_role("rowheader", name="Totals (1 member)").count() == 1
        out = page.locator("#ufr-out")
        assert f"Total due {due}" in out.inner_text()

        page.get_by_role("button", name=f"Make Bill for {due}").click()
        out.get_by_text("Already billed").wait_for()
        link = out.locator("a[href^='#/bills/']")
        assert link.inner_text().startswith("FUNDS-202607-L")
        assert page.get_by_role("button", name=f"Make Bill for {due}").count() == 0
        bills = _ok(client.get("/api/bills"))
        bills = bills.get("items", bills) if isinstance(bills, dict) else bills
        assert [x["bill_number"] for x in bills] == [link.inner_text()]
    finally:
        page.close()
