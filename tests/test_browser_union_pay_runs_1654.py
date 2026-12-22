"""Union pay runs (#1654) in playwright's Chromium: with Union Payroll on, a
time entry is logged for a union employee from the Log Time form, which
shows the union fields for that employee, defaults to the employee's own
classification and takes another (the foreman's); the pay run then shows
the union breakdown, the hours by classification with the wage used and
each fund. The form's logic is tests/js/union_pay_runs_1654.test.cjs; the
pay itself is tests/test_union_pay_runs_1654.py. Every name and number is
made up. Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_bill_quick_entry import _pick  # noqa: E402
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)
from tests.test_union_pay_runs_1654 import _ok, _post, book, run, worker  # noqa: E402


def test_a_union_entry_is_logged_and_the_run_shows_the_wage_used(
    browser, client, seed_accounts
):
    b = book(client)
    emp = worker(client, b)
    plain = _ok(
        client.post(
            "/api/employees",
            json={
                "first_name": "Pat",
                "last_name": "Plain",
                "pay_type": "hourly",
                "pay_rate": 20,
            },
        )
    )
    page, handled = _open_at(browser, client, "#/hr/time-entries")
    try:
        _visit(page, handled, "#/hr/time-entries")
        page.get_by_role("button", name="+ Log Time").click()
        page.wait_for_selector("#te-union", state="attached")
        form = page.locator("form:has(#te-union)")
        assert page.locator("#te-union").is_hidden()
        form.locator("select[name=employee_id]").select_option(str(plain["id"]))
        assert page.locator("#te-union").is_hidden()  # no home local
        form.locator("select[name=employee_id]").select_option(str(emp["id"]))
        assert page.locator("#te-union").is_visible()
        # the select is a type-ahead box, named by the label
        box = page.get_by_role("combobox", name="Union classification")
        assert box.get_attribute("placeholder") == "Journeyman (the employee's own)"
        _pick(page, box, "Fore", "Foreman")
        assert page.locator("#te-union-class").input_value() == str(b["fm"])
        form.locator("input[name=date]").fill("2026-07-07")
        form.locator("input[name=regular_hours]").fill("8")
        form.get_by_role("button", name="Save Time Entry").click()
        page.wait_for_selector("th:has-text('Classification')")
        settle(page, handled)
        assert "Foreman (Test Local 10)" in page.locator("#page-content").inner_text()

        [te] = _ok(client.get(f"/api/time-entries?employee_id={emp['id']}"))
        assert te["union_classification_id"] == b["fm"]
        assert te["union_second_wage"] is False
        _post(client, f"/api/time-entries/{te['id']}/submit")
        _post(client, f"/api/time-entries/{te['id']}/approve")
        pay = _ok(run(client, emp["id"]))

        _visit(page, handled, f"#/payroll/{pay['id']}")
        box = page.get_by_role("region", name="Union pay: Uma Example")
        box.wait_for()
        text = box.inner_text()
        assert "the employee's own pay rate is not used" in text
        row = box.locator("tr", has_text="Foreman").first.inner_text()
        assert "Test Local 10, Sheet 1" in row
        assert "$45.00" in row and "$360.00" in row
        assert "Health" in text and "Deducted after tax" in text
    finally:
        page.close()
