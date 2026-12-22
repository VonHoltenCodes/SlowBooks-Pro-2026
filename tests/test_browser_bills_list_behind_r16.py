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

from tests.app_questions import on_question, questions_answered  # noqa: E402
from tests.test_incoming_lien_waivers_1569 import (  # noqa: E402
    _holds_on,
    _ok,
    _paid_draw,
    _waiver,
)

# the list's rows as drawn: {bill number: whether it carries ON HOLD}
MARKS = """() => Object.fromEntries([...document.querySelectorAll('#page-content tr.bill-row')]
    .map(r => [r.querySelector('td strong').textContent.trim(), !!r.querySelector('.badge-hold')]))"""


def _in_the_app(client, test, slow=None, hold=None, answer_yes=True):
    """`slow`: (path, seconds), a request the server is slow to answer.
    `hold`: a Held, whose armed request waits until the test releases it.
    `answer_yes`: the app's questions are answered OK, or Cancel."""
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1400, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        on_question(
            page,
            lambda dialog: dialog.accept() if answer_yes else dialog.dismiss(),
        )

        def serve(route):
            url = urlsplit(route.request.url)
            if url.hostname != "testserver":
                return route.abort()
            if slow and url.path == slow[0]:
                time.sleep(slow[1])
            if hold and hold.takes(route.request.method, url):
                hold.routes.append(route)
                return
            answer(route)

        def answer(route):
            url = urlsplit(route.request.url)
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
        if hold:
            hold.answer = answer
        try:
            page.goto("http://testserver/#/bills")
            page.locator("#splash-dismiss").click()
            page.locator("tr.bill-row").first.wait_for()
            test(page)
            assert errors == []
        finally:
            browser.close()


class Held:
    """The Bills list's own first read (GET /api/bills?limit=200, the
    shared list's first rows since #1647), held once it is armed: the
    server has not answered it until the test says so."""

    def __init__(self):
        self.armed = False
        self.routes = []
        self.answer = None

    def takes(self, method, url):
        if not (self.armed and method == "GET" and url.path == "/api/bills"):
            return False
        if "limit=" not in url.query or "skip=" in url.query:
            return False
        self.armed = False
        return True

    def wait(self, page):
        """Until the held read has been asked for (up to five seconds)."""
        for _ in range(50):
            if self.routes:
                return
            page.wait_for_timeout(100)
        raise AssertionError("the list was never read again")

    def release(self):
        self.answer(self.routes.pop())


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


# 2.33.1: the dialog closed while the list behind it is read (P16-3), and
# focus after Close (P16-4).

# where focus is: the button's words, the bill of its row, and whether it
# is the button drawn now
FOCUS = """() => { const a = document.activeElement;
    const r = a && a.closest('tr.bill-row');
    return [a ? a.textContent.trim() : null,
        r ? r.querySelector('td strong').textContent.trim() : null,
        !!a && a.isConnected]; }"""

OPEN = "() => !document.querySelector('#modal-overlay').classList.contains('hidden')"


def _settled(page):
    """Half a second for anything the app still had queued after the
    list's read (2.33.0 opened the dialog again from there) to show."""
    page.wait_for_timeout(500)


def test_a_dialog_closed_while_the_list_is_read_stays_closed_over_the_new_list(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    held = Held()

    def test(page):
        _row(page, "D-1").get_by_role("button", name="View").click()
        page.get_by_role("button", name="Lien waivers").click()
        page.locator("#modal-body", has_text="1 on file").wait_for()
        held.armed = True
        page.locator("#modal-body").get_by_role("button", name="Delete").click()
        held.wait(page)
        # Close while the server has not answered the list's read
        page.locator("#modal-body").get_by_role("button", name="Close").click()
        assert page.evaluate(OPEN) is False
        assert page.evaluate("location.hash") == "#/bills"
        held.release()
        marks = _marks(page, {"D-2": True})
        _settled(page)
        # the dialog did not open again by itself, and the list is new
        assert page.evaluate(OPEN) is False
        assert marks == {"D-1": False, "D-2": True}
        # focus is on the bill's View in the list drawn again
        assert page.evaluate(FOCUS) == ["View", "D-1", True]

    _in_the_app(client, test, hold=held)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is True


def test_a_move_while_the_list_is_read_draws_no_bills_over_the_page_moved_to(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    held = Held()

    def test(page):
        _row(page, "D-1").get_by_role("button", name="View").click()
        page.get_by_role("button", name="Lien waivers").click()
        page.locator("#modal-body", has_text="1 on file").wait_for()
        held.armed = True
        page.locator("#modal-body").get_by_role("button", name="Delete").click()
        held.wait(page)
        page.evaluate("App.navigate('#/vendors')")
        page.locator("#page-content h2", has_text="Vendors").wait_for()
        held.release()
        _settled(page)
        assert page.evaluate("location.hash") == "#/vendors"
        assert page.locator("#page-content tr.bill-row").count() == 0
        assert page.evaluate(OPEN) is False

    _in_the_app(client, test, hold=held)


def test_close_after_a_waiver_change_returns_to_the_bills_view_button(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)

    def test(page):
        _row(page, "D-1").get_by_role("button", name="View").click()
        page.get_by_role("button", name="Lien waivers").click()
        page.locator("#modal-body", has_text="1 on file").wait_for()
        page.locator("#modal-body").get_by_role("button", name="Delete").click()
        page.locator("#modal-body", has_text="0 on file").wait_for()
        _marks(page, {"D-2": True})
        page.locator("#modal-body").get_by_role("button", name="Close").click()
        assert page.evaluate(FOCUS) == ["View", "D-1", True]

    _in_the_app(client, test)


def test_close_after_a_hold_returns_to_the_bills_view_button(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)

    def test(page):
        _row(page, "D-2").get_by_role("button", name="View").click()
        page.locator("#modal-body .form-actions").get_by_role(
            "button", name="Put on hold"
        ).click()
        page.locator("#bill-hold-form").get_by_role(
            "button", name="Put on hold"
        ).click()
        page.locator("#modal-body").get_by_role(
            "button", name="Release hold"
        ).wait_for()
        assert _marks(page, {"D-2": True}) == {"D-1": False, "D-2": True}
        page.locator("#modal-body").get_by_role("button", name="Close").click()
        assert page.evaluate(FOCUS) == ["View", "D-2", True]

    _in_the_app(client, test)


def test_close_goes_to_the_status_filter_when_the_bills_row_is_not_shown(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)

    def test(page):
        _row(page, "D-2").get_by_role("button", name="View").click()
        page.locator("#modal-body .form-actions").get_by_role(
            "button", name="Put on hold"
        ).click()
        # the list under the dialog now shows paid bills only: D-2, unpaid,
        # is not on it once it is drawn again (the shared list keeps its
        # filter, #1647; set here without drawing the list, so the row
        # goes only when the hold draws it again)
        page.evaluate("_listSortState['bills'].filterValue = 'paid'")
        page.locator("#bill-hold-form").get_by_role(
            "button", name="Put on hold"
        ).click()
        page.locator("#modal-body").get_by_role(
            "button", name="Release hold"
        ).wait_for()
        _row(page, "D-2").wait_for(state="detached")
        assert _marks(page, {"D-1": False}) == {"D-1": False}
        page.locator("#modal-body").get_by_role("button", name="Close").click()
        assert page.evaluate("document.activeElement.id") == "bill-status-filter"

    _in_the_app(client, test)


# WebKit (Safari, the Mac app) does not focus a button that is clicked
# (2.33.1 round 2, NEW-320): a dialog opened with the mouse found the page's
# body focused, and Close or Escape left the keyboard there. Chromium is
# made to do the same: the press's default (which focuses) is refused, and
# anything focused is blurred before the button's own handler runs.
WEBKIT_CLICKS = """() => {
    window.addEventListener('mousedown', e => e.preventDefault(), true);
    window.addEventListener('click', () => {
        if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
    }, true);
}"""


def test_a_bill_opened_with_the_mouse_gives_the_keyboard_back_to_view(
    client, seed_accounts, seed_customer
):
    client.put("/api/settings", json={"company_type": "construction"})
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)

    def test(page):
        page.evaluate(WEBKIT_CLICKS)
        view = _row(page, "D-1").get_by_role("button", name="View")
        view.click()
        page.locator("#modal-title", has_text="Bill D-1").wait_for()
        # the click left nothing focused, as WebKit does
        page.locator("#modal-body").get_by_role("button", name="Close").click()
        assert page.evaluate(FOCUS) == ["View", "D-1", True]
        # Escape too, and with the list drawn again under the dialog (a
        # hold placed and released): the same row's new View button
        _row(page, "D-2").get_by_role("button", name="View").click()
        page.locator("#modal-title", has_text="Bill D-2").wait_for()
        page.keyboard.press("Escape")
        assert page.evaluate(FOCUS) == ["View", "D-2", True]
        _row(page, "D-2").get_by_role("button", name="View").click()
        page.locator("#modal-body .form-actions").get_by_role(
            "button", name="Put on hold"
        ).click()
        page.locator("#bill-hold-form").get_by_role(
            "button", name="Put on hold"
        ).click()
        page.locator("#modal-body").get_by_role(
            "button", name="Release hold"
        ).wait_for()
        assert _marks(page, {"D-2": True}) == {"D-1": False, "D-2": True}
        page.locator("#modal-body").get_by_role("button", name="Close").click()
        assert page.evaluate(FOCUS) == ["View", "D-2", True]
        # the page was not scrolled to it
        assert page.evaluate("document.getElementById('content').scrollTop") == 0

    _in_the_app(client, test)


def test_pay_bills_opened_with_the_mouse_gives_the_keyboard_back(
    client, seed_accounts, seed_customer
):
    """Another dialog, from the page's heading row: Pay Bills."""
    client.put("/api/settings", json={"company_type": "construction"})
    _paid_draw(client, seed_accounts, seed_customer.id)

    def test(page):
        page.evaluate(WEBKIT_CLICKS)
        page.locator(".page-header").get_by_role("button", name="Pay Bills").click()
        page.locator("#modal-overlay:not(.hidden)").wait_for()
        assert page.evaluate(OPEN)
        page.keyboard.press("Escape")
        assert not page.evaluate(OPEN)
        assert page.evaluate("document.activeElement.textContent.trim()") == (
            "Pay Bills"
        )
        # the same from the keyboard is as it was
        page.locator(".page-header").get_by_role("button", name="Pay Bills").focus()
        page.keyboard.press("Enter")
        page.locator("#modal-overlay:not(.hidden)").wait_for()
        page.keyboard.press("Escape")
        assert page.evaluate("document.activeElement.textContent.trim()") == (
            "Pay Bills"
        )

    _in_the_app(client, test)


def test_voids_question_answered_no_gives_the_keyboard_back_to_void(
    client, seed_accounts, seed_customer
):
    """NEW-324 (round 3, the Mac): "Void this bill?" asked with the mouse
    and answered Cancel left the keyboard on the page, since a clicked
    button never had it there. The question gives it to the button that
    asked, by mouse or by keyboard."""
    client.put("/api/settings", json={"company_type": "construction"})
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    asked = []

    def test(page):
        on_question(
            page, lambda dialog: (asked.append(dialog.message), dialog.dismiss())
        )
        page.evaluate(WEBKIT_CLICKS)
        void = _row(page, "D-2").get_by_role("button", name="Void")
        void.click()
        questions_answered(page)
        assert asked == ["Void this bill?"]
        assert page.evaluate(FOCUS) == ["Void", "D-2", True]
        # nothing was voided, and Enter asks again
        page.keyboard.press("Enter")
        questions_answered(page)
        assert asked == ["Void this bill?"] * 2
        assert page.evaluate(FOCUS) == ["Void", "D-2", True]
        void.focus()
        page.keyboard.press("Enter")
        questions_answered(page)
        assert asked == ["Void this bill?"] * 3
        assert page.evaluate(FOCUS) == ["Void", "D-2", True]
        assert client.get(f"/api/bills/{second['id']}").json()["status"] != "void"

    _in_the_app(client, test, answer_yes=False)
