"""The pending change order log on screen (#1570): the job's Overview and
Change orders tab show the pending count, price and contract if all
approved; the Pending Change Order Log opens from the Report Center with
its job and status pickers; Withdraw takes a change order back.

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


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


LABOR = {"description": "Weekend crew", "cost_type": "labor", "quantity": 16}
LABOR.update({"unit_cost": 50, "markup_pct": 15})
STEEL = {"description": "Added lintels", "cost_type": "material", "quantity": 4}
STEEL.update({"unit_cost": 250, "markup_pct": 10})


def make_pending(company):
    """A construction company with one job on a 100,000.00 contract and three
    priced changes: one sent and pending (920.00 + 1,100.00), one withdrawn
    (1,100.00) and one draft owner change order (1,100.00)."""
    _ok(company.put("/api/settings", json={"company_type": "construction"}))
    owner = _ok(company.post("/api/customers", json={"name": "Riverside Clinic"}))
    job = _ok(
        company.post(
            "/api/jobs",
            json={"customer_id": owner["id"], "name": "Clinic addition"},
        )
    )
    _ok(
        company.put(
            f"/api/jobs/{job['id']}/contract",
            json={"contract_type": "lump_sum", "contract_amount": 100000},
        )
    )

    def co(kind, lines, **extra):
        body = {"job_id": job["id"], "kind": kind, "lines": lines, **extra}
        return _ok(company.post("/api/change-orders", json=body))

    sent = co(
        "pco",
        [LABOR, STEEL],
        title="Lintels at the new openings",
        date="2026-11-02",
        notes="Owner asked for a price after the site walk",
    )
    _ok(
        company.post(
            f"/api/change-orders/{sent['id']}/submit",
            json={"sent_to": "Owner's project manager", "sent_on": "2026-11-03"},
        )
    )
    taken_back = co("pco", [STEEL], title="Second-floor lintels", date="2026-11-05")
    _ok(company.post(f"/api/change-orders/{taken_back['id']}/withdraw"))
    draft = co("owner", [STEEL], title="Door hardware", date="2026-11-09")
    return job, sent, taken_back, draft


def test_the_job_shows_its_pending_change_orders(browser, company):
    job, sent, taken_back, draft = make_pending(company)
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, f"#/jobs/{job['id']}")
        # the tiles' labels are drawn in capitals
        text = page.inner_text("#page-content").lower()
        assert "pending change orders\n2 · $3,120.00" in text  # 920 + 1,100 + 1,100
        assert "contract if all approved\n$103,120.00" in text

        page.evaluate("async () => { await JobsPage.setTab('changeorders'); }")
        settle(page, handled)
        line = page.inner_text("[data-pending-co]")
        assert "Pending change orders: 2, $3,120.00" in line
        assert "Contract if all approved $103,120.00" in line
        log = page.inner_text("#co-log")
        assert "Owner's project manager\n2026-11-03" in log
        assert "WITHDRAWN" in log  # the status badge is drawn in capitals
        withdraw = page.locator(f"button[onclick='JobsPage.coWithdraw({draft['id']})']")
        assert withdraw.count() == 1
    finally:
        page.close()


def test_the_log_opens_with_its_pickers(browser, company):
    job, sent, taken_back, draft = make_pending(company)
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/reports/pending-change-order-log")
        page.wait_for_selector("#pco-log-status")
        settle(page, handled)
        body = page.inner_text("#modal-body")
        assert sent["number"] in body and draft["number"] in body
        assert taken_back["number"] not in body  # open items only
        assert "Owner's project manager" in body
        assert "if all approved $103,120.00" in body
        # each picker has its name (the job picker is a type-ahead box)
        assert page.get_by_label("Job", exact=True).count() == 1
        assert page.get_by_label("Status", exact=True).count() == 1
        page.select_option("#pco-log-status", "withdrawn")
        settle(page, handled)
        body = page.inner_text("#modal-body")
        assert taken_back["number"] in body and sent["number"] not in body
        assert "log_status=withdrawn" in page.evaluate("location.hash")
    finally:
        page.close()
