"""The employee form's Social Security number box in a real browser (#1654):
it opens masked, Show reads the full number from the server (an audit row is
written) and Hide masks it again. Skipped, as one module, where playwright
or its Chromium is not installed (tests/js/employee_full_ssn_1654.test.cjs
covers the logic, tests/test_employee_full_ssn_1654.py the server)."""

import random

import pytest

pytest.importorskip("playwright.sync_api")

from app.models.audit import AuditLog  # noqa: E402
from app.services import employee_ssn  # noqa: E402
from tests.splash import NO_SPLASH  # noqa: E402
from tests.test_payroll import _create_employee  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _open,
    browser_fixture,
    settle,
)

_RNG = random.Random(16541)


def _number():
    area = _RNG.choice([a for a in range(1, 900) if a != 666])
    digits = f"{area:03d}{_RNG.randint(1, 99):02d}{_RNG.randint(1, 9999):04d}"
    return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"


def test_show_and_hide(browser, client, seed_accounts, db_session):
    formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    page, handled = _open(browser, client)
    try:
        page.evaluate(NO_SPLASH)
        page.evaluate("(id) => EmployeesPage.showForm(id)", emp["id"])
        page.wait_for_selector("#emp-ssn")
        settle(page, handled)
        box = page.locator("#emp-ssn")
        # its accessible name is its words: Show, then Hide
        assert (
            page.locator("#modal-body")
            .get_by_role("button", name="Show", exact=True)
            .count()
            == 1
        )
        show = page.locator("#emp-ssn-show")
        assert box.input_value() == "•••-••-" + formatted[-4:]
        assert show.get_attribute("aria-pressed") == "false"
        show.click()
        page.wait_for_function(
            "() => document.getElementById('emp-ssn-show').getAttribute('aria-pressed') === 'true'"
        )
        assert box.input_value() == formatted
        assert show.text_content().strip() == "Hide"
        show.click()
        assert box.input_value() == "•••-••-" + formatted[-4:]
        assert show.text_content().strip() == "Show"
    finally:
        page.close()
    db_session.expire_all()
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == employee_ssn.AUDIT_ACTION)
        .all()
    )
    assert [r.new_values["purpose"] for r in rows] == ["view"]
    assert rows[0].record_id == emp["id"]


def test_a_click_places_the_caret_and_typing_replaces_the_mask(
    browser, client, seed_accounts
):
    """No box selects all its text on a click (test_2240_round4); the mask
    still never becomes part of what is typed."""
    emp = _create_employee(client, ssn=_number())
    page, handled = _open(browser, client)
    try:
        page.evaluate(NO_SPLASH)
        page.evaluate("(id) => EmployeesPage.showForm(id)", emp["id"])
        page.wait_for_selector("#emp-ssn")
        settle(page, handled)
        box = page.locator("#emp-ssn")
        box.click()
        selected = page.evaluate(
            "() => { const b = document.getElementById('emp-ssn');"
            " return b.selectionEnd - b.selectionStart; }"
        )
        assert selected == 0
        page.keyboard.type("0042")
        assert box.input_value() == "0042"
        # a delete key on the mask empties the box
        page.evaluate("(id) => EmployeesPage.showForm(id)", emp["id"])
        page.wait_for_function(
            "() => document.getElementById('emp-ssn')"
            " && document.getElementById('emp-ssn').value.startsWith('•')"
        )
        page.locator("#emp-ssn").click()
        page.keyboard.press("Backspace")
        assert page.locator("#emp-ssn").input_value() == ""
    finally:
        page.close()
