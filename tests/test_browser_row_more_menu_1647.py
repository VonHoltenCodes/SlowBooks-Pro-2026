"""A row's More menu (#1647), in a real browser against the real routes, on
a construction job's Change orders tab.

Each change order's row drew ten buttons on three lines. The row now keeps
Edit or View, the change order's next step where it has one (Submit,
Approve or Promote) and PDF, on one line, and every step (Submit, Approve,
Reject, Withdraw, Promote, Revise, Make sub order, Void) is under a More
button (NEW-319: six on the row ran past the table at 1280 in wider fonts),
the shared rowMore() in utils.js: a WAI-ARIA menu button. Opened by the
mouse or the keyboard, walked with the arrows, Home and End, closed by
Escape back to the button; an unavailable item says why and does nothing,
a live one does its work; the menu opens inside the window, beside its
button, on the last row of a list as well."""

from urllib.parse import urlsplit

import pytest

from app.models.change_orders import ChangeOrder
from tests.app_questions import on_question

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _books(client, extra=0):
    """A construction job with a pending owner change order, an approved
    one, a draft potential one, and `extra` more drafts (a list that
    scrolls)."""
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    owner = _ok(client.post("/api/customers", json={"name": "Test Owner"}))
    job = _ok(
        client.post("/api/jobs", json={"customer_id": owner["id"], "name": "Test job"})
    )
    _ok(
        client.put(
            f"/api/jobs/{job['id']}/contract",
            json={"contract_type": "lump_sum", "contract_amount": 100000},
        )
    )
    line = {"description": "Test line", "cost_type": "material", "quantity": 1}
    line.update({"unit_cost": 100, "markup_pct": 10})

    def co(kind, title, day):
        body = {"job_id": job["id"], "kind": kind, "lines": [line]}
        body.update({"title": title, "date": f"2026-11-{day:02d}"})
        return _ok(client.post("/api/change-orders", json=body))

    pending = co("owner", "Pending one", 1)
    _ok(client.post(f"/api/change-orders/{pending['id']}/submit", json={}))
    approved = co("owner", "Approved one", 2)
    _ok(client.post(f"/api/change-orders/{approved['id']}/submit", json={}))
    _ok(client.post(f"/api/change-orders/{approved['id']}/approve", json={}))
    pco = co("pco", "Potential one", 3)
    for n in range(extra):
        co("pco", f"Potential {n + 2}", 4 + n % 20)
    return job, {"pending": pending, "approved": approved, "pco": pco}


def _in_the_app(client, job_id, test, width=1280, height=800):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": width, "height": height})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        on_question(page, lambda dialog: dialog.accept())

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
            page.goto(f"http://testserver/#/jobs/{job_id}")
            page.locator("#splash-dismiss").click()
            page.locator('[data-jobtab="changeorders"]').click()
            page.locator("#co-log tbody tr").first.wait_for()
            test(page)
            assert errors == []
        finally:
            browser.close()


def _row(page, co):
    return page.locator(f'#co-log tr[data-id="{co["id"]}"]')


def _focused(page):
    return page.evaluate(
        "() => { const a = document.activeElement;"
        " const l = a.getAttribute('aria-labelledby');"
        " return l ? document.getElementById(l).textContent : a.textContent.trim(); }"
    )


def _inside_window(page, menu):
    box = menu.bounding_box()
    size = page.viewport_size
    assert box["x"] >= 0 and box["y"] >= 0, box
    assert box["x"] + box["width"] <= size["width"], (box, size)
    assert box["y"] + box["height"] <= size["height"], (box, size)
    return box


def test_the_row_is_one_line_and_more_opens_by_the_mouse(client, db_session):
    job, cos = _books(client)

    def test(page):
        for co in cos.values():
            tops = _row(page, co).evaluate(
                "tr => [...tr.querySelectorAll('td.actions > button, td.actions > .row-more > button')]"
                ".filter(b => b.offsetParent).map(b => Math.round(b.getBoundingClientRect().top))"
            )
            assert len(tops) in (3, 4) and len(set(tops)) == 1, tops
        row = _row(page, cos["pco"])
        more = row.get_by_role("button", name="More")
        assert more.get_attribute("aria-haspopup") == "menu"
        expect(more).to_have_attribute("aria-expanded", "false")
        menu = row.get_by_role("menu")
        expect(menu).to_be_hidden()
        more.click()
        expect(menu).to_be_visible()
        expect(more).to_have_attribute("aria-expanded", "true")
        items = menu.get_by_role("menuitem")
        expect(items).to_have_count(8)
        assert _focused(page) == "Submit"
        # beside its button, inside the window
        box = _inside_window(page, menu)
        button = more.bounding_box()
        assert box["y"] >= button["y"] + button["height"] - 1, (box, button)
        # one open at a time
        other = _row(page, cos["pending"]).get_by_role("button", name="More")
        other.click()
        expect(_row(page, cos["pending"]).get_by_role("menu")).to_be_visible()
        expect(menu).to_be_hidden()
        expect(more).to_have_attribute("aria-expanded", "false")
        # a click elsewhere closes it
        page.locator("#page-content h2").first.click()
        expect(_row(page, cos["pending"]).get_by_role("menu")).to_be_hidden()
        expect(other).to_have_attribute("aria-expanded", "false")

    _in_the_app(client, job["id"], test)


def test_the_keyboard_opens_walks_and_closes_the_menu(client, db_session):
    job, cos = _books(client)

    def test(page):
        row = _row(page, cos["pco"])
        more = row.get_by_role("button", name="More")
        menu = row.get_by_role("menu")
        more.focus()
        page.keyboard.press("Enter")
        expect(menu).to_be_visible()
        assert _focused(page) == "Submit"
        page.keyboard.press("ArrowDown")
        assert _focused(page) == "Approve"
        for _ in range(6):
            page.keyboard.press("ArrowDown")
        assert _focused(page) == "Void"
        # round from the last to the first, and back
        page.keyboard.press("ArrowDown")
        assert _focused(page) == "Submit"
        page.keyboard.press("ArrowUp")
        assert _focused(page) == "Void"
        page.keyboard.press("Home")
        assert _focused(page) == "Submit"
        page.keyboard.press("End")
        assert _focused(page) == "Void"
        # the keyboard's ring shows on the item
        ring = page.evaluate(
            "() => getComputedStyle(document.activeElement).outlineStyle"
        )
        assert ring == "solid"
        # Escape closes it, back on More
        page.keyboard.press("Escape")
        expect(menu).to_be_hidden()
        expect(more).to_be_focused()
        expect(more).to_have_attribute("aria-expanded", "false")
        # Down opens it too, Space as well; Tab closes it and moves on
        page.keyboard.press("ArrowDown")
        expect(menu).to_be_visible()
        assert _focused(page) == "Submit"
        page.keyboard.press("Escape")
        page.keyboard.press(" ")
        expect(menu).to_be_visible()
        page.keyboard.press("Tab")
        expect(menu).to_be_hidden()
        expect(more).not_to_be_focused()
        expect(more).to_have_attribute("aria-expanded", "false")

    _in_the_app(client, job["id"], test)


def test_an_unavailable_item_says_why_and_a_live_one_works(client, db_session):
    job, cos = _books(client)

    def test(page):
        row = _row(page, cos["pending"])
        row.get_by_role("button", name="More").click()
        menu = row.get_by_role("menu")
        expect(menu).to_be_visible()
        # Void on a pending change order: listed, grayed, saying why
        void = menu.get_by_role("menuitem", name="Void", exact=True)
        why = "Only an approved change order can be voided"
        expect(void).to_have_attribute("aria-disabled", "true")
        expect(void).to_have_accessible_description(why)
        expect(void).to_contain_text(why)
        assert void.get_attribute("data-destructive") is not None
        # chosen, it does nothing: the menu stays and nothing is sent
        void.click(force=True)
        expect(menu).to_be_visible()
        page.keyboard.press("End")
        page.keyboard.press("Enter")
        expect(menu).to_be_visible()
        # Withdraw does its work (the confirm is accepted)
        menu.get_by_role("menuitem", name="Withdraw").click()
        expect(_row(page, cos["pending"]).locator("td").nth(2)).to_have_text(
            "Withdrawn", ignore_case=True
        )
        # Void is live on the approved one, in the danger color
        approved = cos["approved"]["id"]
        live = page.locator(f"[role=menuitem][onclick='JobsPage.coVoid({approved})']")
        assert live.get_attribute("aria-disabled") is None
        color = live.evaluate("b => getComputedStyle(b).color")
        danger = page.evaluate(
            "() => { const s = document.createElement('span');"
            " s.style.color = 'var(--text-danger)'; document.body.append(s);"
            " const c = getComputedStyle(s).color; s.remove(); return c; }"
        )
        assert color == danger

    _in_the_app(client, job["id"], test)
    db_session.expire_all()
    status = {c.id: c.status for c in db_session.query(ChangeOrder).all()}
    assert status[cos["pending"]["id"]] == "withdrawn"
    assert status[cos["approved"]["id"]] == "approved"


@pytest.mark.parametrize("width", [1280, 1024])
def test_the_last_rows_menu_stays_in_the_window(client, db_session, width):
    job, cos = _books(client, extra=30)

    def test(page):
        rows = page.locator("#co-log tbody tr[data-id]")
        last = rows.last
        last.scroll_into_view_if_needed()
        more = last.get_by_role("button", name="More")
        more.click()
        menu = last.get_by_role("menu")
        expect(menu).to_be_visible()
        _inside_window(page, menu)
        # the item under the pointer is the item: nothing lies over it
        hit = page.evaluate(
            "(m) => { const r = m.lastElementChild.getBoundingClientRect();"
            " return document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)"
            ".closest('[role=menuitem]') === m.lastElementChild; }",
            menu.element_handle(),
        )
        assert hit
        # a scroll of the list closes it, as a page's scroll does
        page.locator("#co-log").evaluate(
            "t => { const b = t.closest('.table-container'); b.scrollTop = 0; }"
        )
        expect(menu).to_be_hidden()

    _in_the_app(client, job["id"], test, width=width, height=700)


# The Mac's system fonts set the app's text about 12% wider than Windows'
# Tahoma (2.33.1 gate round 2, NEW-319). Whatever font this machine draws
# with, the page's text is widened by letter spacing to 12% past it, the
# Windows width or wider.
_WIDER = """(ratio) => {
    const probe = document.createElement('span');
    probe.className = 'btn btn-sm';
    probe.style.cssText = 'position:absolute;visibility:hidden;white-space:nowrap';
    probe.textContent = 'Edit Submit Approve Reject PDF More Door hardware';
    document.body.append(probe);
    const w = probe.getBoundingClientRect().width;
    const px = ratio * w / probe.textContent.length;
    probe.remove();
    const st = document.createElement('style');
    st.textContent = `#page-content, #page-content button { letter-spacing: ${px}px; }`;
    document.head.append(st);
    return px;
}"""

_FIT = """() => {
    const box = document.querySelector('#co-log').closest('.table-container');
    const edge = box.getBoundingClientRect().right;
    const rows = [...document.querySelectorAll('#co-log tbody tr[data-id]')];
    const lines = (td) => {
        const r = document.createRange();
        r.selectNodeContents(td);
        return new Set([...r.getClientRects()].map(x => Math.round(x.top))).size;
    };
    const titleAt = [...document.querySelectorAll('#co-log thead th')]
        .findIndex(th => th.textContent.trim() === 'Title');
    return {
        edge, scrollWidth: box.scrollWidth, clientWidth: box.clientWidth,
        rights: rows.map(tr => {
            const more = tr.querySelector('.row-more-btn');
            return more ? more.getBoundingClientRect().right : null;
        }),
        controls: rows.map(tr => [...tr.querySelectorAll(
            'td.actions > button, td.actions > .row-more > button')]
            .filter(b => b.offsetParent).length),
        titleLines: rows.map(tr => lines(tr.children[titleAt])),
    };
}"""


def test_at_1280_in_wider_fonts_more_is_inside_the_table(client, db_session):
    """NEW-319: at 1280 x 860 in fonts about 12% wider than Tahoma, every
    change order row's buttons, More included, are inside the table's box
    with no sideways scroll, and a two-word title takes at most two lines.
    A row shows four controls at most: Edit or View, its next step, PDF,
    More."""
    job, cos = _books(client, extra=15)

    def test(page):
        page.evaluate(_WIDER, 0.12)
        fit = page.evaluate(_FIT)
        assert fit["scrollWidth"] <= fit["clientWidth"], fit
        assert all(r is not None and r <= fit["edge"] for r in fit["rights"]), fit
        assert max(fit["controls"]) <= 4, fit
        assert max(fit["titleLines"]) <= 2, fit

    _in_the_app(client, job["id"], test, width=1280, height=860)


def test_one_text_size_larger_at_1280_the_row_still_fits(client, db_session):
    """NEW-321: at 1280 and text size 115%, in the Mac's wider fonts, the
    table ran 115 px past its box, PDF and More with it. The log's cells
    stand closer together, and on a page narrower than 1280 a row leaves
    its next step to More: Edit or View, PDF and More stay, inside the
    table, with no sideways scroll. At the usual size the step is on the
    row as before."""
    job, cos = _books(client, extra=15)

    def test(page):
        page.evaluate(_WIDER, 0.12)
        pending = _row(page, cos["pending"])
        step = pending.locator("td.actions > button[data-co-step]")
        assert step.text_content() == "Approve"
        sync_api.expect(step).to_be_visible()
        usual = page.evaluate(_FIT)
        assert usual["scrollWidth"] <= usual["clientWidth"], usual
        assert max(usual["controls"]) == 4, usual

        page.evaluate(
            "() => document.documentElement.setAttribute('data-text-size', '115')"
        )
        fit = page.evaluate(_FIT)
        assert fit["scrollWidth"] <= fit["clientWidth"], fit
        assert all(r is not None and r <= fit["edge"] for r in fit["rights"]), fit
        assert max(fit["controls"]) == 3, fit
        assert max(fit["titleLines"]) <= 2, fit
        sync_api.expect(step).to_be_hidden()
        assert [
            b.strip()
            for b in pending.locator("td.actions > button:visible").all_text_contents()
        ] == ["Edit", "PDF"]
        # the step it left is under More, live
        pending.get_by_role("button", name="More").click()
        approve = pending.get_by_role("menuitem", name="Approve")
        sync_api.expect(approve).to_be_visible()
        assert approve.get_attribute("aria-disabled") is None
        page.keyboard.press("Escape")

    _in_the_app(client, job["id"], test, width=1280, height=860)


def test_a_long_word_in_a_title_does_not_scroll_the_table(client, db_session):
    """NEW-325: at 1280 and text size 115% the table had about a pixel to
    spare, and a title with one long word ("Countertop replacement") set
    the Title column wider than the room left: the table scrolled sideways.
    The title is the one column of free text, so it gives way: a word
    longer than the room breaks, and every row's buttons stay inside."""
    job, cos = _books(client, extra=15)
    line = {"description": "Test line", "cost_type": "material", "quantity": 1}
    line.update({"unit_cost": 100, "markup_pct": 10})
    for title in (
        "Countertop replacement",
        "Weatherstripping reinstallation",
        "Telecommunications closet",
        "Electromechanical recommissioning",
    ):
        body = {"job_id": job["id"], "kind": "owner", "lines": [line]}
        body.update({"title": title, "date": "2026-11-28"})
        _ok(client.post("/api/change-orders", json=body))

    def test(page):
        page.evaluate(_WIDER, 0.12)
        page.evaluate(
            "() => document.documentElement.setAttribute('data-text-size', '115')"
        )
        fit = page.evaluate(_FIT)
        assert fit["scrollWidth"] <= fit["clientWidth"], fit
        assert all(r is not None and r <= fit["edge"] for r in fit["rights"]), fit
        # the short titles are as they were: one line or two, never more
        short = page.evaluate("""() => {
            const at = [...document.querySelectorAll('#co-log thead th')]
                .findIndex(th => th.textContent.trim() === 'Title');
            return [...document.querySelectorAll('#co-log tbody tr[data-id]')]
                .filter(tr => /^(Pending|Approved|Potential) /.test(tr.children[at].textContent))
                .map(tr => { const r = document.createRange(); r.selectNodeContents(tr.children[at]);
                    return new Set([...r.getClientRects()].map(x => Math.round(x.top))).size; });
        }""")
        assert short and max(short) <= 2, short

    _in_the_app(client, job["id"], test, width=1280, height=860)
