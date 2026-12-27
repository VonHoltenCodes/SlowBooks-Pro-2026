"""Equipment Earnings and Cost on screen (#1568): the bill form's Equipment
column names its unit and saves it; the report opens from the Report Center,
and a unit's row opens the lines behind it, each linked to its document.

Reuses the contrast sweep's books and harness (tests/test_theme_contrast.py).
Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _open,
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)
from tests.splash import NO_SPLASH  # noqa: E402

RANGE = "start_date=2026-07-01&end_date=2026-07-31"


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def make_fleet(company):
    """A construction company with a skid steer (65.00 an hour) and a
    scissor lift, a 400.00 repair bill coded to the skid steer and 12 hours
    of it charged to a job (780.00 earned)."""
    _ok(company.put("/api/settings", json={"company_type": "construction"}))
    _ok(company.post("/api/cost-types/setup-offsets"))
    steer = _ok(
        company.post(
            "/api/equipment",
            json={"name": "Skid steer", "code": "SS1", "hourly_rate": 65},
        )
    )
    lift = _ok(
        company.post(
            "/api/equipment",
            json={"name": "Scissor lift", "code": "SL2", "hourly_rate": 30},
        )
    )
    owner = _ok(company.post("/api/customers", json={"name": "Northgate Schools"}))
    job = _ok(
        company.post("/api/jobs", json={"customer_id": owner["id"], "name": "Gym roof"})
    )
    vendor = _ok(company.post("/api/vendors", json={"name": "Valley Diesel Repair"}))
    expense = next(
        a["id"]
        for a in _ok(company.get("/api/accounts"))
        if a["account_type"] == "expense"
    )
    bill = _ok(
        company.post(
            "/api/bills",
            json={
                "vendor_id": vendor["id"],
                "date": "2026-07-10",
                "bill_number": "VDR-100",
                "lines": [
                    {
                        "description": "Hydraulic hose",
                        "account_id": expense,
                        "amount": 400,
                        "equipment_id": steer["id"],
                    }
                ],
            },
        )
    )
    _ok(
        company.post(
            "/api/job-costs",
            json={
                "date": "2026-07-12",
                "job_id": job["id"],
                "lines": [{"equipment_id": steer["id"], "quantity": 12}],
            },
        )
    )
    return steer, lift, bill


def test_the_bill_form_names_and_saves_the_unit(browser, company):
    steer, lift, bill = make_fleet(company)
    page, handled = _open(browser, company)
    try:
        page.evaluate(NO_SPLASH)
        _visit(page, handled, f"#/bills/{bill['id']}")
        page.evaluate(f"async () => {{ await BillsPage.showForm({bill['id']}); }}")
        settle(page, handled)
        box = page.get_by_label("Equipment", exact=True)
        assert box.count() == 1
        assert box.input_value() == str(steer["id"])
        box.select_option(str(lift["id"]))
        page.click("#bill-form button[type=submit]")
        settle(page, handled)
        saved = _ok(company.get(f"/api/bills/{bill['id']}"))
        assert [ln["equipment_id"] for ln in saved["lines"]] == [lift["id"]]
    finally:
        page.close()


def test_a_units_row_opens_the_lines_behind_it(browser, company):
    steer, lift, bill = make_fleet(company)
    page, handled = _open(browser, company)
    try:
        page.evaluate(NO_SPLASH)
        _visit(page, handled, f"#/reports/equipment-earnings?{RANGE}&period=custom")
        page.wait_for_selector("#eq-report-inactive")
        settle(page, handled)
        body = page.inner_text("#modal-body")
        assert "Skid steer" in body and "Scissor lift" in body
        assert "$780.00" in body and "$400.00" in body
        assert page.get_by_label("Include inactive equipment").count() == 1
        page.locator("tr.clickable", has_text="Skid steer").click()
        settle(page, handled)
        assert f"equipment_id={steer['id']}" in page.evaluate("location.hash")
        body = page.inner_text("#modal-body")
        assert "the lines behind its row" in body
        assert "Hydraulic hose" in body and "VDR-100" in body
        link = page.get_by_role("link", name="VDR-100")
        assert link.get_attribute("href") == f"#/bills/{bill['id']}"
        page.get_by_role("link", name="All equipment").click()
        settle(page, handled)
        assert "equipment_id" not in page.evaluate("location.hash")
    finally:
        page.close()
