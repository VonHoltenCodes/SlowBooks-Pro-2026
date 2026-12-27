"""Leases (#1631) in playwright's Chromium: a lease is entered with its first
and last bill shown before it is saved, its billing is set up from the page,
and a tenant holding over is marked. The rules are
tests/test_lease_billing_1631.py. Every name and figure is made up. Skipped
where playwright or its Chromium is not installed."""

# ruff: noqa: F811 (the fixtures, imported)

from datetime import date, timedelta

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_leases_rent_roll import building  # noqa: E402,F401
from tests.test_theme_contrast import (  # noqa: E402,F401
    browser_fixture,
)


def test_a_lease_is_entered_billed_and_marked_when_it_holds_over(
    browser, client, building
):
    page, _handled = _open_at(browser, client, "#/leases")
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    try:
        page.get_by_role("button", name="+ New Lease").click()
        form = page.locator("#lease-form")
        tenant = str(building["tenants"]["Acme Fence"]["id"])
        form.locator("[name=customer_id]").select_option(tenant)
        form.locator("[name=unit]").fill("Bay 1")
        form.locator("[name=start_date]").fill("2027-01-10")
        form.locator("[name=end_date]").fill("2028-02-15")
        form.locator("[name=monthly_rent]").fill("1000")
        form.locator("[name=rent_item_id]").select_option(str(building["rent"]["id"]))
        # both part-months, before anything is saved
        page.wait_for_function(
            "document.querySelector('#lease-preview').textContent"
            ".includes('15 of 29 days')"
        )
        said = page.locator("#lease-preview").inner_text()
        assert "First bill: $709.68" in said and "22 of 31 days" in said
        assert "Last bill: $517.24" in said
        form.locator("[name=prorate]").uncheck()
        page.wait_for_function(
            "document.querySelector('#lease-preview').textContent"
            ".includes('Last bill: $1,000.00')"
        )
        form.locator("[name=prorate]").check()
        form.locator("[type=submit]").click()

        page.get_by_role("button", name="Set up billing").click()
        due = page.locator("[name=first_due]")
        # the start when it is ahead, else the coming first of the month
        assert due.input_value() >= date.today().replace(day=1).isoformat()
        due.fill("2027-01-10")
        page.locator("#modal-body [type=submit]").click()
        page.wait_for_selector("#leases-table >> text=Monthly · next")
        lease = client.get("/api/leases").json()[0]
        assert lease["billing_next_due"] == "2027-01-10" and lease["prorate"]

        # its recurring invoice says whose it is, and saves as it stands
        page.evaluate("location.hash = '#/recurring'")
        page.wait_for_selector("text=Acme Fence")
        page.evaluate(f"RecurringPage.showForm({lease['recurring_invoice_id']})")
        page.wait_for_selector("#rec-lease-note")
        assert page.locator("#rec-form [name=frequency]").is_disabled()
        assert page.locator("#rec-form .line-rate").is_disabled()
        page.locator("#rec-form [type=submit]").click()
        page.wait_for_selector("#rec-form", state="hidden")

        # past its term with nobody moved out; the first bill is the next one,
        # not every month since the start
        ended = (date.today() - timedelta(days=40)).isoformat()
        r = client.put(
            f"/api/leases/{lease['id']}",
            json={"start_date": "2025-01-01", "end_date": ended},
        )
        assert r.status_code == 200, r.text
        assert r.json()["billing_next_due"] >= date.today().replace(day=1).isoformat()
        for where, table in (("leases", "#leases-table"), ("rent-roll", ".rent-roll")):
            page.evaluate(f"location.hash = '#/{where}'")
            page.wait_for_selector(f"{table} .badge:has-text('Holding over')")
            assert "billed month to month" in page.locator(table).inner_text()
        assert not errors, errors
    finally:
        page.close()
