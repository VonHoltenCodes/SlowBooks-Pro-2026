"""Drive the LedgerSync controls against the real routes with a mocked LedgerSync."""

from urllib.parse import urlsplit

import pytest

from app.models.banking import BankTransaction
from tests.app_questions import on_question
from tests.test_ledgersync import (
    ACCOUNTS,
    SECOND,
    SETUP_TOKEN,
    TOKEN,
    account,
    page as listed,
)
from tests.test_ledgersync import bank as bank, fake as fake  # noqa: F401

sync_api = pytest.importorskip("playwright.sync_api")

THIRD = "acc_TEST_3"


def _sync_and_redraw(page, said):
    """Sync, and wait for what follows it: the toast, and then the Banking
    page drawn again (as tests/test_mercury_browser.py waits, #1095)."""
    page.evaluate(
        "() => { document.querySelector('#ledgersync-balances').dataset.beforeSync = '1'; }"
    )
    page.get_by_role("button", name="Sync LedgerSync", exact=True).click()
    page.get_by_text(said, exact=True).wait_for()
    page.wait_for_function(
        "() => { const m = document.querySelector('#ledgersync-balances');"
        " return !!m && !m.dataset.beforeSync; }"
    )


def _to_setup(page):
    page.get_by_role("link", name="Bank feed setup").first.click()
    page.wait_for_function("() => location.hash === '#/settings'")
    page.locator("#settings-h-bank-feeds").wait_for()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_connect_map_sync_and_disconnect_in_browser(
    client, db_session, bank, fake, tmp_path, theme  # noqa: F811
):
    fake.answers["GET", ACCOUNTS] = listed(
        account(),
        account(id=SECOND, name="Travel Card", type="credit_card", mask="0002"),
        account(id=THIRD, name="Truck Loan", type="loan", mask="0003"),
    )
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 1000})
        page.add_init_script(f"localStorage.setItem('slowbooks-theme', '{theme}')")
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
            page.get_by_text("No bank feed is connected.", exact=False).wait_for()
            _to_setup(page)
            # LedgerSync is the first feed in the section, under its logo
            cards = page.locator("#bank-feed-setup .card-header")
            assert cards.first.text_content().startswith("Bank Feed (LedgerSync)")
            logo = page.get_by_role("img", name="LedgerSync")
            logo.wait_for()
            assert logo.evaluate("img => img.complete && img.naturalWidth > 0")
            page.screenshot(
                path=str(tmp_path / f"ledgersync-connect-{theme}.png"), full_page=True
            )
            page.get_by_label("LedgerSync setup token").fill(SETUP_TOKEN)
            page.get_by_role("button", name="Connect LedgerSync", exact=True).click()
            mapping = page.get_by_role("combobox", name="Import Prairie Checking into")
            choice = mapping.locator("option", has_text="(Prairie)")
            mapping.select_option(label=choice.inner_text().strip())
            page.get_by_text("Mapping saved", exact=True).wait_for()
            # the card the bank also shared is offered the chart's credit
            # card account and no bank account (#1989); nothing is chosen
            card = page.locator(f'tr[data-ledgersync-account="{SECOND}"]')
            assert "Travel Card" in card.inner_text()
            box = card.get_by_role("combobox", name="Import Travel Card into")
            assert box.input_value() == ""
            assert box.locator("option", has_text="Credit Card").count() == 1
            assert box.locator("option", has_text="Prairie").count() == 0
            # the loan is listed, and cannot be chosen
            loan = page.locator(f'tr[data-ledgersync-account="{THIRD}"]')
            assert "Truck Loan" in loan.inner_text()
            assert "Not imported in this version" in loan.inner_text()
            assert loan.get_by_role("combobox").count() == 0
            assert "Example Company" in page.locator("#bank-feed-setup").inner_text()
            page.screenshot(
                path=str(tmp_path / f"ledgersync-connected-{theme}.png"),
                full_page=True,
            )
            for secret in (SETUP_TOKEN, TOKEN):
                assert secret not in page.content()
            # the first sync is offered where the account was chosen, and
            # ends on Bank Accounts, where the line waits
            page.get_by_label("Import transactions posted since").fill("2026-08-01")
            page.get_by_role("button", name="Sync LedgerSync", exact=True).click()
            page.get_by_text(
                "LedgerSync: 1 new, 0 already imported, 0 matched."
                " They are in To review on Bank Accounts",
                exact=True,
            ).wait_for()
            page.wait_for_function("() => location.hash === '#/banking'")
            page.locator("#ledgersync-balances").wait_for()
            # every sync after is Banking's
            _sync_and_redraw(page, "LedgerSync: 0 new, 1 already imported, 0 matched")
            assert db_session.query(BankTransaction).count() == 1
            # only what imports is on Banking's card: the checking account
            # and the card, which reads "Not imported" until it is chosen
            assert page.locator("#ledgersync-balances tbody tr").count() == 2
            assert (
                page.locator(
                    f'#ledgersync-balances tr[data-ledgersync-account="{THIRD}"]'
                ).count()
                == 0
            )
            page.screenshot(
                path=str(tmp_path / f"ledgersync-banking-{theme}.png"), full_page=True
            )
            assert TOKEN not in page.content()
            _to_setup(page)
            on_question(page, lambda dialog: dialog.accept())
            page.get_by_role("button", name="Disconnect", exact=True).click()
            page.get_by_label("LedgerSync setup token").wait_for()
            # what came in stays
            assert db_session.query(BankTransaction).count() == 1
            assert not errors
        finally:
            browser.close()
