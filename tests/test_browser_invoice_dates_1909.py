"""Invoices list: From and To dates, which Print all follows (#1909), in
playwright's Chromium against the real routes.

From and To stand beside the status filter. The list shows the invoices
dated in the range, both ends included, oldest first until a heading is
pressed; Print all prints that list in that order, without its void
invoices unless the status filter asks for them; the dates are kept when
the list is left and come back to; and with both boxes empty the list is as
it was.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_list_pager_1647 import _count, _in_the_app  # noqa: E402

NUMBERS = """() => [...document.querySelectorAll('#inv-list-table tbody tr.inv-row td:first-child')]
    .map(td => td.textContent.trim())"""
SORTED = """() => [...document.querySelectorAll('#inv-list-table thead th[aria-sort]')]
    .filter(th => th.getAttribute('aria-sort') !== 'none')
    .map(th => [th.textContent.trim().replace(/\\s*[▲▼]$/, ''), th.getAttribute('aria-sort')])"""
CATCH_PRINTS = (
    "() => { window._opened = [];"
    " window.open = (u) => { window._opened.push(u); return null; }; }"
)


def _invoice(client, cid, on, rate):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cid,
            "date": on,
            "tax_rate": 0,
            "lines": [{"description": "Service call", "quantity": 1, "rate": rate}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _books(client, seed_customer):
    """Six invoices, in the order entered: one before November, four in it
    (two on one day, and one of the four void), one after."""
    days = (
        "2026-10-31",
        "2026-11-03",
        "2026-11-03",
        "2026-11-05",
        "2026-11-07",
        "2026-12-01",
    )
    made = [
        _invoice(client, seed_customer.id, day, 100 + i) for i, day in enumerate(days)
    ]
    assert client.post(f"/api/invoices/{made[3]['id']}/void").status_code == 200
    return made


def _printed(page, made):
    """The invoice numbers the last print preview was opened with, in its
    order."""
    url = page.evaluate("() => window._opened[window._opened.length - 1]")
    assert url.startswith("/api/invoices/print-preview?ids=")
    number = {str(inv["id"]): inv["invoice_number"] for inv in made}
    return [number[i] for i in url.split("ids=")[1].split(",")]


def test_the_dates_filter_the_list_and_print_all_follows(
    client, seed_accounts, seed_customer
):
    made = _books(client, seed_customer)
    n = [inv["invoice_number"] for inv in made]

    def test(page):
        page.locator("tr.inv-row").first.wait_for()
        page.evaluate(CATCH_PRINTS)
        # beside the status filter, in the heading row, each with its label
        heading = page.locator(".page-header .page-header__filters")
        assert heading.locator("#inv-status-filter").count() == 1
        assert page.get_by_label("From", exact=True).get_attribute("id") == (
            "inv-list-from"
        )
        assert page.get_by_label("To", exact=True).get_attribute("id") == "inv-list-to"
        assert heading.locator("#inv-list-from, #inv-list-to").count() == 2
        # every invoice, newest first, as before
        assert page.evaluate(NUMBERS) == list(reversed(n))
        assert page.evaluate(SORTED) == []
        # November: both ends included, oldest first, the two of the 3rd in
        # the order entered
        page.fill("#inv-list-from", "2026-11-03")
        page.fill("#inv-list-to", "2026-11-07")
        assert page.evaluate(NUMBERS) == [n[1], n[2], n[3], n[4]]
        assert page.evaluate(SORTED) == [["Date", "ascending"]]
        assert _count(page, "inv-list") == "Records 1–4 of 4"
        # Print all prints them in that order, the void one left out and
        # said to be
        page.locator("[data-invoice-print-all]").click()
        page.locator("#toast-container .toast", has_text="left out").wait_for()
        assert _printed(page, made) == [n[1], n[2], n[4]]
        assert "1 void invoice in the range was left out" in page.inner_text(
            "#toast-container"
        )
        # the status filter asks for the void ones: they print
        page.select_option("#inv-status-filter", "void")
        assert page.evaluate(NUMBERS) == [n[3]]
        page.locator("[data-invoice-print-all]").click()
        page.wait_for_function("() => window._opened.length === 2")
        assert _printed(page, made) == [n[3]]
        page.select_option("#inv-status-filter", "")
        # a heading pressed is the order printed: by number, largest first
        page.locator("#inv-list-table th button.th-sort", has_text="#").click()
        page.locator("#inv-list-table th button.th-sort", has_text="#").click()
        assert page.evaluate(NUMBERS) == [n[4], n[3], n[2], n[1]]
        page.locator("[data-invoice-print-all]").click()
        page.wait_for_function("() => window._opened.length === 3")
        assert _printed(page, made) == [n[4], n[2], n[1]]
        # away and back: the dates are kept with the sort
        page.evaluate("location.hash = '#/customers'")
        page.locator("#page-content h2", has_text="Customers").wait_for()
        page.evaluate("location.hash = '#/invoices'")
        page.locator("tr.inv-row").first.wait_for()
        assert page.input_value("#inv-list-from") == "2026-11-03"
        assert page.input_value("#inv-list-to") == "2026-11-07"
        assert page.evaluate(NUMBERS) == [n[4], n[3], n[2], n[1]]
        # one end alone is open on the other side
        page.fill("#inv-list-from", "")
        assert page.evaluate(NUMBERS) == [n[4], n[3], n[2], n[1], n[0]]
        # From after To: the list says why it is empty
        page.fill("#inv-list-from", "2026-12-15")
        assert page.locator("#inv-list-table tr.list-none").inner_text().strip() == (
            "The From date is after the To date."
        )
        assert _count(page, "inv-list") == "No records match"

    _in_the_app(client, "#/invoices", test)


def test_with_no_dates_the_list_and_print_all_are_as_they_were(
    client, seed_accounts, seed_customer
):
    made = _books(client, seed_customer)
    n = [inv["invoice_number"] for inv in made]

    def test(page):
        page.locator("tr.inv-row").first.wait_for()
        page.evaluate(CATCH_PRINTS)
        # a range set and taken off again leaves the server's order
        page.fill("#inv-list-from", "2026-11-01")
        assert page.evaluate(SORTED) == [["Date", "ascending"]]
        page.fill("#inv-list-from", "")
        assert page.evaluate(NUMBERS) == list(reversed(n))
        assert page.evaluate(SORTED) == []
        # Print all: everything the list holds, the void invoice too
        page.locator("[data-invoice-print-all]").click()
        page.wait_for_function("() => window._opened.length === 1")
        assert _printed(page, made) == list(reversed(n))
        assert page.locator("#toast-container .toast").count() == 0

    _in_the_app(client, "#/invoices", test)
