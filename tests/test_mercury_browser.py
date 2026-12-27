"""Drive the Mercury controls against the real routes with a mocked bank API."""

from urllib.parse import urlsplit

import pytest

from app.models.banking import BankTransaction
from tests.app_questions import on_question
from tests.test_mercury import TOKEN, bank as bank, transport as transport
from tests.test_mercury_webhooks import SECRET, deliver, event

sync_api = pytest.importorskip("playwright.sync_api")


def _sync_and_redraw(page, said):
    """Sync Mercury, and wait for what follows it: the toast, and then the
    Banking page drawn again (syncMercury calls BankingPage.go after the
    toast, without waiting). A click made between the two landed on the old
    page, and the redraw took it away: the Balance webhooks panel opened and
    was replaced, closed, and its secret field never became visible (#1095,
    under CI's load). The old page's balances table is marked; the new one
    has no mark. (It was the mapping select, which is in bank feed setup, in
    Settings, since #1322.)"""
    page.evaluate(
        "() => { document.querySelector('#mercury-balances').dataset.beforeSync = '1'; }"
    )
    page.get_by_role("button", name="Sync Mercury", exact=True).click()
    page.get_by_text(said, exact=True).wait_for()
    page.wait_for_function(
        "() => { const m = document.querySelector('#mercury-balances');"
        " return !!m && !m.dataset.beforeSync; }"
    )


def _to_setup(page):
    """Banking's link to bank feed setup: Settings, on its Bank Feeds
    section (#1322)."""
    page.get_by_role("link", name="Bank feed setup").first.click()
    page.wait_for_function("() => location.hash === '#/settings'")
    page.locator("#settings-h-bank-feeds").wait_for()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_connect_map_sync_review_and_disconnect_in_browser(
    client, db_session, bank, transport, tmp_path, theme
):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 1000})
        page.add_init_script(f"localStorage.setItem('slowbooks-theme', '{theme}')")
        page.clock.install()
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
            page.goto("http://testserver/#/banking")
            page.locator("#splash-dismiss").click()
            # connecting, the mapping and the webhook secret are bank feed
            # setup, in Settings (#1322); Banking says none is connected
            page.get_by_text("No bank feed is connected.", exact=False).wait_for()
            _to_setup(page)
            page.screenshot(path=str(tmp_path / "mercury-connect.png"), full_page=True)
            page.get_by_label("Mercury read-only API token").fill(TOKEN)
            page.get_by_role("button", name="Connect Mercury", exact=True).click()
            mapping = page.get_by_role("combobox", name="Import My LLC into")
            # the chart account the feed imports into, the feed's name after
            # it (2.31.1: the list offers the chart's bank accounts); the
            # choice is saved as it is made
            choice = mapping.locator("option", has_text="(Mercury LLC)")
            mapping.select_option(label=choice.inner_text().strip())
            page.get_by_text("Mapping saved", exact=True).wait_for()
            # the details' summary, not the card note's entry of that name (#977)
            page.locator("summary", has_text="Balance webhooks").click()
            registration = page.get_by_label("Mercury registration JSON").input_value()
            assert '"checkingAccount.balance.updated"' in registration
            page.get_by_label("Webhook signing secret").fill(SECRET)
            page.get_by_role("button", name="Save Webhook Secret", exact=True).click()
            page.get_by_text("Webhook secret saved.", exact=False).wait_for()
            assert TOKEN not in page.content()
            assert SECRET not in page.content()
            # syncing is Banking's
            page.goto("http://testserver/#/banking")
            page.get_by_label("Import transactions posted since").fill("2026-08-01")
            _sync_and_redraw(page, "Mercury: 1 new, 0 already imported, 0 matched")
            _sync_and_redraw(page, "Mercury: 0 new, 1 already imported, 0 matched")
            assert db_session.query(BankTransaction).count() == 1
            page.get_by_text("Waiting for the first webhook.", exact=False).wait_for()
            page.get_by_label("Import transactions posted since").fill("2026-07-01")
            assert deliver(client, event()).json()["status"] == "updated"
            page.clock.fast_forward(15000)
            page.locator(".mercury-current").get_by_text(
                "7000.01 USD", exact=True
            ).wait_for()
            assert page.locator(".mercury-available").inner_text() == "6900.01 USD"
            assert page.locator(".mercury-inflight").inner_text() == "100 USD"
            assert (
                page.get_by_label("Import transactions posted since").input_value()
                == "2026-07-01"
            )
            # the mapping, as text here
            assert page.locator(".feed-imports-into").inner_text().endswith("Checking")
            assert page.locator("select.mercury-map").count() == 0
            page.screenshot(path=str(tmp_path / "mercury-banking.png"), full_page=True)
            assert TOKEN not in page.content()
            assert SECRET not in page.content()
            page.locator(f'a.card-link[href="#/banking/{bank.account_id}"]').click()
            page.get_by_role("cell").filter(has_text="Client LLC").wait_for()
            page.get_by_text(
                "ACH credit · Invoice 42 · August consulting", exact=True
            ).wait_for()
            assert db_session.query(BankTransaction).one().transaction_id is None
            page.goto("http://testserver/#/banking")
            _to_setup(page)
            # the saved mapping shows the feed's chart account chosen
            page.locator(".mercury-map").wait_for()
            assert (
                page.locator(".mercury-map").input_value() == f"acct:{bank.account_id}"
            )
            on_question(page, lambda dialog: dialog.accept())
            page.get_by_role("button", name="Disconnect", exact=True).click()
            page.get_by_label("Mercury read-only API token").wait_for()
            assert db_session.query(BankTransaction).count() == 1
            assert not errors
        finally:
            browser.close()


def test_a_bookkeeper_syncs_with_the_saved_mapping(client, db_session, bank, transport):
    """A bookkeeper reads the mapping as text with a sentence saying why, and
    Sync imports through the administrator's mapping without posting /map."""
    from tests.test_mercury import connect_and_map
    from tests.test_rbac_users import _login_as, _mk_user

    connect_and_map(client, bank)
    _mk_user(db_session, "keeper", "a-test-password-123", "bookkeeper")
    _login_as(client, "keeper", "a-test-password-123")
    sent = []
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 1000})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def serve(route):
            url = urlsplit(route.request.url)
            if url.hostname != "testserver":
                return route.abort()
            sent.append((route.request.method, url.path))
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
            page.goto("http://testserver/#/banking")
            page.locator("#splash-dismiss").click()
            # the chart account the feed imports into, as text (#718)
            mapped = page.locator(".feed-imports-into")
            mapped.wait_for()
            assert mapped.inner_text().endswith("Checking")
            assert page.locator("select.mercury-map").count() == 0
            page.get_by_text(
                "Only an administrator can change where a feed imports.",
                exact=False,
            ).wait_for()
            assert (
                page.get_by_role("button", name="Disconnect", exact=True).count() == 0
            )
            page.get_by_label("Import transactions posted since").fill("2026-08-01")
            page.get_by_role("button", name="Sync Mercury", exact=True).click()
            page.get_by_text(
                "Mercury: 1 new, 0 already imported, 0 matched", exact=True
            ).wait_for()
            assert ("POST", "/api/mercury/map") not in sent
            assert db_session.query(BankTransaction).count() == 1
            assert errors == []
        finally:
            browser.close()


def test_a_bookkeeper_on_an_unconnected_card_is_told_who_connects(client, db_session):
    """Mercury not connected: a bookkeeper's card says an administrator
    connects the bank feed, as SimpleFIN's does, and offers no connect form
    (W-34: it said "connect here" with nothing to connect with). The card
    is in bank feed setup, in Settings (#1322)."""
    from tests.test_rbac_users import _login_as, _mk_user

    _mk_user(db_session, "keeper", "a-test-password-123", "bookkeeper")
    _login_as(client, "keeper", "a-test-password-123")
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 1000})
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
            page.goto("http://testserver/#/banking")
            page.locator("#splash-dismiss").click()
            _to_setup(page)
            card = page.locator(".card", has_text="Bank Feed (Mercury)")
            card.wait_for()
            note = card.locator("[data-admin-note]")
            note.wait_for()
            assert note.inner_text() == "An administrator connects the bank feed."
            # the card's teaching is behind its tortoise (#977)
            assert "then connect here" in card.locator(".hint-pop").text_content()
            assert "then connect here" not in card.inner_text()
            assert note.is_visible()
            # the connect form is an administrator's: drawn, but not shown
            assert card.locator("form[data-admin]").is_visible() is False
            assert (
                card.get_by_label("Mercury read-only API token").is_visible() is False
            )
            assert (
                card.get_by_role("button", name="Connect Mercury").is_visible() is False
            )
            assert errors == []
        finally:
            browser.close()
