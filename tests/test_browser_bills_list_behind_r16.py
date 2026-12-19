"""The Bills list behind a bill's own dialogs shows what they changed
(2.33.0 round 16, NEW-313), in playwright's Chromium against the real
routes, in construction mode.

View on the Bills list opens the bill at its own address (#/bills/12), over
the list. A waiver deleted or recorded from the bill's Lien waivers dialog
holds or frees the Sub's next bill, and a hold placed or released from the
bill changes its own mark; either way the list behind kept its old ON HOLD
marks until the page was left. Round 15 drew the list again only at the
list's own address, which a bill opened with View never has. The list is
now drawn again in place, under the dialog, with the address and the dialog
as they were.

The Record waiver form reads the vendor's bills after it is shown. Opened
from a bill, it has that bill in its Bill box from the start, so a Save
pressed before the bills come in still records the waiver on the bill
(found by this module's first run on a slower machine: the waiver was
recorded with no bill).

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import time
from urllib.parse import urlsplit

import pytest

sync_api = pytest.importorskip("playwright.sync_api")

from tests.test_incoming_lien_waivers_1569 import (  # noqa: E402
    _holds_on,
    _ok,
    _paid_draw,
    _waiver,
)

# the list's rows as drawn: {bill number: whether it carries ON HOLD}
MARKS = """() => Object.fromEntries([...document.querySelectorAll('#page-content tr.bill-row')]
    .map(r => [r.querySelector('td strong').textContent.trim(), !!r.querySelector('.badge-hold')]))"""


def _in_the_app(client, test, slow=None):
    """`slow`: (path, seconds), a request the server is slow to answer."""
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())

        def serve(route):
            url = urlsplit(route.request.url)
            if url.hostname != "testserver":
                return route.abort()
            if slow and url.path == slow[0]:
                time.sleep(slow[1])
            response = client.request(
                route.request.method,
                url.path + ("?" + url.query if url.query else ""),
                content=route.request.post_data_buffer,
                headers={
                    "Content-Type": route.request.headers.get(
                        "content-type", "application/json"
                    )
                },
            )
            route.fulfill(
                status=response.status_code,
                body=response.content,
                content_type=response.headers.get(
                    "content-type", "application/octet-stream"
                ),
            )

        page.route("**/*", serve)
        try:
            page.goto("http://testserver/#/bills")
            page.locator("#splash-dismiss").click()
            page.locator("tr.bill-row").first.wait_for()
            test(page)
            assert errors == []
        finally:
            browser.close()


def _row(page, number):
    return page.locator("tr.bill-row", has_text=number)


def _marks(page, want):
    """The list's marks, once they read `want`: a redraw asks the server,
    so it is waited for, up to five seconds, and a list that never changes
    comes back as it is and fails the caller's comparison. Polled from
    here: the app's content policy refuses a predicate polled in the page."""
    marks = {}
    for _ in range(50):
        marks = page.evaluate(MARKS)
        if all(marks.get(n) is held for n, held in want.items()):
            break
        page.wait_for_timeout(100)
    return marks


def test_a_waiver_deleted_or_recorded_from_a_bill_shows_in_the_list_behind(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is False

    def test(page):
        assert page.evaluate(MARKS) == {"D-1": False, "D-2": False}
        _row(page, "D-1").get_by_role("button", name="View").click()
        page.get_by_role("button", name="Lien waivers").click()
        page.locator("#modal-body", has_text="1 on file").wait_for()
        # the bill's own address is on the bar, as View leaves it
        assert page.evaluate("location.hash") == f"#/bills/{first['id']}"
        page.locator("#modal-body").get_by_role("button", name="Delete").click()
        page.locator("#modal-body", has_text="0 on file").wait_for()
        # behind the dialog, D-2 is on hold now
        assert _marks(page, {"D-2": True}) == {"D-1": False, "D-2": True}
        # the dialog and the address are as they were
        assert page.evaluate("location.hash") == f"#/bills/{first['id']}"
        assert "Lien waivers for bill D-1" in page.locator("#modal-title").inner_text()
        # recorded again from the same dialog, the mark goes
        page.get_by_role("button", name="+ Record waiver").click()
        # the vendor's bills are in the Bill box, this bill chosen
        page.locator("#lw-bill option", has_text="D-1 (").wait_for(state="attached")
        assert page.input_value("#lw-bill") == str(first["id"])
        page.locator("#lw-amount").fill("1000")
        page.get_by_role("button", name="Save Waiver").click()
        page.locator("#modal-body", has_text="1 on file").wait_for()
        assert _marks(page, {"D-2": False}) == {"D-1": False, "D-2": False}
        # Back still returns to the bill, and Close leaves the list right
        page.locator("#modal-body").get_by_role("button", name="Back").click()
        page.locator("#modal-title", has_text="Bill D-1").wait_for()
        page.locator("#modal-body").get_by_role("button", name="Close").click()
        assert page.evaluate("location.hash") == "#/bills"
        assert page.evaluate(MARKS) == {"D-1": False, "D-2": False}

    _in_the_app(client, test)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is False


def test_a_hold_placed_or_released_from_a_bill_shows_in_the_list_behind(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)

    def test(page):
        assert page.evaluate(MARKS) == {"D-1": False, "D-2": False}
        _row(page, "D-2").get_by_role("button", name="View").click()
        page.locator("#modal-body .form-actions").get_by_role(
            "button", name="Put on hold"
        ).click()
        page.locator("#bill-hold-reason").fill("Waiting on the inspection")
        page.locator("#bill-hold-form").get_by_role(
            "button", name="Put on hold"
        ).click()
        assert _marks(page, {"D-2": True}) == {"D-1": False, "D-2": True}
        # the bill came back, at its own address
        page.locator("#modal-body").get_by_role(
            "button", name="Release hold"
        ).wait_for()
        assert page.evaluate("location.hash") == f"#/bills/{second['id']}"
        page.locator("#modal-body").get_by_role("button", name="Release hold").click()
        assert _marks(page, {"D-2": False}) == {"D-1": False, "D-2": False}

    _in_the_app(client, test)


def test_the_list_keeps_its_filter_when_it_is_drawn_again(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)

    def test(page):
        page.select_option("#bill-status-filter", "unpaid")
        shown = "() => [...document.querySelectorAll('tr.bill-row')].filter(r => r.offsetParent).map(r => r.querySelector('td strong').textContent.trim())"
        assert page.evaluate(shown) == ["D-2"]
        _row(page, "D-2").get_by_role("button", name="View").click()
        page.locator("#modal-body .form-actions").get_by_role(
            "button", name="Put on hold"
        ).click()
        page.locator("#bill-hold-form").get_by_role(
            "button", name="Put on hold"
        ).click()
        _marks(page, {"D-2": True})
        assert (
            page.evaluate("document.querySelector('#bill-status-filter').value")
            == "unpaid"
        )
        assert page.evaluate(shown) == ["D-2"]

    _in_the_app(client, test)


def test_a_waiver_saved_before_the_bills_are_read_is_on_its_bill(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is True

    def test(page):
        _row(page, "D-1").get_by_role("button", name="View").click()
        page.get_by_role("button", name="Lien waivers").click()
        page.locator("#modal-body", has_text="0 on file").wait_for()
        page.get_by_role("button", name="+ Record waiver").click()
        page.locator("#lw-amount").fill("1000")
        # the bills are not in yet (the server takes two seconds over
        # them), and the box holds this bill all the same
        assert page.locator("#lw-bill option").count() == 2
        assert page.input_value("#lw-bill") == str(first["id"])
        page.get_by_role("button", name="Save Waiver").click()
        page.locator("#modal-body", has_text="1 on file").wait_for()
        assert _marks(page, {"D-2": False}) == {"D-1": False, "D-2": False}

    _in_the_app(client, test, slow=("/api/bills", 2.0))
    (waiver,) = _ok(client.get(f"/api/incoming-lien-waivers?vendor_id={v['id']}"))
    assert waiver["bill_id"] == first["id"]
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is False
