"""Local Taxes (#1691) in playwright's Chromium, as an administrator uses it:
a jurisdiction is added and chosen on an employee, whose form then says the
one rate is not used; the quarter's report is shown and billed. The page's
logic is tests/js/local_tax_1691.test.cjs; the API is
tests/test_local_tax_1691.py. Every name, code and rate is made up. Skipped
where playwright or its Chromium is not installed."""

from datetime import date

import pytest

pytest.importorskip("playwright.sync_api")

from tests.app_questions import on_question
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_local_tax_1691 import (  # noqa: E402
    _employee,
    _ok,
    _place,
    _run,
    _worker,
)
from tests.test_local_tax_1691 import (
    setup as _setup,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
)

setup = _setup  # the fixture


def test_a_jurisdiction_is_added_chosen_reported_and_billed(browser, client, setup):
    worker = _worker(client, setup)
    _run(client, [worker["id"]])
    flat = _employee(client, "Blake")
    page, _handled = _open_at(browser, client, "#/hr/local-taxes")
    try:
        page.wait_for_selector("#local-tax-list-view")
        delete = page.get_by_role("button", name="Delete Work Borough")
        assert delete.get_attribute("aria-disabled") == "true"

        page.get_by_role("button", name="+ Add Jurisdiction").click()
        form = page.locator("#local-tax-form")
        form.locator("[name=name]").fill("New Township")
        form.locator("[name=code]").fill("999970")
        form.locator("[name=resident_rate]").fill("1.25")
        form.locator("[name=lst_annual]").fill("10")
        form.locator("[type=submit]").click()
        page.wait_for_selector("#local-tax-list-view tr:has-text('New Township')")

        page.evaluate(f"EmployeesPage.showForm({flat['id']})")
        page.wait_for_selector("#emp-work-tax")
        note = page.locator("#emp-local-note")
        assert note.inner_text().startswith("Used only while")
        page.select_option("#emp-work-tax", label="New Township, PA, 999970")
        assert note.inner_text().startswith("Not used:")
        assert page.locator("#emp-lst-reason").is_disabled()
        # the checkbox's hint stands beside its label, not on a line under it
        # (2.33.2 round 3)
        beside = page.evaluate("""() => {
            const label = document.querySelector('label[for=emp-lst-exempt]');
            const hint = label.nextElementSibling;
            const a = label.getBoundingClientRect(), b = hint.getBoundingClientRect();
            return [hint.tagName, getComputedStyle(label).display,
                getComputedStyle(label.parentElement).display,
                Math.round(a.top), Math.round(a.bottom), Math.round(b.top), Math.round(b.bottom),
                b.top < a.bottom && b.left >= a.right - 1]; }""")
        assert beside[-1], beside
        page.locator("#emp-lst-exempt").check()
        assert page.locator("#emp-lst-reason").is_enabled()
        page.locator("#modal-overlay form [type=submit]").first.click()
        page.wait_for_function("location.hash === '#/employees'")
        saved = _ok(client.get(f"/api/employees/{flat['id']}"))
        assert saved["work_tax_jurisdiction_id"] is not None
        assert saved["lst_exempt_reason"] == "low_income"

        page.evaluate("location.hash = '#/hr/local-taxes'")
        page.wait_for_selector("#ltr-form")
        page.fill("#ltr-year", "2026")
        page.select_option("#ltr-quarter", "1")
        page.click("#ltr-form [type=submit]")
        page.wait_for_selector(".ltr-report")
        assert "$42.00 withheld" in page.locator(".ltr-report").inner_text()
        on_question(page, lambda d: d.accept())
        page.get_by_role("button", name="Make Bill to Test Tax Bureau").click()
        page.wait_for_selector("text=Already billed")
        again = page.get_by_role("button", name="Make Bill to Test Tax Bureau")
        assert again.get_attribute("aria-disabled") == "true"
    finally:
        page.close()


def test_a_pennsylvania_municipality_is_found_in_the_register(browser, client, setup):
    """Find it in Pennsylvania's register fills the form from the state's own
    figures (these are the published ones), says where they came from, and
    the jurisdiction saves; its Rates can be filled the same way."""
    later = date.today().year + 1
    rate = {
        "effective_date": f"{later}-01-01",
        "resident_rate": 3.4,
        "nonresident_rate": 1,
        "lst_annual": 156,
    }
    _place(client, "Later Township", "999970", 0, 0, rate=rate)
    page, _handled = _open_at(browser, client, "#/hr/local-taxes")
    try:
        page.wait_for_selector("#local-tax-list-view")
        page.get_by_role("button", name="+ Add Jurisdiction").click()
        form = page.locator("#local-tax-form")
        find = page.get_by_label("Find it in Pennsylvania's register")
        find.fill("no such place anywhere")
        find.press("Enter")  # Enter searches; it does not send the form
        page.wait_for_selector("#lt-find-results:has-text('Nothing in the register')")
        assert form.is_visible()

        find.fill("scranton city")
        page.get_by_role("button", name="Find", exact=True).click()
        line = page.get_by_role(
            "button", name="Scranton City · Lackawanna County · Scranton S D · 350901"
        )
        line.click()
        # the keyboard goes on to the form, not to the page (PM3-2)
        assert page.evaluate("document.activeElement.id") == "lt-name"
        value = lambda name: form.locator(f"[name={name}]").input_value()  # noqa: E731
        assert (value("name"), value("state"), value("code")) == (
            "Scranton City",
            "PA",
            "350901",
        )
        assert (value("resident_rate"), value("nonresident_rate")) == ("3.4", "1")
        assert (value("lst_annual"), value("lst_exempt_under")) == ("156", "15600")
        assert value("effective_date") == "2027-01-01"
        note = page.locator("#lt-find-results").inner_text()
        assert "Filled from EIT / PIT / LST Tax Registers (Official) for 2027" in note
        assert "Earned income tax collector in the register:" in note

        form.locator("[type=submit]").click()
        page.wait_for_selector("#local-tax-list-view tr:has-text('Scranton City')")
        made = [
            j
            for j in _ok(client.get("/api/payroll/local-tax/jurisdictions"))
            if j["code"] == "350901"
        ][0]
        assert made["rates"][0]["lst_annual"] == 156
        assert made["rates"][0]["lst_exempt_under"] == 15600

        # not in force yet: the row says what starts, and when (PM3-6)
        row = page.locator("#local-tax-list-view tr:has-text('Later Township')")
        assert f"3.40% from Jan 1, {later}" in row.inner_text()
        assert f"$156.00 from Jan 1, {later}" in row.inner_text()

        page.get_by_role("button", name="Rates of Scranton City").click()
        rates = page.locator("#local-tax-rate-form")
        rates.locator("[name=resident_rate]").fill("9")
        page.get_by_role("button", name="Fill from Pennsylvania's register").click()
        page.wait_for_selector("#lt-find-results:has-text('Filled from')")
        assert rates.locator("[name=resident_rate]").input_value() == "3.4"
        assert rates.locator("[name=effective_date]").input_value() == "2027-01-01"
        # Rates has no collector box to point to (PM3-4)
        note = page.locator("#lt-find-results").inner_text()
        assert "set on its Edit form" in note and "below" not in note
    finally:
        page.close()


# How far a focused control's ring (2px at 2px out) is inside the box that
# scrolls it, on each side.
RING_ROOM = """() => {
    const a = document.activeElement.getBoundingClientRect();
    const box = document.querySelector('#lt-find-results ul');
    const b = box.getBoundingClientRect();
    return [a.left - b.left, b.left + box.clientWidth - a.right,
        a.top - b.top, b.top + box.clientHeight - a.bottom]; }"""


def test_the_register_box_and_its_lines_show_whole(browser, client, setup):
    """2.33.2 gate, PM3-1 and PM3-5, at the 1280 px they were seen at."""
    page, _handled = _open_at(browser, client, "#/hr/local-taxes")
    try:
        page.set_viewport_size({"width": 1280, "height": 860})
        page.wait_for_selector("#local-tax-list-view")
        page.get_by_role("button", name="+ Add Jurisdiction").click()
        find = page.get_by_label("Find it in Pennsylvania's register")
        text, room = find.evaluate(
            """el => {
            const cs = getComputedStyle(el);
            const pen = document.createElement('canvas').getContext('2d');
            pen.font = `${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`;
            return [pen.measureText(el.placeholder).width,
                el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight)]; }"""
        )
        # wide enough for another system's larger letters too
        assert room > text * 1.5, (text, room)

        find.fill("washington")
        find.press("Enter")
        lines = page.locator("#lt-find-results li button")
        lines.first.wait_for()
        assert lines.count() > 8  # enough that the list scrolls
        page.keyboard.press("Tab")  # Find
        for _ in range(lines.count()):
            page.keyboard.press("Tab")
            assert min(page.evaluate(RING_ROOM)) >= 4, page.evaluate(RING_ROOM)
        assert lines.last.evaluate("el => el === document.activeElement")
    finally:
        page.close()


def test_closing_rates_goes_back_to_its_button(browser, client, setup):
    """2.33.2 gate, PM3-3: Close draws the list again, so the button the
    keyboard came from is a new one; Escape leaves the list as it is."""
    page, _handled = _open_at(browser, client, "#/hr/local-taxes")
    on = "document.activeElement.getAttribute('aria-label') === 'Rates of Work Borough'"
    try:
        page.wait_for_selector("#local-tax-list-view")
        rates = page.get_by_role("button", name="Rates of Work Borough")
        for close in ("Escape", "Close"):
            rates.focus()
            page.keyboard.press("Enter")
            form = page.locator("#local-tax-rate-form")
            form.wait_for()
            # the dialog has put the keyboard on its first control
            page.wait_for_function(
                "document.getElementById('modal').contains(document.activeElement)"
            )
            if close == "Escape":
                page.keyboard.press("Escape")
            else:
                rates.evaluate("el => { el.dataset.old = '1'; }")
                form.get_by_role("button", name="Close").focus()
                page.keyboard.press("Enter")
                page.wait_for_selector("[data-old]", state="detached")
            page.wait_for_function(on)
            assert not form.is_visible()
    finally:
        page.close()


def test_a_name_or_code_taken_is_said_on_the_form(browser, client, setup):
    """2.33.2 gate, PM3-8: above the buttons, as the PSD code's refusal is."""
    page, _handled = _open_at(browser, client, "#/hr/local-taxes")
    try:
        page.wait_for_selector("#local-tax-list-view")
        page.get_by_role("button", name="+ Add Jurisdiction").click()
        form = page.locator("#local-tax-form")
        said = form.locator(".amount-problem[role=alert]")
        for name, code, words in (
            ("Work Borough", "999970", "There is already a jurisdiction named"),
            ("New Township", "999902", "PA code 999902 is already on"),
            ("New Township", "12", "PSD code"),
        ):
            form.locator("[name=name]").fill(name)
            form.locator("[name=code]").fill(code)
            assert said.count() == 0  # typing took the last one away
            form.locator("[type=submit]").click()
            said.wait_for()
            assert words in said.inner_text()
            assert said.evaluate(
                "el => el.nextElementSibling.classList.contains('form-actions')"
            )
    finally:
        page.close()
