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

Stage 2: on every row of a list the action buttons sit in the same places.
On Invoices and on Items (hand-built), rows of different states have their
buttons at the same x; a button the row's state rules out is drawn
unavailable, says why (tooltip and accessible description) and does nothing
on a click, Enter or Space; a read-only sign-in sees no grayed write button.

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
        # page 5, past the 200 rows read first (NEW-317: it came back on
        # page 2): the list opens on it, with the same rows, no jump
        for _ in range(3):
            page.locator('#inv-list-pager [data-pager="next"]').click()
        assert _until(page, "inv-list", "Records 201–250 of 260") == (
            "Records 201–250 of 260"
        )
        left = page.evaluate(NUMBERS)
        page.evaluate("location.hash = '#/customers'")
        page.locator("#page-content h2", has_text="Customers").wait_for()
        page.evaluate(
            "window.__counts = [];"
            " new MutationObserver(() => { const c = document.getElementById("
            "'inv-list-count'); if (c) window.__counts.push(c.textContent.trim()); })"
            ".observe(document.getElementById('page-content'),"
            " { childList: true, subtree: true, characterData: true })"
        )
        page.evaluate("location.hash = '#/invoices'")
        page.locator("tr.inv-row").first.wait_for()
        assert _count(page, "inv-list") == "Records 201–250 of 260"
        assert page.evaluate(NUMBERS) == left
        # no other page was ever shown on the way
        assert set(page.evaluate("window.__counts")) == {"Records 201–250 of 260"}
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


# ── Stage 2: a row's buttons sit in the same places on every row ─────────
#
# A button the row's own state rules out (a paid invoice's Write Off, a
# service item's Adjust) is drawn in its place, unavailable, saying why; a
# button the sign-in may not use stays out. rowAction() in utils.js.

# Each row's action buttons: label → x of its left edge, and the unavailable
# ones' reasons, by the row's data-id.
_ROW_BUTTONS = """(sel) => Object.fromEntries([...document.querySelectorAll(sel)].map(tr => [
    tr.dataset.id,
    [...tr.querySelectorAll('td.actions button')].filter(b => b.offsetParent).map(b => ({
        label: b.textContent.trim(),
        x: Math.round(b.getBoundingClientRect().left),
        off: b.getAttribute('aria-disabled') === 'true',
        why: b.title,
        said: b.getAttribute('aria-describedby')
            ? document.getElementById(b.getAttribute('aria-describedby')).textContent : '',
    })),
]))"""


# Each row's items under its More (#1647, rowMore in utils.js), drawn or
# not: label, and the unavailable ones' reasons.
_MENU_ITEMS = """(sel) => Object.fromEntries([...document.querySelectorAll(sel)].map(tr => [
    tr.dataset.id,
    [...tr.querySelectorAll('td.actions [role="menuitem"]')].map(i => ({
        label: i.getAttribute('aria-labelledby')
            ? document.getElementById(i.getAttribute('aria-labelledby')).textContent : i.textContent.trim(),
        off: i.getAttribute('aria-disabled') === 'true',
        why: i.title,
        said: i.getAttribute('aria-describedby')
            ? document.getElementById(i.getAttribute('aria-describedby')).textContent : '',
    })),
]))"""


def _mixed_invoices(db):
    c = Customer(name="Harbor Bakery", is_active=True)
    db.add(c)
    db.commit()
    ids = {}
    for n, (status, paid) in enumerate(
        [
            (InvoiceStatus.DRAFT, 0),
            (InvoiceStatus.SENT, 0),
            (InvoiceStatus.PAID, 100),
            (InvoiceStatus.VOID, 0),
        ]
    ):
        inv = Invoice(
            invoice_number=f"{2001 + n}",
            customer_id=c.id,
            date=date(2026, 3, 1 + n),
            due_date=date(2026, 3, 31),
            status=status,
            subtotal=Decimal(100),
            total=Decimal(100),
            amount_paid=Decimal(paid),
            balance_due=Decimal(
                0 if status in (InvoiceStatus.PAID, InvoiceStatus.VOID) else 100
            ),
        )
        db.add(inv)
        db.commit()
        ids[status.value] = str(inv.id)
    return ids


def test_invoices_row_buttons_line_up_and_say_why_one_is_unavailable(
    client, db_session
):
    ids = _mixed_invoices(db_session)

    def test(page):
        page.locator("tr.inv-row").first.wait_for()
        rows = page.evaluate(_ROW_BUTTONS, "#inv-list-table tbody tr.inv-row")
        labels = ["View", "Print", "Edit", "Mark Sent", "Write Off"]
        # every row has every button, each at the same x
        for rid, buttons in rows.items():
            assert [b["label"] for b in buttons] == labels, rid
        xs = {rid: [b["x"] for b in buttons] for rid, buttons in rows.items()}
        assert len(set(map(tuple, xs.values()))) == 1, xs
        off = {
            rid: {b["label"]: b["why"] for b in buttons if b["off"]}
            for rid, buttons in rows.items()
        }
        assert off == {
            ids["draft"]: {},
            ids["sent"]: {"Mark Sent": "This invoice is already sent"},
            ids["paid"]: {
                "Mark Sent": "This invoice is already sent",
                "Write Off": "Nothing is open on this invoice",
            },
            ids["void"]: {
                "Mark Sent": "A void invoice cannot be marked sent",
                "Write Off": "A void invoice has nothing to write off",
            },
        }
        # the reason is the button's accessible description as well
        for buttons in rows.values():
            for b in buttons:
                assert b["said"] == (b["why"] if b["off"] else ""), b

        # an unavailable button does nothing: not on a click, Enter or Space
        page.evaluate(
            """() => { window._calls = [];
                InvoicesPage.showWriteOff = (...a) => window._calls.push(['writeOff', ...a]);
                InvoicesPage.markSent = (...a) => window._calls.push(['markSent', ...a]); }"""
        )
        paid = page.locator(f'tr.inv-row[data-id="{ids["paid"]}"]')
        write_off = paid.get_by_role("button", name="Write Off")
        assert write_off.get_attribute("aria-disabled") == "true"
        # (forced: Playwright waits for an aria-disabled button to be enabled)
        write_off.click(force=True)
        write_off.focus()
        page.keyboard.press("Enter")
        page.keyboard.press("Space")
        paid.get_by_role("button", name="Mark Sent").click(force=True)
        assert page.evaluate("window._calls") == []
        assert page.locator("#modal-overlay:not(.hidden)").count() == 0
        # it stays a Tab stop, as the app's other unavailable controls do,
        # so the keyboard reaches it and hears why: Edit → Mark Sent → Write Off
        paid.get_by_role("button", name="Edit").focus()
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.textContent.trim()") == "Mark Sent"
        page.keyboard.press("Tab")
        assert page.evaluate("document.activeElement.textContent.trim()") == "Write Off"
        # the live one on the next row still works
        page.locator(f'tr.inv-row[data-id="{ids["sent"]}"]').get_by_role(
            "button", name="Write Off"
        ).click()
        assert [c[0] for c in page.evaluate("window._calls")] == ["writeOff"]

        # a read-only sign-in: no write button, grayed or live
        page.evaluate("() => App.setRole('readonly')")
        page.evaluate("location.hash = '#/customers'")
        page.locator("#page-content h2", has_text="Customers").wait_for()
        page.evaluate("location.hash = '#/invoices'")
        page.locator("tr.inv-row").first.wait_for()
        rows = page.evaluate(_ROW_BUTTONS, "#inv-list-table tbody tr.inv-row")
        for rid, buttons in rows.items():
            assert [b["label"] for b in buttons] == ["View", "Print"], rid
        assert page.locator("#inv-list-table [aria-disabled]").count() == 0

    _in_the_app(client, "#/invoices", test)


def test_a_hand_built_list_items_row_buttons_line_up(client, db_session):
    from app.models.items import Item, ItemType

    for n, track in enumerate([True, False, True, False]):
        db_session.add(
            Item(
                name=f"Part {n + 1:02d}",
                item_type=ItemType.PRODUCT if track else ItemType.SERVICE,
                rate=Decimal(10),
                track_inventory=track,
                is_active=True,
            )
        )
    db_session.commit()

    def test(page):
        page.locator("#items-list-table tbody tr").first.wait_for()
        rows = page.evaluate(_ROW_BUTTONS, "#items-list-table tbody tr[data-id]")
        assert len(rows) == 4
        for rid, buttons in rows.items():
            assert [b["label"] for b in buttons] == [
                "Edit",
                "Make Inactive",
                "Adjust",
                "History",
            ], rid
        xs = {tuple(b["x"] for b in buttons) for buttons in rows.values()}
        assert len(xs) == 1, xs
        why = "This item does not track quantity on hand"
        grayed = sorted(
            (b["label"], b["why"], b["said"])
            for buttons in rows.values()
            for b in buttons
            if b["off"]
        )
        assert grayed == [("Adjust", why, why)] * 2 + [("History", why, why)] * 2
        page.evaluate(
            "() => { window._calls = []; ItemsPage.showAdjust = (...a) => window._calls.push(a); }"
        )
        off = page.locator("#items-list-table button[aria-disabled='true']").first
        off.click(force=True)
        off.focus()
        page.keyboard.press("Enter")
        assert page.evaluate("window._calls") == []

        # read-only: Adjust (a write) is gone everywhere; History only reads,
        # so a service item's stays, grayed, saying why
        page.evaluate("() => App.setRole('readonly')")
        page.evaluate("location.hash = '#/customers'")
        page.locator("#page-content h2", has_text="Customers").wait_for()
        page.evaluate("location.hash = '#/items'")
        page.locator("#items-list-table tbody tr").first.wait_for()
        rows = page.evaluate(_ROW_BUTTONS, "#items-list-table tbody tr[data-id]")
        for buttons in rows.values():
            assert [b["label"] for b in buttons] == ["Edit", "History"]
            assert all(b["label"] == "History" for b in buttons if b["off"])

    _in_the_app(client, "#/items", test)


# ── The lists the 2.33.1 features added draw through the same list ───────


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def test_union_payroll_locals_are_a_record_list(client, db_session):
    """Union Payroll's locals: the shared pager, held headings and a sort
    that covers the whole list; a local's classifications are one too."""
    _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    ids = []
    for n in range(3):
        ids.append(
            _ok(
                client.post(
                    "/api/union/locals",
                    json={"name": f"Test Local {n + 1:02d}", "trade": f"Trade {3 - n}"},
                )
            )["id"]
        )
    for n in range(2):
        _ok(
            client.post(
                f"/api/union/locals/{ids[0]}/classifications",
                json={"name": f"Step {n + 1}", "sort_order": 10 * (n + 1)},
            )
        )

    def test(page):
        page.locator("#union-locals-table tbody tr").first.wait_for()
        assert _count(page, "union-locals") == "Records 1–3 of 3"
        names = """() => [...document.querySelectorAll('#union-locals-table tbody tr td:first-child')]
            .map(td => td.textContent.trim())"""
        assert page.evaluate(names) == [
            "Test Local 01",
            "Test Local 02",
            "Test Local 03",
        ]
        # a sort covers the list; the heading is a button the keyboard reaches
        page.locator("#union-locals-table th button.th-sort", has_text="Trade").click()
        assert page.evaluate(names)[0] == "Test Local 03"
        assert (
            page.evaluate(
                "() => getComputedStyle(document.querySelector('#union-locals-table thead th')).position"
            )
            == "sticky"
        )
        # the sections under the list keep their place on the page
        assert page.locator("#union-labor-h").count() == 1
        # a local's classifications: the same list, its Actions over its buttons
        page.evaluate(f"location.hash = '#/hr/union/{ids[0]}'")
        page.locator("#union-classes-table tbody tr").first.wait_for()
        assert _count(page, "union-classes") == "Records 1–2 of 2"
        th = page.locator("#union-classes-table th.actions")
        assert th.inner_text().strip().lower() == "actions"
        assert th.evaluate("t => getComputedStyle(t).textAlign") == "right"

    _in_the_app(client, "#/hr/union", test)


def test_a_jobs_change_orders_line_up_and_say_why(client, db_session):
    """A job's Change orders tab: the shared pager, and every row's buttons
    in the same places, the ones its change order rules out grayed with the
    reason; a read-only sign-in sees no grayed write button."""
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    owner = _ok(client.post("/api/customers", json={"name": "Test Clinic"}))
    job = _ok(
        client.post(
            "/api/jobs", json={"customer_id": owner["id"], "name": "Test addition"}
        )
    )
    _ok(
        client.put(
            f"/api/jobs/{job['id']}/contract",
            json={"contract_type": "lump_sum", "contract_amount": 100000},
        )
    )
    line = {"description": "Added lintels", "cost_type": "material", "quantity": 4}
    line.update({"unit_cost": 250, "markup_pct": 10})

    def co(kind, **extra):
        body = {"job_id": job["id"], "kind": kind, "lines": [line], **extra}
        return _ok(client.post("/api/change-orders", json=body))

    pco = co("pco", title="Lintels", date="2026-11-02")
    pending = co("owner", title="Door hardware", date="2026-11-03")
    _ok(client.post(f"/api/change-orders/{pending['id']}/submit", json={}))
    approved = co("owner", title="Paint", date="2026-11-04")
    _ok(client.post(f"/api/change-orders/{approved['id']}/submit", json={}))
    _ok(client.post(f"/api/change-orders/{approved['id']}/approve", json={}))
    gone = co("pco", title="Second-floor lintels", date="2026-11-05")
    _ok(client.post(f"/api/change-orders/{gone['id']}/withdraw"))

    # on the row: Edit or View, the next step where there is one, PDF and
    # More; every step under More (#1647, row_more test; NEW-319)
    step = {
        pco["id"]: ["Submit"],
        pending["id"]: ["Approve"],
        approved["id"]: [],
        gone["id"]: [],
    }
    more = ["Submit", "Approve", "Reject", "Withdraw", "Promote", "Revise"]
    more += ["Make sub order", "Void"]

    def test(page):
        page.locator("#page-content h2").first.wait_for()
        page.evaluate("async () => { await JobsPage.setTab('changeorders'); }")
        page.locator("#co-log tbody tr").first.wait_for()
        assert _count(page, "co-log-list") == "Records 1–4 of 4"
        rows = page.evaluate(_ROW_BUTTONS, "#co-log tbody tr[data-id]")
        assert len(rows) == 4
        for rid, buttons in rows.items():
            labels = [b["label"] for b in buttons][1:]
            assert labels == step[int(rid)] + ["PDF", "More"], rid
            # the next step on the row is always one it can take
            assert not any(b["off"] for b in buttons), rid
        # (the column is right-aligned: PDF and More sit at the same x on
        # every row, whether or not a step is before them)
        xs = {tuple(b["x"] for b in buttons[-2:]) for buttons in rows.values()}
        assert len(xs) == 1, xs
        for buttons in rows.values():
            for b in buttons:
                assert b["said"] == (b["why"] if b["off"] else ""), b
        # the items under More: every one on every row, the same way
        items = page.evaluate(_MENU_ITEMS, "#co-log tbody tr[data-id]")
        for rid, listed in items.items():
            assert [i["label"] for i in listed] == more, rid
        why = {
            rid: {i["label"]: i["why"] for i in listed if i["off"]}
            for rid, listed in items.items()
        }
        assert why[str(pco["id"])]["Approve"] == (
            "A potential change order is promoted to an owner change order, not approved"
        )
        assert why[str(approved["id"])]["Approve"] == (
            "This change order is already approved"
        )
        assert "Promote" not in why[str(pco["id"])]
        assert why[str(pending["id"])]["Make sub order"] == (
            "Approve this change order first"
        )
        assert "Void" not in why[str(approved["id"])]
        assert why[str(gone["id"])]["Withdraw"] == (
            "This change order is already withdrawn"
        )
        for listed in items.values():
            for i in listed:
                assert i["said"] == (i["why"] if i["off"] else ""), i
        # an unavailable one does nothing
        page.evaluate(
            "() => { window._calls = []; JobsPage.coVoid = (...a) => window._calls.push(a); }"
        )
        row = page.locator(f'#co-log tr[data-id="{pco["id"]}"]')
        row.get_by_role("button", name="More").click()
        void = row.get_by_role("menuitem", name="Void")
        sync_api.expect(void).to_be_visible()
        void.click(force=True)
        void.focus()
        page.keyboard.press("Enter")
        assert page.evaluate("window._calls") == []
        page.keyboard.press("Escape")

        # read-only: no write button, grayed or live
        page.evaluate("() => App.setRole('readonly')")
        page.evaluate("location.hash = '#/customers'")
        page.locator("#page-content h2", has_text="Customers").wait_for()
        page.evaluate(f"location.hash = '#/jobs/{job['id']}'")
        page.locator("#page-content h2").first.wait_for()
        page.evaluate("async () => { await JobsPage.setTab('changeorders'); }")
        page.locator("#co-log tbody tr").first.wait_for()
        rows = page.evaluate(_ROW_BUTTONS, "#co-log tbody tr[data-id]")
        for buttons in rows.values():
            assert not ({b["label"] for b in buttons} & {"Submit", "Approve", "Reject"})
            # every item under More is a write: no More at all
            assert "More" not in {b["label"] for b in buttons}
        # the PDF a sub change order has none of is a read, still saying why
        assert page.locator("#co-log [aria-disabled]").count() == 0
        # every row keeps View and PDF (NEW-322: View was the edit's call, a
        # write's, so the row was left with PDF alone), and View opens the
        # change order with everything in it locked, a draft's included
        for rid, buttons in rows.items():
            assert [b["label"] for b in buttons] == ["View", "PDF"], rid
        row = page.locator(f'#co-log tr[data-id="{pco["id"]}"]')
        row.get_by_role("button", name="View").click()
        form = page.locator("#co-form")
        sync_api.expect(form).to_be_visible()
        assert page.locator("#co-title").input_value() == "Lintels"
        assert form.locator(".co-l-desc").first.input_value() == "Added lintels"
        fields = form.locator("input, select, textarea")
        assert fields.count() > 10
        assert (
            form.locator("input:enabled, select:enabled, textarea:enabled").count() == 0
        )
        assert form.get_by_role("button", name="Save Change Order").count() == 0
        assert form.get_by_role("button", name="+ Add line").count() == 0
        sync_api.expect(form.get_by_role("button", name="Remove line")).to_be_hidden()

    _in_the_app(client, f"#/jobs/{job['id']}", test)
