"""LedgerSync feed: the bank's statement PDFs and its images of checks and
deposits. Which bank account they belong to is a person's choice; each file
is brought once, kept encrypted, matched to a line only as LedgerSync matched
it, and read by signed-in people only. No call leaves the test."""

import hashlib
import json
import logging
import secrets
from datetime import date
from decimal import Decimal

import httpx
import pytest
from cryptography.fernet import Fernet, MultiFernet
from fastapi.testclient import TestClient

from app.main import BANK_DOCUMENTS_TOKEN_REFUSAL, app
from app.models.audit import AuditLog
from app.models.bank_feed_documents import BankFeedCheckImage, BankFeedStatement
from app.models.banking import BankTransaction
from app.models.stored_files import KIND_BANK_STATEMENT, KIND_CHECK_IMAGE, StoredFile
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY, User
from app.services import auth as auth_service
from app.services import bank_feed_documents as documents
from app.services import crypto
from app.services import ledgersync_service as ledgersync
from tests import made_up, test_ledgersync
from tests.test_ledgersync import (
    ACCOUNT,
    ACCOUNTS,
    BANK,
    CARD,
    CARD_TRANSACTIONS,
    CHECKS,
    DOCUMENTS,
    DOCUMENTS_BANK,
    JPEG_BYTES,
    PDF_BYTES,
    PNG_BYTES,
    SINCE,
    STATEMENTS,
    TOKEN,
    TRANSACTIONS,
    account,
    another_bank,
    card_account,
    card_transaction,
    check,
    check_file,
    connect,
    documents_account,
    page,
    refusal,
    statement,
    statement_file,
    stored,
    the_file,
    transaction,
)

fake = test_ledgersync.fake
bank = test_ledgersync.bank
card = test_ledgersync.card

PRAIRIE = {"institution": {"name": "Prairie Bank"}, "status": "active"}


@pytest.fixture
def both(client, bank, fake):
    """One bank shared twice, as LedgerSync has it: a connection that brings
    transactions, mapped, and one that brings statements and images, which
    the person has chosen the same bank account for."""
    fake.answers["GET", ACCOUNTS] = page(account(), documents_account())
    fake.answers["GET", BANK] = {"id": "con_TEST_1", **PRAIRIE}
    fake.answers["GET", DOCUMENTS_BANK] = {"id": "con_FDE_1", **PRAIRIE}
    fake.answers["GET", STATEMENTS] = page(statement())
    fake.answers["GET", statement_file()] = the_file(PDF_BYTES, "application/pdf")
    fake.answers["GET", CHECKS] = page()
    connect(client)
    r = client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    assert r.status_code == 200, r.text
    link(client, {DOCUMENTS: bank.id})
    return bank


def link(client, mapping, status=200):
    r = client.post("/api/ledgersync/documents/link", json={"mapping": mapping})
    assert r.status_code == status, r.text
    return r.json()


def sync(client):
    r = client.post("/api/ledgersync/sync", json=SINCE)
    assert r.status_code == 200, r.text
    return r.json()


def checks(fake, *rows, data=PNG_BYTES, kind="image/png"):
    fake.answers["GET", CHECKS] = page(*rows)
    for row in rows:
        path = f"/v3/accounts/{DOCUMENTS}/checks/{row['id']}/download"
        fake.answers["GET", path] = the_file(data, kind)


def register(client, bank):
    r = client.get(f"/api/ledgersync/documents/register?account_id={bank.account_id}")
    assert r.status_code == 200, r.text
    return r.json()


def images(client, bank):
    return register(client, bank)


def statements(client, bank, near=""):
    if not near:
        return register(client, bank)["statements"]
    r = client.get(
        "/api/ledgersync/documents/statements"
        f"?account_id={bank.account_id}&near={near}"
    )
    assert r.status_code == 200, r.text
    return r.json()["statements"]


def sign_in_as(client, db_session, role):
    word = made_up.password()
    db_session.add(
        User(
            username=f"a-{role}",
            display_name=role,
            password_hash=auth_service.hash_password(word),
            role=role,
            is_active=True,
        )
    )
    db_session.commit()
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"username": f"a-{role}", "password": word})
    assert r.status_code == 200, r.text


# ---- which bank account ----------------------------------------------------


def test_the_same_bank_and_last_four_is_offered_and_never_applied(client, bank, fake):
    fake.answers["GET", ACCOUNTS] = page(account(), documents_account())
    fake.answers["GET", BANK] = {"id": "con_TEST_1", **PRAIRIE}
    fake.answers["GET", DOCUMENTS_BANK] = {"id": "con_FDE_1", **PRAIRIE}
    listed = {a["id"]: a for a in connect(client)["accounts"]}
    assert listed[DOCUMENTS]["documents"] and not listed[DOCUMENTS]["importable"]
    assert not listed[ACCOUNT]["documents"]
    # nothing to suggest until the account that imports has a bank account
    status = client.get("/api/ledgersync/status").json()
    assert status["document_suggestions"] == {} and status["document_map"] == {}
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    status = client.get("/api/ledgersync/status").json()
    assert status["document_suggestions"] == {DOCUMENTS: bank.id}
    assert status["document_map"] == {}
    # a sync before the person chooses asks nothing of that account
    sync(client)
    assert not fake.made("GET", STATEMENTS) and not fake.made("GET", CHECKS)
    assert link(client, {DOCUMENTS: bank.id}) == {"document_map": {DOCUMENTS: bank.id}}
    status = client.get("/api/ledgersync/status").json()
    assert status["document_map"] == {DOCUMENTS: bank.id}
    assert status["document_suggestions"] == {}


def _named(name):
    return {"institution": {"name": name}, "status": "active"}


# As LedgerSync names a statements and images connection: the bank's name with
# an ending that varies, at some banks with other words than the transactions
# connection has, and every account on it of the type "other".
@pytest.mark.parametrize(
    "imports, files",
    [
        ("Prairie Bank", "Prairie Bank (Statements & Images)"),
        ("Prairie Bank", "Prairie Bank (Statements)"),
        ("Prairie Bank", "prairie bank (Images)"),
        ("Prairie Bank", "Prairie Bank Personal/Business (Images)"),
        ("Prairie", "Prairie Bank, N.A. (Statements & Images)"),
        ("Prairie Savings Bank", "First Prairie (Statements)"),
        ("U.S. Bank", "US Bank (Statements & Images)"),
        ("National Bank", "National Bank (Images)"),
    ],
)
def test_the_suggestion_reads_the_names_and_type_as_ledgersync_sends_them(
    client, bank, fake, imports, files
):
    fake.answers["GET", ACCOUNTS] = page(account(), documents_account(type="other"))
    fake.answers["GET", BANK] = {"id": "con_TEST_1", **_named(imports)}
    fake.answers["GET", DOCUMENTS_BANK] = {"id": "con_FDE_1", **_named(files)}
    connect(client)
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    status = client.get("/api/ledgersync/status").json()
    assert status["document_suggestions"] == {DOCUMENTS: bank.id}
    assert status["document_map"] == {}  # offered, and never applied


@pytest.mark.parametrize(
    "imports, files, changes",
    [
        # other last four digits, or none
        ("Prairie Bank", "Prairie Bank (Statements & Images)", {"mask": "0002"}),
        ("Prairie Bank", "Prairie Bank (Statements & Images)", {"mask": ""}),
        # another bank: words any bank's name has are not a match
        ("Prairie Bank", "Another Bank (Statements & Images)", {}),
        ("Prairie National Bank", "Federal Savings Bank (Images)", {}),
        ("Bank of Prairie", "Bank of the Plains (Statements)", {}),
        # a connection LedgerSync names no bank for
        ("Prairie Bank", "", {}),
        ("Prairie Bank", "(Statements & Images)", {}),
    ],
)
def test_nothing_is_offered_for_other_digits_or_another_bank(
    client, bank, fake, imports, files, changes
):
    fake.answers["GET", ACCOUNTS] = page(
        account(), documents_account(type="other", **changes)
    )
    fake.answers["GET", BANK] = {"id": "con_TEST_1", **_named(imports)}
    fake.answers["GET", DOCUMENTS_BANK] = {"id": "con_FDE_1", **_named(files)}
    connect(client)
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    status = client.get("/api/ledgersync/status").json()
    assert status["document_suggestions"] == {}


def test_two_bank_accounts_with_the_same_digits_are_not_guessed_between(
    client, db_session, bank, fake
):
    second = "acc_TEST_second"
    fake.answers["GET", ACCOUNTS] = page(
        account(),
        account(id=second, name="Prairie Savings", type="savings"),
        documents_account(type="other"),
    )
    fake.answers["GET", BANK] = {"id": "con_TEST_1", **PRAIRIE}
    fake.answers["GET", DOCUMENTS_BANK] = {
        "id": "con_FDE_1",
        **_named("Prairie Bank (Statements & Images)"),
    }
    connect(client)
    other = another_bank(db_session, "Savings")
    r = client.post(
        "/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id, second: other.id}}
    )
    assert r.status_code == 200, r.text
    status = client.get("/api/ledgersync/status").json()
    assert status["document_suggestions"] == {}


def test_what_can_be_chosen(client, db_session, bank, fake):
    fake.answers["GET", ACCOUNTS] = page(account(), documents_account())
    connect(client)
    card = another_bank(db_session, "Card", kind="credit_card")
    # an account that brings transactions has "Imports into" instead
    assert "brings transactions" in link(client, {ACCOUNT: bank.id}, 400)["detail"]
    link(client, {"acc_unknown": bank.id}, 400)
    link(client, {DOCUMENTS: card.id}, 400)
    link(client, {DOCUMENTS: 999999}, 400)
    # a statements-and-images account still cannot be mapped for transactions
    r = client.post("/api/ledgersync/map", json={"mapping": {DOCUMENTS: bank.id}})
    assert r.status_code == 400
    # a bank account in the chart is chosen as the mapping takes one
    r = client.post(
        "/api/ledgersync/documents/link",
        json={"ledger_mapping": {DOCUMENTS: bank.account_id}},
    )
    assert r.json() == {"document_map": {DOCUMENTS: bank.id}}
    assert link(client, {}) == {"document_map": {}}


def test_choosing_is_an_administrators(client, db_session, bank, fake):
    fake.answers["GET", ACCOUNTS] = page(account(), documents_account())
    connect(client)
    sign_in_as(client, db_session, ROLE_BOOKKEEPER)
    link(client, {DOCUMENTS: bank.id}, 403)


# ---- bringing the files ----------------------------------------------------


def test_each_file_is_brought_once_and_kept_encrypted(client, db_session, both, fake):
    checks(fake, check(1), check(2))
    body = sync(client)
    assert body["imported"] == 1
    brought = body["documents"]
    assert (brought["statements_kept"], brought["images_kept"]) == (1, 2)
    assert brought["remaining"] == 0 and brought["messages"] == []
    assert brought["summary"] == "1 statement and 2 check images kept"
    again = sync(client)["documents"]
    assert (again["statements_kept"], again["images_kept"]) == (0, 0)
    assert again["summary"] == ""
    for path in (statement_file(), check_file(1), check_file(2)):
        assert len(fake.made("GET", path)) == 1, path
    # in the company's own database, and not as they came
    files = db_session.query(StoredFile).filter(
        StoredFile.kind.in_([KIND_BANK_STATEMENT, KIND_CHECK_IMAGE])
    )
    assert files.count() == 3
    for row in files:
        assert row.data.startswith(b"fernet:v1:")
        assert PDF_BYTES not in row.data and PNG_BYTES not in row.data
        assert row.original_name in ("bank-statement.pdf", "check-image.png")
    kept = db_session.query(BankFeedStatement).one()
    assert kept.bank_account_id == both.id and kept.size == len(PDF_BYTES)
    assert documents._file(db_session, kept, KIND_BANK_STATEMENT) == PDF_BYTES


def test_the_address_is_made_from_the_id_and_not_the_one_sent(client, both, fake):
    elsewhere = "https://files.example/a/../../v3/client-token"
    fake.answers["GET", STATEMENTS] = page(statement(download_url=elsewhere))
    assert sync(client)["documents"]["statements_kept"] == 1
    (asked,) = fake.made("GET", statement_file())
    assert asked.headers["Authorization"] == f"Bearer {TOKEN}"


@pytest.mark.parametrize(
    "sent, kind, why",
    [
        (b"<html><script>alert(1)</script></html>", "application/pdf", "not a PDF"),
        (PNG_BYTES, "application/pdf", "not a PDF"),
        (b"", "application/pdf", "not a PDF"),
    ],
    # named: the files are made anew in each test process
    ids=["a page", "an image", "nothing"],
)
def test_a_statement_that_is_not_a_pdf_is_refused_and_said(
    client, db_session, both, fake, sent, kind, why
):
    fake.answers["GET", statement_file()] = the_file(sent, kind)
    brought = sync(client)["documents"]
    assert brought["statements_kept"] == 0 and brought["refused"] == 1
    (said,) = brought["messages"]
    assert why in said and "2026-08-31" in said
    assert db_session.query(StoredFile).count() == 0
    assert statements(client, both) == []
    # said once, and not asked for (and paid for) at every sync after
    assert sync(client)["documents"]["messages"] == []
    assert len(fake.made("GET", statement_file())) == 1


@pytest.mark.parametrize(
    "sent, kind",
    [
        (PDF_BYTES, "image/png"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/png"),
        (b"RIFF\x00\x00\x00\x00WEBP", "image/jpeg"),
    ],
    ids=["a PDF", "an SVG", "a WebP"],
)
def test_an_image_that_is_not_one_of_the_four_kinds_is_refused(
    client, db_session, both, fake, sent, kind
):
    checks(fake, check(1), data=sent, kind=kind)
    brought = sync(client)["documents"]
    assert brought["images_kept"] == 0 and brought["refused"] == 1
    assert "not a PNG, JPEG, GIF or TIFF image" in brought["messages"][0]
    assert db_session.query(StoredFile).filter_by(kind=KIND_CHECK_IMAGE).count() == 0


def test_the_kind_is_the_bytes_own_whatever_it_is_called(client, both, fake):
    checks(fake, check(1), data=JPEG_BYTES, kind="text/html")
    sync(client)
    (shown,) = images(client, both)["unmatched"]
    assert shown["content_type"] == "image/jpeg"
    r = client.get(f"/api/ledgersync/documents/images/{shown['id']}/file")
    assert r.headers["content-type"] == "image/jpeg" and r.content == JPEG_BYTES


def test_a_file_past_the_size_kept_is_refused(
    client, db_session, both, fake, monkeypatch
):
    monkeypatch.setattr(ledgersync, "STATEMENT_MAX_BYTES", len(PDF_BYTES) - 1)
    monkeypatch.setattr(ledgersync, "IMAGE_MAX_BYTES", len(PNG_BYTES) - 1)
    checks(fake, check(1))
    brought = sync(client)["documents"]
    assert brought["refused"] == 2 and brought["remaining"] == 0
    assert all("larger than" in m for m in brought["messages"])
    assert db_session.query(StoredFile).count() == 0


def test_a_long_sync_says_how_many_are_still_to_come(client, both, fake, monkeypatch):
    monkeypatch.setattr(documents, "PER_REQUEST", 3)
    checks(fake, *[check(n) for n in range(1, 8)])
    first = sync(client)["documents"]
    assert (first["statements_kept"], first["images_kept"]) == (1, 2)
    assert first["remaining"] == 5
    assert first["summary"] == (
        "1 statement and 2 check images kept, 5 more on the next sync"
    )
    # the page asks for the rest, a few at a time, without listing again
    listed = len(fake.made("GET", CHECKS))
    more = client.post("/api/ledgersync/documents/fetch").json()
    assert (more["images_kept"], more["remaining"]) == (3, 2)
    last = client.post("/api/ledgersync/documents/fetch").json()
    assert (last["images_kept"], last["remaining"]) == (2, 0)
    assert last["summary"] == "2 check images kept"
    assert len(fake.made("GET", CHECKS)) == listed
    assert len(images(client, both)["unmatched"]) == 7
    for n in range(1, 8):
        assert len(fake.made("GET", check_file(n))) == 1


def test_a_failed_download_loses_no_transaction_and_keeps_the_token(
    client, db_session, both, fake
):
    checks(fake, check(1), check(2))
    fake.answers["GET", check_file(2)] = httpx.ReadTimeout("no answer")
    body = sync(client)
    assert body["imported"] == 1
    assert db_session.query(BankTransaction).count() == 1
    brought = body["documents"]
    assert brought["statements_kept"] == 1 and brought["remaining"] >= 1
    assert "Could not reach LedgerSync" in brought["messages"][0]
    assert stored(db_session) == TOKEN
    # the one that failed is brought by the next sync; the others are not again
    fake.answers["GET", check_file(2)] = the_file(PNG_BYTES, "image/png")
    assert sync(client)["documents"]["remaining"] == 0
    assert len(fake.made("GET", statement_file())) == 1
    assert len(images(client, both)["unmatched"]) == 2


def test_one_file_gone_at_ledgersync_does_not_stop_the_rest(client, both, fake):
    checks(fake, check(1), check(2))
    fake.answers["GET", check_file(2)] = refusal(404, "not_found", "No such check.")
    brought = sync(client)["documents"]
    assert (brought["statements_kept"], brought["images_kept"]) == (1, 1)
    assert "LedgerSync no longer has it" in brought["messages"][0]


@pytest.mark.parametrize(
    "status, code, sentence",
    [
        (401, "revoked_api_key", "This key was removed by the account owner."),
        (403, "access_not_active", "Your subscription has lapsed. Renew it."),
    ],
)
@pytest.mark.parametrize("where", ["list", "file"])
def test_ledgersyncs_own_refusal_is_passed_on(
    client, db_session, both, fake, status, code, sentence, where
):
    path = STATEMENTS if where == "list" else statement_file()
    fake.answers["GET", path] = refusal(status, code, sentence)
    body = sync(client)
    assert body["imported"] == 1
    assert body["documents"]["messages"] == [sentence]
    assert body["documents"]["statements_kept"] == 0
    assert stored(db_session) == TOKEN


def test_a_request_limit_on_a_file_is_waited_out_once(client, both, fake):
    answers = iter(
        [
            httpx.Response(429, headers={"Retry-After": "2"}),
            the_file(PDF_BYTES, "application/pdf"),
        ]
    )
    fake.answers["GET", statement_file()] = lambda request: next(answers)
    assert sync(client)["documents"]["statements_kept"] == 1
    assert 2 in fake.waits


def test_an_account_that_imports_brings_its_own_statements(client, bank, fake):
    """A bank whose feed lists statements beside its transactions."""
    own = f"/v3/accounts/{ACCOUNT}/statements"
    fake.answers["GET", own] = page(
        statement(7, account_id=ACCOUNT, id="stmt_TEST_7", source="TEST")
    )
    fake.answers["GET", "/v3/statements/stmt_TEST_7/download"] = the_file(
        PDF_BYTES, "application/pdf"
    )
    test_ledgersync.connect_and_map(client, bank)
    assert sync(client)["documents"]["statements_kept"] == 1
    # and is not asked for images: only the statements-and-images source has them
    assert not fake.made("GET", f"/v3/accounts/{ACCOUNT}/checks")
    assert [s["statement_date"] for s in statements(client, bank)] == ["2026-08-31"]


def test_a_credit_card_brings_its_statements_to_its_own_register(
    client, db_session, bank, card, fake
):
    """A card's statements come on the card's own account, as a bank
    account's do, and are kept with the card account in the books: its
    register lists them and its reconciliation is offered the one of its
    period. A card has no check images, and none are asked for. No token
    reads them, as with a bank account's."""
    own = f"/v3/accounts/{CARD}/statements"
    fake.answers["GET", ACCOUNTS] = page(account(), card_account())
    fake.answers["GET", CARD_TRANSACTIONS] = page(card_transaction(1, -74.53))
    fake.answers["GET", own] = page(
        statement(8, account_id=CARD, id="stmt_CARD_8", source="MX")
    )
    fake.answers["GET", "/v3/statements/stmt_CARD_8/download"] = the_file(
        PDF_BYTES, "application/pdf"
    )
    test_ledgersync.connect_and_map(client, bank, {ACCOUNT: bank.id, CARD: card.id})
    assert sync(client)["documents"]["statements_kept"] == 1
    assert not fake.made("GET", f"/v3/accounts/{CARD}/checks")
    (shown,) = statements(client, card)
    assert shown["statement_date"] == "2026-08-31"
    assert statements(client, bank) == []  # the card's, and not the bank account's
    assert [s["id"] for s in statements(client, card, "2026-09-02")] == [shown["id"]]
    address = f"/api/ledgersync/documents/statements/{shown['id']}/file"
    assert client.get(address).content == PDF_BYTES
    token = _bearer(client)
    for path in (
        f"/api/ledgersync/documents/register?account_id={card.account_id}",
        address,
    ):
        r = token.get(path)
        assert r.status_code == 403, path
        assert r.json() == {"detail": BANK_DOCUMENTS_TOKEN_REFUSAL}


def test_a_card_is_never_suggested_for_a_banks_statements_and_images(
    client, bank, card, fake
):
    """A statements-and-images account is chosen for a bank account only, so
    a card at the same bank ending in the same digits is not offered, and is
    refused when sent."""
    fake.answers["GET", ACCOUNTS] = page(
        card_account(mask="0001", connection_id="con_TEST_1"), documents_account()
    )
    fake.answers["GET", BANK] = {"id": "con_TEST_1", **PRAIRIE}
    fake.answers["GET", DOCUMENTS_BANK] = {"id": "con_FDE_1", **PRAIRIE}
    connect(client)
    r = client.post("/api/ledgersync/map", json={"mapping": {CARD: card.id}})
    assert r.status_code == 200, r.text
    status = client.get("/api/ledgersync/status").json()
    assert status["document_suggestions"] == {}
    link(client, {DOCUMENTS: card.id}, 400)
    link(client, {CARD: card.id}, 400)


def test_only_statements_and_images_can_be_all_that_is_brought(client, bank, fake):
    fake.answers["GET", ACCOUNTS] = page(documents_account())
    fake.answers["GET", STATEMENTS] = page(statement())
    fake.answers["GET", statement_file()] = the_file(PDF_BYTES, "application/pdf")
    connect(client)
    r = client.post("/api/ledgersync/sync", json=SINCE)
    assert r.status_code == 400
    link(client, {DOCUMENTS: bank.id})
    body = sync(client)
    assert body["imported"] == 0 and body["documents"]["statements_kept"] == 1


def test_a_copy_this_install_cannot_decrypt_is_brought_again(
    client, db_session, both, fake
):
    """A backup restored on a machine without the key: the rows and the
    bytes are there, and nobody can read them."""
    sync(client)
    (shown,) = statements(client, both)
    row = db_session.query(BankFeedStatement).one()
    file = db_session.get(StoredFile, row.stored_file_id)
    first_file = file.id
    elsewhere = Fernet(Fernet.generate_key())
    file.data = crypto.CIPHERTEXT_BYTES_PREFIX + elsewhere.encrypt(PDF_BYTES)
    row.sealed_sha256 = crypto.CIPHERTEXT_PREFIX + elsewhere.encrypt(b"0" * 64).decode(
        "ascii"
    )
    db_session.commit()
    # not shown as kept, and not served
    assert statements(client, both) == []
    r = client.get(f"/api/ledgersync/documents/statements/{shown['id']}/file")
    assert r.status_code == 404 and "encryption key" in r.json()["detail"]
    assert sync(client)["documents"]["statements_kept"] == 1
    assert len(fake.made("GET", statement_file())) == 2
    db_session.expire_all()
    row = db_session.query(BankFeedStatement).one()
    assert row.stored_file_id != first_file
    # the copy nobody could read went with its bytes
    assert db_session.get(StoredFile, first_file) is None
    r = client.get(f"/api/ledgersync/documents/statements/{shown['id']}/file")
    assert r.status_code == 200 and r.content == PDF_BYTES


def test_a_copy_whose_bytes_were_changed_is_not_served(client, db_session, both):
    sync(client)
    (shown,) = statements(client, both)
    row = db_session.query(BankFeedStatement).one()
    file = db_session.get(StoredFile, row.stored_file_id)
    file.data = crypto.encrypt_bytes(b"%PDF-1.7 another file")
    db_session.commit()
    r = client.get(f"/api/ledgersync/documents/statements/{shown['id']}/file")
    assert r.status_code == 404


# ---- statements ------------------------------------------------------------


def test_statements_are_listed_by_their_date_not_their_id(client, both, fake):
    """LedgerSync orders by id as text: stmt_FDE_99 comes before stmt_FDE_100."""
    rows = [
        statement(99, "2026-05-31"),
        statement(9, "2026-07-31"),
        statement(100, "2026-06-30"),
        statement(10, "2026-08-31"),
    ]
    fake.answers["GET", STATEMENTS] = page(*rows)
    for row in rows:
        path = f"/v3/statements/{row['id']}/download"
        fake.answers["GET", path] = the_file(PDF_BYTES, "application/pdf")
    assert sync(client)["documents"]["statements_kept"] == 4
    assert [s["statement_date"] for s in statements(client, both)] == [
        "2026-08-31",
        "2026-07-31",
        "2026-06-30",
        "2026-05-31",
    ]
    # the newest were brought first
    asked = [
        r.url.path for r in fake.requests if r.url.path.startswith("/v3/statements/")
    ]
    assert asked == [statement_file(n) for n in (10, 9, 100, 99)]


def test_a_statement_listed_with_no_file_is_not_waited_for(client, both, fake):
    fake.answers["GET", STATEMENTS] = page(statement(download_url=None))
    brought = sync(client)["documents"]
    assert brought["statements_kept"] == 0 and brought["remaining"] == 0


def test_reconcile_is_offered_the_statement_of_its_period(client, both, fake):
    rows = [statement(1, "2026-07-31"), statement(2, "2026-08-31")]
    fake.answers["GET", STATEMENTS] = page(*rows)
    for n in (1, 2):
        fake.answers["GET", statement_file(n)] = the_file(PDF_BYTES, "application/pdf")
    sync(client)
    for near, found in (
        ("2026-08-31", ["2026-08-31"]),
        ("2026-09-02", ["2026-08-31"]),
        ("2026-08-01", ["2026-07-31"]),
        ("2026-08-15", []),
    ):
        assert [s["statement_date"] for s in statements(client, both, near)] == found


def test_a_statement_is_served_as_a_download_that_is_never_a_page(client, both):
    sync(client)
    (shown,) = statements(client, both)
    r = client.get(f"/api/ledgersync/documents/statements/{shown['id']}/file")
    assert r.status_code == 200 and r.content == PDF_BYTES
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in r.headers["content-security-policy"]
    assert r.headers["content-disposition"].startswith(
        'attachment; filename="statement-2026-08-31.pdf"'
    )
    assert (
        client.get("/api/ledgersync/documents/statements/999/file").status_code == 404
    )
    # a statement's id is not an image's
    r = client.get(f"/api/ledgersync/documents/images/{shown['id']}/file")
    assert r.status_code == 404


def test_a_served_file_says_its_own_type_and_is_not_to_be_guessed_at(
    client, db_session, both
):
    """The answer as the function builds it, before the app's own headers
    are added to every answer: it says not to guess the type, and the type
    is the one read off the bytes, whatever the row was told."""
    sync(client)
    row = db_session.query(BankFeedStatement).one()
    row.content_type = "text/html"
    db_session.commit()
    answer = documents.file_response(db_session, row, KIND_BANK_STATEMENT, "statement")
    assert answer.headers["x-content-type-options"] == "nosniff"
    assert answer.headers["cache-control"] == "no-store"
    assert answer.headers["content-type"] == "application/pdf"
    r = client.get(f"/api/ledgersync/documents/statements/{row.id}/file")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"


# ---- images and the lines they belong to -----------------------------------


def test_an_image_is_on_the_line_ledgersync_matched_it_to(
    client, db_session, both, fake
):
    fake.answers["GET", TRANSACTIONS] = page(
        transaction(id="txn_TEST_1", amount=-424.87),
        transaction(id="txn_TEST_2", amount=-10.00, date="2026-08-11"),
    )
    checks(
        fake,
        check(
            1,
            transaction_id="txn_TEST_1",
            ocr={
                "pay_to": "Example Supply Co",
                "amount": 424.87,
                "check_number": "1001",
                "bank_name": "Prairie Bank",
                "check_date": "2026-08-08",
            },
        ),
        check(2),
    )
    sync(client)
    lines = {
        t.import_id.rsplit(":", 1)[-1]: t.id for t in db_session.query(BankTransaction)
    }
    shown = images(client, both)
    (on_line,) = shown["lines"][str(lines["txn_TEST_1"])]
    assert str(lines["txn_TEST_2"]) not in shown["lines"]
    # the bank's own fields, and what was read off the image, kept apart
    assert (on_line["payee"], on_line["check_number"]) == ("Example Supplier", "1001")
    assert on_line["amount"] == "-424.87"
    assert on_line["read_from_image"] == {
        "payee": "Example Supply Co",
        "amount": "424.87",
        "check_number": "1001",
        "bank_name": "Prairie Bank",
        "check_date": "2026-08-08",
    }
    # the one matched to nothing is not hidden
    (loose,) = shown["unmatched"]
    assert loose["check_number"] == "1002"
    assert loose["read_from_image"]["payee"] == ""
    # no match is made here: same amount, same day, and still unmatched
    assert (
        db_session.query(BankFeedCheckImage)
        .filter_by(external_id="chk_FDE_2")
        .one()
        .bank_transaction_id
        is None
    )


def test_a_later_sync_follows_ledgersyncs_new_match(client, db_session, both, fake):
    fake.answers["GET", TRANSACTIONS] = page(
        transaction(id="txn_TEST_1"), transaction(id="txn_TEST_2", date="2026-08-11")
    )
    checks(fake, check(1, transaction_id="txn_TEST_1"))
    sync(client)
    lines = {
        t.import_id.rsplit(":", 1)[-1]: str(t.id)
        for t in db_session.query(BankTransaction)
    }
    assert list(images(client, both)["lines"]) == [lines["txn_TEST_1"]]
    # matched again there, to another transaction
    fake.answers["GET", CHECKS] = page(check(1, transaction_id="txn_TEST_2"))
    sync(client)
    assert list(images(client, both)["lines"]) == [lines["txn_TEST_2"]]
    # and then to none
    fake.answers["GET", CHECKS] = page(check(1, transaction_id=None))
    sync(client)
    shown = images(client, both)
    assert shown["lines"] == {} and len(shown["unmatched"]) == 1
    # the image itself was brought once through all of it
    assert len(fake.made("GET", check_file(1))) == 1


def test_a_deposit_shows_every_image_of_it(client, db_session, both, fake):
    fake.answers["GET", TRANSACTIONS] = page(transaction(amount=900.00))
    checks(
        fake,
        *[
            check(n, amount=300.00, check_number=None, transaction_id="txn_TEST_1")
            for n in (1, 2, 3)
        ],
    )
    sync(client)
    (line,) = db_session.query(BankTransaction).all()
    shown = images(client, both)
    assert len(shown["lines"][str(line.id)]) == 3 and shown["unmatched"] == []
    for image in shown["lines"][str(line.id)]:
        r = client.get(f"/api/ledgersync/documents/images/{image['id']}/file")
        assert r.status_code == 200 and r.content == PNG_BYTES
        assert r.headers["cache-control"] == "no-store"
        assert r.headers["content-type"] == "image/png"


def test_a_line_added_to_the_books_shows_its_image_on_the_entry(
    client, db_session, both, fake, seed_accounts
):
    checks(fake, check(1, transaction_id="txn_TEST_1"))
    sync(client)
    (line,) = db_session.query(BankTransaction).all()
    r = client.post(
        f"/api/banking/transactions/{line.id}/add",
        json={"category_account_id": seed_accounts["4000"].id},
    )
    assert r.status_code == 200, r.text
    db_session.expire_all()
    entry = db_session.get(BankTransaction, line.id).transaction_id
    assert entry
    assert len(images(client, both)["entries"][str(entry)]) == 1


def test_an_image_whose_line_was_deleted_is_on_no_other_line(
    client, db_session, both, fake
):
    """A line's id can be given to another line (SQLite reuses the last
    one): the image follows the transaction, never the id."""
    checks(fake, check(1, transaction_id="txn_TEST_1"))
    sync(client)
    (line,) = db_session.query(BankTransaction).all()
    line.import_id = "ledgersync:acc_TEST_1:txn_ANOTHER"
    db_session.commit()
    shown = images(client, both)
    assert shown["lines"] == {} and len(shown["unmatched"]) == 1


def test_choosing_another_bank_account_moves_what_was_kept(
    client, db_session, both, fake
):
    checks(fake, check(1))
    sync(client)
    other = another_bank(db_session)
    link(client, {DOCUMENTS: other.id})
    assert statements(client, both) == [] and images(client, both)["unmatched"] == []
    assert len(statements(client, other)) == 1
    assert len(images(client, other)["unmatched"]) == 1


# ---- who may see them ------------------------------------------------------


def _bearer(client, role="bookkeeper"):
    r = client.post("/api/tokens", json={"label": f"agent-{role}", "role": role})
    assert r.status_code == 201, r.text
    held = TestClient(app)
    held.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return held


@pytest.mark.parametrize("role", ["bookkeeper", "readonly", "accountant"])
def test_an_api_token_is_refused_the_files_and_the_lists(client, both, fake, role):
    payee = "Private Payee " + secrets.token_hex(4)
    number = "".join(secrets.choice("0123456789") for _ in range(9))
    checks(fake, check(1, pay_to=payee, check_number=number))
    sync(client)
    (shown,) = statements(client, both)
    (image,) = images(client, both)["unmatched"]
    assert (image["payee"], image["check_number"]) == (payee, number)
    token = _bearer(client, role)
    # the token works, and reads what a token may
    assert token.get("/api/banking/overview").status_code == 200
    for path in (
        f"/api/ledgersync/documents/register?account_id={both.account_id}",
        "/api/ledgersync/documents/statements"
        f"?account_id={both.account_id}&near=2026-08-31",
        f"/api/ledgersync/documents/statements/{shown['id']}/file",
        f"/api/ledgersync/documents/images/{image['id']}/file",
    ):
        r = token.get(path)
        assert r.status_code == 403, path
        assert r.json() == {"detail": BANK_DOCUMENTS_TOKEN_REFUSAL}
        assert payee not in r.text and PDF_BYTES not in r.content
    for path in ("/api/ledgersync/documents/fetch", "/api/ledgersync/documents/link"):
        assert token.post(path, json={}).status_code == 403, path
    # nor by another door: nothing a token reads has a payee or a check number
    for path in (
        "/api/ledgersync/status",
        "/api/settings",
        f"/api/banking/transactions?bank_account_id={both.id}",
    ):
        r = token.get(path)
        assert payee not in r.text and number not in r.text, path


@pytest.mark.parametrize("role", [ROLE_BOOKKEEPER, ROLE_READONLY, ROLE_ACCOUNTANT])
def test_every_role_that_reads_the_register_opens_them(
    client, db_session, both, fake, role
):
    checks(fake, check(1))
    sync(client)
    sign_in_as(client, db_session, role)
    assert (
        client.get(
            f"/api/banking/check-register?account_id={both.account_id}"
        ).status_code
        == 200
    )
    (shown,) = statements(client, both)
    (image,) = images(client, both)["unmatched"]
    r = client.get(f"/api/ledgersync/documents/statements/{shown['id']}/file")
    assert r.status_code == 200 and r.content == PDF_BYTES
    r = client.get(f"/api/ledgersync/documents/images/{image['id']}/file")
    assert r.status_code == 200 and r.content == PNG_BYTES


def test_no_sign_in_no_file(client, unauthed_client, both):
    sync(client)
    (shown,) = statements(client, both)
    r = unauthed_client.get(f"/api/ledgersync/documents/statements/{shown['id']}/file")
    assert r.status_code == 401


def test_nothing_of_them_is_in_the_audit_log_or_a_log_line(
    client, db_session, both, fake, caplog
):
    number = "".join(secrets.choice("0123456789") for _ in range(12))
    payee = "Private Payee " + secrets.token_hex(4)
    checks(fake, check(1, pay_to=payee, check_number=number, description=number))
    with caplog.at_level(logging.DEBUG):
        sync(client)
    said = "\n".join(rec.getMessage() + (rec.exc_text or "") for rec in caplog.records)
    assert payee not in said and number not in said
    tables = {t for (t,) in db_session.query(AuditLog.table_name).distinct()}
    assert not tables & {"bank_feed_statements", "bank_feed_check_images"}
    log = json.dumps(
        [
            [r.old_values, r.new_values]
            for r in db_session.query(AuditLog).order_by(AuditLog.id)
        ],
        default=str,
    )
    assert payee not in log and number not in log
    # a stored file's row is logged by its kind and size, never its bytes
    assert "check-image.png" in log
    for path in ("/api/audit?limit=500", "/api/settings"):
        r = client.get(path)
        assert payee not in r.text and number not in r.text, path


def test_disconnect_keeps_the_files_already_kept(client, db_session, both, fake):
    checks(fake, check(1, transaction_id="txn_TEST_1"))
    sync(client)
    (shown,) = statements(client, both)
    assert client.post("/api/ledgersync/disconnect").status_code == 200
    assert not stored(db_session)
    assert client.get("/api/ledgersync/status").json()["document_map"] == {}
    assert db_session.query(BankFeedStatement).count() == 1
    assert db_session.query(BankFeedCheckImage).count() == 1
    assert db_session.query(StoredFile).count() == 2
    assert statements(client, both) == [shown]
    r = client.get(f"/api/ledgersync/documents/statements/{shown['id']}/file")
    assert r.status_code == 200 and r.content == PDF_BYTES
    assert len(images(client, both)["lines"]) == 1
    # with no connection there is nothing to bring
    assert client.post("/api/ledgersync/documents/fetch").status_code == 400


def test_a_rotated_key_rewraps_the_files(client, db_session, both, monkeypatch):
    """Where the settings key is derived from the payroll secret, the tool
    that re-encrypts after a rotation takes these files with it."""
    from app.services import encryption

    sync(client)
    row = db_session.query(BankFeedStatement).one()
    file = db_session.get(StoredFile, row.stored_file_id)
    old, new = Fernet(Fernet.generate_key()), Fernet(Fernet.generate_key())
    file.data = crypto.CIPHERTEXT_BYTES_PREFIX + old.encrypt(PDF_BYTES)
    digest = hashlib.sha256(PDF_BYTES).hexdigest().encode()
    row.sealed_sha256 = crypto.CIPHERTEXT_PREFIX + old.encrypt(digest).decode()
    db_session.commit()
    here = crypto._fernet()._fernets  # the settings' own key, for the rest
    monkeypatch.setattr(crypto, "_cached_fernet", MultiFernet([new, old, *here]))
    monkeypatch.setattr(crypto, "_cached_primary", new)
    monkeypatch.setattr(crypto, "_key_source", "derived")
    summary = encryption.rewrap_all(db_session)
    assert summary["failed"] == 0 and summary["rewrapped"] >= 1
    monkeypatch.setattr(crypto, "_cached_fernet", MultiFernet([new]))
    db_session.expire_all()
    row = db_session.query(BankFeedStatement).one()
    assert documents._file(db_session, row, KIND_BANK_STATEMENT) == PDF_BYTES


def test_amounts_and_dates_that_cannot_be_read_are_left_blank():
    assert ledgersync._money_or_none("12.345") is None
    assert ledgersync._money_or_none(None) is None
    assert ledgersync._money_or_none(Decimal("-1.50")) == Decimal("-1.50")
    assert ledgersync._date_or_none("31/08/2026") is None
    assert ledgersync._date_or_none("2026-08-31") == date(2026, 8, 31)
    assert ledgersync.file_type(b"GIF89a...") == "image/gif"
    assert ledgersync.file_type(b"II*\x00....") == "image/tiff"
    assert ledgersync.file_type(b"<!doctype html>") == ""
