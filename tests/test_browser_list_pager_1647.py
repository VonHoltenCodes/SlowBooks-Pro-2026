"""The record lists' one pager, held headings and Print all (discussion
#1647, Grid UI tweaks, stage 1), in playwright's Chromium against the real
routes.

On Invoices: the list opens on its first page and reads the rest in the
background; the pager counts the whole list ("Records 1–100 of 260");
First / Previous / Next / Last turn pages with the keyboard left on the
button pressed (or the one beside it, when the turn made it unavailable);
only the page in view is in the document; a sort or the status filter
covers every page and goes back to the first; Rows per page is remembered;
leaving and coming back keeps the page, the sort and the filter; the
headings stay put while the box scrolls and the pager stays in view; and
Print all prints the whole filtered, sorted list, in parts of 200 past
that. On Vendors, a hand-built list: the same pager, and its search box
finds a vendor on any page.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import urlsplit

import pytest

from app.models.contacts import Customer, Vendor
from app.models.invoices import Invoice, InvoiceStatus

sync_api = pytest.importorskip("playwright.sync_api")


def _in_the_app(client, start, test, width=1280, height=900):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": width, "height": height})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def serve(route):
            url = urlsplit(route.request.url)
            if url.hostname != "testserver":
                return route.abort()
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
            page.goto(f"http://testserver/{start}")
            page.locator("#splash-dismiss").click()
            test(page)
            assert errors == []
        finally:
            browser.close()


def _invoices(db, n=260):
    c = Customer(name="Harbor Bakery", is_active=True)
    db.add(c)
    db.commit()
    start = date(2026, 1, 1)
    for i in range(n):
        paid = i % 4 == 0
        db.add(
            Invoice(
                invoice_number=f"{1001 + i}",
                customer_id=c.id,
                date=start + timedelta(days=i % 300),
                due_date=start + timedelta(days=i % 300 + 30),
                status=InvoiceStatus.PAID if paid else InvoiceStatus.SENT,
                subtotal=Decimal(10 + i),
                total=Decimal(10 + i),
                amount_paid=Decimal(10 + i) if paid else Decimal(0),
                balance_due=Decimal(0) if paid else Decimal(10 + i),
            )
        )
    db.commit()


def _count(page, list_id):
    return page.locator(f"#{list_id}-count").inner_text().strip()


def _until(page, list_id, text):
    """The count line, once it reads `text` (the background read ends)."""
    seen = ""
    for _ in range(100):
        seen = _count(page, list_id)
        if seen == text:
            return seen
        page.wait_for_timeout(100)
    return seen


def _focused(page):
    return page.evaluate(
        "() => document.activeElement && document.activeElement.getAttribute('data-pager')"
    )


ROWS = "() => document.querySelectorAll('#inv-list-table tbody tr.inv-row').length"
NUMBERS = """() => [...document.querySelectorAll('#inv-list-table tbody tr.inv-row td:first-child')]
    .map(td => td.textContent.trim())"""


def test_invoices_page_sort_filter_and_come_back(client, db_session):
    _invoices(db_session)

    def test(page):
        page.locator("tr.inv-row").first.wait_for()
        assert _until(page, "inv-list", "Records 1–100 of 260") == (
            "Records 1–100 of 260"
        )
        # only the page in view is in the document
        assert page.evaluate(ROWS) == 100
        # Next, by the keyboard: the keyboard stays on Next
        page.locator('#inv-list-pager [data-pager="next"]').focus()
        page.keyboard.press("Enter")
        assert _count(page, "inv-list") == "Records 101–200 of 260"
        assert _focused(page) == "next"
        # the last page: Next is unavailable, the keyboard moves to Previous
        page.keyboard.press("Enter")
        assert _count(page, "inv-list") == "Records 201–260 of 260"
        assert page.evaluate(ROWS) == 60
        assert _focused(page) == "prev"
        assert page.locator('#inv-list-pager [data-pager="next"]').is_disabled()
        # a sort covers the whole list and goes back to the first page
        page.locator("th button.th-sort", has_text="Total").click()
        page.locator("th button.th-sort", has_text="Total").click()
        assert _count(page, "inv-list") == "Records 1–100 of 260"
        assert page.evaluate(NUMBERS)[0] == "1260"
        # the status filter, in the heading row, covers every page too
        assert page.locator(".page-header #inv-status-filter").count() == 1
        page.locator('#inv-list-pager [data-pager="next"]').click()
        page.select_option("#inv-status-filter", "paid")
        assert _count(page, "inv-list") == "Records 1–65 of 65"
        assert page.locator('#inv-list-pager [data-pager="next"]').count() == 0
        # rows per page, remembered on this computer
        page.select_option("#inv-status-filter", "")
        page.select_option("#inv-list-rows", "50")
        assert _count(page, "inv-list") == "Records 1–50 of 260"
        assert page.evaluate("localStorage.getItem('slowbooks.list.rows')") == "50"
        page.locator('#inv-list-pager [data-pager="next"]').click()
        # away and back: the page, the sort and the filter are kept
        page.evaluate("location.hash = '#/customers'")
        page.locator("#page-content h2", has_text="Customers").wait_for()
        page.evaluate("location.hash = '#/invoices'")
        page.locator("tr.inv-row").first.wait_for()
        assert _until(page, "inv-list", "Records 51–100 of 260") == (
            "Records 51–100 of 260"
        )
        assert page.locator("th.sort-active", has_text="Total").count() == 1
        page.evaluate("localStorage.removeItem('slowbooks.list.rows')")

    _in_the_app(client, "#/invoices", test)


def test_invoices_headings_held_pager_in_view_and_print_all(client, db_session):
    _invoices(db_session)

    def test(page):
        page.locator("tr.inv-row").first.wait_for()
        _until(page, "inv-list", "Records 1–100 of 260")
        box = page.locator("#inv-list-table")
        # the box scrolls inside the page, its headings held at its top,
        # and the pager is in view without scrolling the page
        held = page.evaluate("""() => {
                const box = document.querySelector('#inv-list-table');
                const th = box.querySelector('thead th');
                const top = th.getBoundingClientRect().top;
                box.scrollTop = 2000;
                const pager = document.querySelector('#inv-list-pager').getBoundingClientRect();
                return { sticky: getComputedStyle(th).position,
                         moved: Math.abs(th.getBoundingClientRect().top - top),
                         scrolled: box.scrollTop > 0,
                         pagerIn: pager.bottom <= innerHeight + 1 };
            }""")
        assert held == {
            "sticky": "sticky",
            "moved": 0,
            "scrolled": True,
            "pagerIn": True,
        }
        assert box.evaluate("b => b.scrollHeight > b.clientHeight")
        # the amount headings read like the others, right-aligned
        heads = page.evaluate("""() => { const s = el => getComputedStyle(el);
                const name = document.querySelector('#inv-list-table th:not(.amount)');
                const amt = document.querySelector('#inv-list-table th.amount');
                return [s(name).fontFamily === s(amt).fontFamily, s(name).fontSize === s(amt).fontSize,
                        s(amt).textAlign]; }""")
        assert heads == [True, True, "right"]
        # the Actions column is as wide as its buttons, its heading over them
        fit = page.evaluate(
            """() => { const th = document.querySelector('#inv-list-table th.actions');
                const cell = document.querySelector('#inv-list-table td.actions');
                const btns = [...cell.querySelectorAll('button')].map(b => b.getBoundingClientRect());
                const used = Math.max(...btns.map(b => b.right)) - Math.min(...btns.map(b => b.left));
                return [th.getBoundingClientRect().width - used < 40,
                        getComputedStyle(th).textAlign]; }"""
        )
        assert fit == [True, "right"]
        # Print all: the whole list as sorted and filtered; past 200, in parts
        page.evaluate(
            "() => { window._opened = []; window.open = (u) => { window._opened.push(u); return null; }; }"
        )
        page.locator("th button.th-sort", has_text="#").click()
        page.locator("[data-invoice-print-all]").click()
        page.locator("#modal-body [data-print-part]").first.wait_for()
        parts = page.locator("#modal-body [data-print-part]").all_inner_texts()
        assert parts == ["1–200", "201–260"]
        page.locator("#modal-body [data-print-part]").nth(1).click()
        page.locator("#modal-body [data-print-part]").nth(0).click()
        opened = page.evaluate("window._opened")
        ids = [u.split("ids=")[1].split(",") for u in opened]
        assert [len(i) for i in ids] == [60, 200]
        assert (
            "(opened)"
            in page.locator("#modal-body [data-print-part]").nth(1).inner_text()
        )
        page.locator("#modal-body").get_by_role("button", name="Close").click()
        # filtered to 65 paid ones: one print of all of them, not of a page
        page.select_option("#inv-status-filter", "paid")
        page.evaluate("window._opened = []")
        page.locator("[data-invoice-print-all]").click()
        page.wait_for_function("() => window._opened.length === 1")
        assert len(page.evaluate("window._opened")[0].split("ids=")[1].split(",")) == 65

    _in_the_app(client, "#/invoices", test)


def test_invoices_at_900_wide_and_200_percent_text(client, db_session):
    _invoices(db_session, n=150)

    def test(page):
        page.locator("tr.inv-row").first.wait_for()
        page.evaluate("document.documentElement.style.fontSize = '200%'")
        out = page.evaluate(
            """() => { const pager = document.querySelector('#inv-list-pager').getBoundingClientRect();
                const filter = document.querySelector('#inv-status-filter').getBoundingClientRect();
                return { pagerIn: pager.bottom <= innerHeight + 1 && pager.right <= innerWidth + 1,
                         filterIn: filter.right <= innerWidth + 1 }; }"""
        )
        assert out == {"pagerIn": True, "filterIn": True}

    _in_the_app(client, "#/invoices", test, width=900, height=700)


def test_a_hand_built_list_vendors(client, db_session):
    for i in range(120):
        db_session.add(Vendor(name=f"Supply House {i:03d}", is_active=True))
    db_session.commit()

    def test(page):
        page.locator("tr.vendor-row").first.wait_for()
        assert _until(page, "vend-list", "Records 1–100 of 120") == (
            "Records 1–100 of 120"
        )
        assert page.locator("tr.vendor-row").count() == 100
        page.locator('#vend-list-pager [data-pager="last"]').click()
        assert _count(page, "vend-list") == "Records 101–120 of 120"
        assert _focused(page) == "prev"
        # the search box finds a vendor that is on no page in view
        page.locator("#vendors-filter").fill("Supply House 007")
        assert _count(page, "vend-list") == "Records 1–1 of 1"
        assert page.locator("tr.vendor-row").count() == 1

    _in_the_app(client, "#/vendors", test)


def test_printing_the_list_prints_every_row(client, db_session):
    _invoices(db_session, n=180)

    def test(page):
        page.locator("tr.inv-row").first.wait_for()
        _until(page, "inv-list", "Records 1–100 of 180")
        page.emulate_media(media="print")
        page.wait_for_function(
            "() => document.querySelectorAll('#inv-list-table tr.inv-row').length === 180"
        )
        shown = page.evaluate(
            """() => ({ pager: getComputedStyle(document.querySelector('#inv-list-pager')).display,
                        clip: getComputedStyle(document.querySelector('#inv-list-table')).maxHeight })"""
        )
        assert shown == {"pager": "none", "clip": "none"}
        page.emulate_media(media="screen")
        page.wait_for_function(
            "() => document.querySelectorAll('#inv-list-table tr.inv-row').length === 100"
        )

    _in_the_app(client, "#/invoices", test)
