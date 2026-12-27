"""LedgerSync's statements and check images on the screen, in a real browser
against the real routes (LedgerSync itself is the stand-in of
tests/test_ledgersync.py): choosing the bank account in bank feed setup,
with the suggestion offered and not applied; the image on a statement line,
every image of a deposit, the images matched to no line, the Statements
list, and the statement offered on Reconcile."""

from urllib.parse import urlsplit

import pytest

from app.models.banking import BankTransaction
from tests import test_ledgersync
from tests.app_questions import on_question
from tests.test_ledgersync import (
    ACCOUNT,
    ACCOUNTS,
    BANK,
    CHECKS,
    DOCUMENTS,
    DOCUMENTS_BANK,
    PDF_BYTES,
    STATEMENTS,
    TRANSACTIONS,
    account,
    check,
    connect,
    documents_account,
    page as listed,
    statement,
    statement_file,
    the_file,
    transaction,
)
from tests.test_ledgersync_documents import PRAIRIE, checks, link, sync

sync_api = pytest.importorskip("playwright.sync_api")

fake = test_ledgersync.fake
bank = test_ledgersync.bank

# a real, small PNG: the browser has to draw it
PNG = bytes.fromhex(
    "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
    "1f15c4890000000d49444154789c6360f8cfc0f01f00050001ff8d1a2b"
    "a50000000049454e44ae426082"
)


def _browse(client, address, test):
    with sync_api.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except Exception as exc:
            pytest.skip(f"Playwright Chromium is unavailable: {exc}")
        page = browser.new_page(viewport={"width": 1280, "height": 1000})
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
            page.goto(f"http://testserver/{address}")
            page.locator("#splash-dismiss").click()
            test(page)
            assert errors == []
        finally:
            browser.close()


def _two_connections(client, bank, fake):
    fake.answers["GET", ACCOUNTS] = listed(account(), documents_account())
    fake.answers["GET", BANK] = {"id": "con_TEST_1", **PRAIRIE}
    fake.answers["GET", DOCUMENTS_BANK] = {"id": "con_FDE_1", **PRAIRIE}
    connect(client)
    r = client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    assert r.status_code == 200, r.text


def test_the_bank_account_is_chosen_with_the_suggestion_offered(client, bank, fake):
    _two_connections(client, bank, fake)

    def test(page):
        page.get_by_role("link", name="Bank feed setup").first.click()
        page.locator("#settings-h-bank-feeds").wait_for()
        row = page.locator(f'tr[data-ledgersync-account="{DOCUMENTS}"]')
        row.wait_for()
        assert "Not imported in this version" not in row.inner_text()
        # two accounts of one name: the box says which it is, and what for
        box = page.get_by_role(
            "combobox", name="Statements and check images of Prairie Checking are for"
        )
        assert box.input_value() == ""
        status = client.get("/api/ledgersync/status").json()
        assert status["document_map"] == {}
        assert "Suggested" in row.inner_text()
        row.get_by_role("button", name="Use the suggestion").click()
        # saved, and the setup drawn again from what the server kept
        page.wait_for_function(
            """() => { const s = document.querySelector('.ledgersync-docs-map');
                const row = s && s.closest('tr');
                return row && s.value !== '' && !row.innerText.includes('Suggested'); }"""
        )
        status = client.get("/api/ledgersync/status").json()
        assert status["document_map"] == {DOCUMENTS: bank.id}
        row = page.locator(f'tr[data-ledgersync-account="{DOCUMENTS}"]')
        assert "Suggested" not in row.inner_text()
        # the other feed boxes are as they were
        assert status["account_map"] == {ACCOUNT: bank.id}

    _browse(client, "#/banking", test)


def test_images_and_statements_on_the_register(client, db_session, bank, fake):
    _two_connections(client, bank, fake)
    link(client, {DOCUMENTS: bank.id})
    fake.answers["GET", STATEMENTS] = listed(statement())
    fake.answers["GET", statement_file()] = the_file(PDF_BYTES, "application/pdf")
    fake.answers["GET", TRANSACTIONS] = listed(
        transaction(id="txn_TEST_1", amount=900.00),
        transaction(id="txn_TEST_2", amount=-424.87, date="2026-08-11"),
    )
    checks(
        fake,
        check(1, amount=450.00, transaction_id="txn_TEST_1"),
        check(2, amount=450.00, transaction_id="txn_TEST_1"),
        check(3, transaction_id="txn_TEST_2", ocr={"pay_to": "Example Supply Co"}),
        check(4),
        data=PNG,
    )
    assert sync(client)["documents"]["images_kept"] == 4
    lines = {
        t.import_id.rsplit(":", 1)[-1]: t.id for t in db_session.query(BankTransaction)
    }

    def test(page):
        deposit = page.locator(f'tr[data-review-line="{lines["txn_TEST_1"]}"]')
        deposit.wait_for()
        deposit.get_by_role("button", name="2 images for the line of").click()
        modal = page.locator("#modal")
        modal.locator(".check-image img").nth(1).wait_for()
        assert modal.locator(".check-image").count() == 2
        assert modal.locator(".check-image img").count() == 2
        drawn = modal.locator(".check-image img").first.evaluate(
            "i => i.complete && i.naturalWidth"
        )
        assert drawn == 1
        modal.get_by_role("button", name="Close").first.click()
        written = page.locator(f'tr[data-review-line="{lines["txn_TEST_2"]}"]')
        written.get_by_role("button", name="Check image for the line of").click()
        modal.locator(".check-image img").wait_for()
        said = modal.inner_text()
        assert "The bank says" in said and "Example Supplier" in said
        assert "Read from the image" in said and "Example Supply Co" in said
        modal.get_by_role("button", name="Close").first.click()
        # the one matched to no line is listed, and opens
        page.get_by_role(
            "button", name="Show check images not matched to a line (1)"
        ).click()
        loose = page.locator("#unmatched-images tr[data-image]")
        assert loose.count() == 1 and "1004" in loose.inner_text()
        loose.get_by_role("button", name="View the check image").click()
        modal.locator(".check-image img").wait_for()
        modal.get_by_role("button", name="Close").first.click()
        # the Statements list: date, View, Download
        page.get_by_role("button", name="Statements…").click()
        item = modal.locator("tr[data-statement]")
        assert item.count() == 1
        view = item.get_by_role("link", name="View the statement of")
        assert view.get_attribute("data-preview-file") == "application/pdf"
        assert item.get_by_role("link", name="Download the statement of").count() == 1
        view.click()
        panel = page.locator("aside.file-preview")
        panel.wait_for()
        assert panel.locator("strong").inner_text().startswith("Statement of")

        panel.get_by_role("button", name="Close").click()
        modal.get_by_role("button", name="Close").first.click()
        # Reconcile offers the statement of its period
        page.get_by_role("button", name="Reconciliations…").click()
        modal.get_by_role("button", name="Continue").click()
        offered = page.get_by_role("link", name="View statement: statement of")
        offered.wait_for()
        offered.click()
        panel.wait_for()
        assert panel.locator("strong").inner_text().startswith("Statement of")

    r = client.post(
        "/api/banking/reconciliations",
        json={
            "account_id": bank.account_id,
            "statement_date": "2026-09-01",
            "statement_balance": "0.00",
        },
    )
    assert r.status_code in (200, 201), r.text
    _browse(client, f"#/banking/{bank.account_id}", test)


def test_a_sync_goes_on_until_every_file_is_in(client, bank, fake, monkeypatch):
    from app.services import bank_feed_documents as documents

    monkeypatch.setattr(documents, "PER_REQUEST", 2)
    _two_connections(client, bank, fake)
    link(client, {DOCUMENTS: bank.id})
    fake.answers["GET", STATEMENTS] = listed(statement())
    fake.answers["GET", statement_file()] = the_file(PDF_BYTES, "application/pdf")
    checks(fake, *[check(n) for n in range(1, 6)], data=PNG)

    def test(page):
        card = page.locator("#bank-feed-ledgersync")
        card.wait_for()
        # the statements-and-images account is on the card, read as text
        assert "Statements and check images for" in card.inner_text()
        page.locator("#ledgersync-since").fill("2026-08-01")
        card.get_by_role("button", name="Sync LedgerSync").click()
        page.wait_for_function(
            "() => document.body.innerText.includes('1 statement and 5 check images kept')"
        )
        assert "more on the next sync" not in page.locator("body").inner_text()

    _browse(client, "#/banking", test)
    assert len(fake.made("POST", "/v3/client-token")) == 1
    for n in range(1, 6):
        assert (
            len(
                fake.made(
                    "GET", f"/v3/accounts/{DOCUMENTS}/checks/chk_FDE_{n}/download"
                )
            )
            == 1
        )
    assert client.post("/api/ledgersync/documents/fetch").json()["remaining"] == 0
