"""The Log Time form with union payroll and certified payroll together
(#1654), in playwright's Chromium, for the three kinds of employee:

- a union employee: the home local's classifications (and other union
  locals', never a determination's) and the option fields the home sheet
  turns on (here a daily minimum and a premium);
- an employee with no home local on a job a wage determination governs:
  only that determination's classifications, and no option fields (a
  determination's premiums and allowances are no one's: those belong to an
  agreement's sheet, and the API refuses them for an employee with no home
  local);
- the same employee on an ordinary job: no union fields at all.

Every name and number is made up (tests/test_prevailing_wage_1654.py's
book). Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_prevailing_wage_1654 import _ok, book, person  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)


def _choices(page):
    return page.evaluate(
        "() => [...document.querySelectorAll('#te-union-class option')]"
        ".map(o => o.textContent)"
    )


def _groups(page):
    return page.evaluate(
        "() => [...document.querySelectorAll('#te-union-class optgroup')]"
        ".map(g => g.label)"
    )


def test_the_form_shows_what_each_employee_on_each_job_can_use(
    browser, client, seed_accounts
):
    b = book(client)
    sheet = _ok(client.get(f"/api/union/locals/{b['local']}"))["sheets"][0]["id"]
    _ok(
        client.put(
            f"/api/union/sheets/{sheet}", json={"options": {"daily_minimum_hours": 8}}
        )
    )
    _ok(
        client.put(
            f"/api/union/sheets/{sheet}/extras",
            json=[{"name": "Height", "kind": "premium_per_hour", "amount": "2"}],
        )
    )
    member = person(
        client, "Una", union_local_id=b["local"], union_classification_id=b["ulab"]
    )
    plain = person(client, "Ned")
    page, handled = _open_at(browser, client, "#/hr/time-entries")
    try:
        _visit(page, handled, "#/hr/time-entries")
        page.get_by_role("button", name="+ Log Time").click()
        page.wait_for_selector("#te-union", state="attached")
        form = page.locator("form:has(#te-union)")
        form.locator("input[name=date]").fill("2026-07-07")

        # 1. the union employee: the home local, and its sheet's options
        form.locator("select[name=employee_id]").select_option(str(member["id"]))
        assert page.locator("#te-union").is_visible()
        assert _groups(page) == ["Test Local 30 (home local)"]
        page.wait_for_selector("#te-union-options :text('Premiums and allowances')")
        opts = page.locator("#te-union-options").text_content()
        assert "Height" in opts and "paid 8 hours at straight time" in opts
        settle(page, handled)

        # 2. no home local, on the determination's job: its classifications
        form.locator("select[name=job_id]").select_option(str(b["school"]))
        form.locator("select[name=employee_id]").select_option(str(plain["id"]))
        assert page.locator("#te-union").is_visible()
        assert _groups(page) == [
            "Test Determination 1 (wage determination: for the job it governs)"
        ]
        assert _choices(page)[1:] == ["Laborer", "Operator"]
        # (a locator wait: the page's content policy stops a function wait
        # from polling, so one that is not true at first look times out)
        expect(page.locator("#te-union-options > *")).to_have_count(0)
        expect(page.locator("#te-union-options")).to_be_empty()

        # 3. the same employee on an ordinary job: nothing of the union's
        form.locator("select[name=job_id]").select_option(str(b["shop"]))
        assert page.locator("#te-union").is_hidden()
        assert _groups(page) == []
        # and back on the determination's job, the classification is kept
        form.locator("select[name=job_id]").select_option(str(b["school"]))
        page.locator("#te-union-class").select_option(str(b["lab"]))
        form.locator("select[name=job_id]").select_option(str(b["school"]))
        assert page.locator("#te-union-class").input_value() == str(b["lab"])
        settle(page, handled)
    finally:
        page.close()
