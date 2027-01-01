"""Email pay stubs (#1950) in playwright's Chromium: the Email stubs dialog
on a processed pay run says the rule and who is left out, Send now sends
once, a day is scheduled and canceled, and the employee form's pay stub
password box shows only for "A password set here" and never holds what is
on file. No email leaves: smtplib is the recording fake. Every name and
address is made up; the last four and the password are made per run.
Skipped where playwright or its Chromium is not installed."""

import pytest

pytest.importorskip("playwright.sync_api")

from playwright.sync_api import expect  # noqa: E402

from tests import made_up  # noqa: E402
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_email_stubs_1950 import (  # noqa: E402,F401  (the fixtures)
    _employee,
    _last_four,
    _run,
    fake_pdf,
    smtp,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _visit,
    browser_fixture,
    settle,
)


def test_stubs_are_emailed_once_from_the_pay_run(
    browser, client, seed_accounts, smtp, fake_pdf  # noqa: F811
):
    four = _last_four()
    pat = _employee(client, "Pat", "Worker", "pat@example.com", ssn_last_four=four)
    noah = _employee(client, "Noah", "Mail", None, ssn_last_four=four)
    _run(client, [pat["id"], noah["id"]])
    page, handled = _open_at(browser, client, "#/payroll")
    try:
        _visit(page, handled, "#/payroll")
        page.get_by_role("button", name="View", exact=True).click()
        page.get_by_role("button", name="Email stubs").click()
        dialog = page.locator("#modal")
        expect(dialog).to_contain_text("first four letters")
        expect(dialog).to_contain_text("last four digits")
        row = dialog.locator("tr", has_text="Pat Worker")
        expect(row).to_contain_text("pat@example.com")
        expect(row).to_contain_text("Name and last four")
        expect(row).to_contain_text("Will be sent")
        expect(dialog.locator("tr", has_text="Noah Mail")).to_contain_text(
            "Left out: no email address"
        )
        # nothing on the page is the password or the last four
        assert four not in dialog.inner_text()
        send = dialog.get_by_role("button", name="Send now (1)")
        send.click()
        expect(dialog.get_by_role("status")).to_contain_text("1 sent, 1 left out.")
        expect(dialog.locator("tr", has_text="Pat Worker")).to_contain_text("Sent")
        expect(dialog.get_by_role("button", name="Send now")).to_be_disabled()
        expect(
            dialog.get_by_role("button", name="Send again — Pat Worker")
        ).to_be_visible()
        settle(page, handled)
        assert [to for to, _ in smtp] == [["pat@example.com"]]
        assert fake_pdf == ["work" + four]
        assert four not in dialog.inner_text()
        dialog.get_by_role("button", name="Back to the pay run").click()
        expect(page.get_by_role("button", name="Email stubs")).to_be_visible()
    finally:
        page.close()


def test_a_day_is_scheduled_and_canceled(
    browser, client, seed_accounts, smtp, fake_pdf  # noqa: F811
):
    from datetime import date, timedelta

    pay_date = date.today() + timedelta(days=10)
    pat = _employee(client, ssn_last_four=_last_four())
    run = _run(client, [pat["id"]], pay_date=pay_date.isoformat())
    page, handled = _open_at(browser, client, "#/payroll")
    try:
        _visit(page, handled, "#/payroll")
        page.get_by_role("button", name="View", exact=True).click()
        page.get_by_role("button", name="Email stubs").click()
        dialog = page.locator("#modal")
        day = dialog.get_by_label("Send on a day instead")
        expect(day).to_have_value((pay_date - timedelta(days=1)).isoformat())
        dialog.get_by_role("button", name="Schedule", exact=True).click()
        expect(dialog).to_contain_text("Scheduled for")
        settle(page, handled)
        seen = client.get(f"/api/payroll/{run['id']}/stub-emails").json()
        assert seen["schedule"]["status"] == "scheduled"
        assert smtp == []
        dialog.get_by_role("button", name="Cancel the scheduled send").click()
        expect(
            dialog.get_by_role("button", name="Schedule", exact=True)
        ).to_be_visible()
        settle(page, handled)
        assert (
            client.get(f"/api/payroll/{run['id']}/stub-emails").json()["schedule"]
            is None
        )
    finally:
        page.close()


def test_the_employee_form_takes_a_password_and_never_shows_it(
    browser, client, seed_accounts
):
    word = made_up.password()
    pat = _employee(client)
    page, handled = _open_at(browser, client, "#/employees")
    try:
        _visit(page, handled, "#/employees")
        page.get_by_role("button", name="Edit", exact=True).click()
        rule = page.get_by_label("Emailed pay stub password")
        box = page.get_by_label("Pay stub password", exact=True)
        expect(rule).to_have_value("default")
        expect(box).to_be_hidden()
        rule.select_option("own")
        expect(box).to_be_visible()
        expect(box).to_have_attribute("type", "password")
        box.fill(word)
        page.get_by_role("button", name="Save Employee").click()
        settle(page, handled)
        saved = client.get(f"/api/employees/{pat['id']}").json()
        assert saved["stub_password_mode"] == "own" and saved["has_stub_password"]
        page.get_by_role("button", name="Edit", exact=True).click()
        box = page.get_by_label("Pay stub password", exact=True)
        expect(box).to_be_visible()
        expect(box).to_have_value("")
        expect(box).to_have_attribute(
            "placeholder", "On file. Type a new one to replace it"
        )
        assert word not in page.content()
    finally:
        page.close()
