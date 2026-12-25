"""The weekly grid and manager review in real Chromium (when installed)."""

from urllib.parse import urlsplit

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402
from tests.test_theme_contrast import (
    browser_fixture,  # noqa: F401
    ORIGIN,
    _HOP_BY_HOP,
)  # noqa: E402,F401
from tests.test_browser_report_views import _open_at  # noqa: E402
from tests.test_weekly_timesheets_1805 import dimensions, employee, WEEK  # noqa: E402


def test_employee_enters_a_week_and_manager_approves(browser, client, db_session):
    _, portal = employee(client, "Browser")
    a, _, work, _, _, _ = dimensions(db_session)
    page = browser.new_page(viewport={"width": 1300, "height": 900})

    week_reads = []
    fail_read = False

    def serve(route):
        req = route.request
        url = urlsplit(req.url)
        if f"{url.scheme}://{url.netloc}" != ORIGIN:
            return route.abort()
        if url.path == "/portal/timesheets/data" and req.method == "GET":
            week_reads.append(url.query)
            if fail_read:
                return route.fulfill(status=503, json={"detail": "Try again later"})
        target = url.path + (f"?{url.query}" if url.query else "")
        headers = {
            k: v
            for k, v in req.headers.items()
            if k.lower() in ("content-type", "accept", "x-timesheet-request")
        }
        resp = portal.request(
            req.method, target, headers=headers, content=req.post_data_buffer
        )
        route.fulfill(
            status=resp.status_code,
            headers={
                k: v for k, v in resp.headers.items() if k.lower() not in _HOP_BY_HOP
            },
            body=resp.content,
        )

    page.route("**/*", serve)
    try:
        page.goto(f"{ORIGIN}/portal/timesheets")
        expect(page.locator("#ts-grid tbody tr")).to_have_count(1)
        with page.expect_response(lambda r: f"week={WEEK}" in r.url):
            page.locator("#ts-week").fill(WEEK)
            page.locator("#ts-week").press("Tab")
        expect(page.get_by_label(f"Hours {WEEK}")).to_be_visible()
        fail_read = True
        page.locator("#ts-next").click()
        expect(page.locator("#ts-message")).to_contain_text("Try again later")
        fail_read = False
        expect(page.locator("#ts-week")).to_have_value(WEEK)
        expect(page.locator("#ts-save")).to_be_enabled()
        page.get_by_label("Customer", exact=True).select_option(str(a))
        page.get_by_label("Work type", exact=True).select_option(str(work))
        page.get_by_label(f"Hours {WEEK}").fill("2.50")
        page.get_by_label("Billable", exact=True).check()
        expect(page.locator("#ts-grid tfoot")).to_contain_text("2.50")
        page.set_viewport_size({"width": 390, "height": 844})
        sunday = page.get_by_label("Hours 2026-09-20")
        sunday.scroll_into_view_if_needed()
        expect(sunday).to_be_in_viewport(ratio=0.5)
        assert page.locator("#ts-grid").evaluate(
            "grid => grid.scrollWidth <= grid.parentElement.clientWidth"
        )
        page.set_viewport_size({"width": 1300, "height": 900})
        reads = len(week_reads)
        page.locator("#ts-save").click()
        expect(page.locator("#ts-message")).to_contain_text("Draft saved")
        expect(page.get_by_label(f"Hours {WEEK}")).to_have_value("2.50")
        page.get_by_role("button", name="Submit week").click()
        expect(page.locator("#ts-message")).to_contain_text("Week submitted")
        expect(page.get_by_role("button", name="Save draft")).to_be_disabled()
        assert len(week_reads) == reads
        manager, _ = _open_at(browser, client, "#/hr/time-entries")
        try:
            manager.get_by_role("button", name="Review week", exact=True).click()
            expect(manager.locator("#modal-overlay")).to_contain_text("Farm A")
            expect(manager.locator("#modal-overlay")).to_contain_text("Browser Tester")
            manager.get_by_role("button", name="Approve week", exact=True).click()
            expect(manager.locator("#page-content")).to_contain_text(
                "approved", ignore_case=True
            )
        finally:
            manager.close()
        page.reload()
        expect(page.locator("#ts-grid tbody tr")).to_have_count(1)
        page.locator("#ts-week").fill(WEEK)
        page.locator("#ts-week").press("Tab")
        expect(page.locator("#ts-message")).to_contain_text("approved")
        expect(page.get_by_role("button", name="Save draft")).to_be_disabled()
    finally:
        page.close()
