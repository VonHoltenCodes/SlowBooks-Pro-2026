"""LedgerSync feed: the setup-token trade, credential protection, which
accounts import, and the bank-review integration. No call leaves the test:
httpx is given a transport that answers here."""

import json
import logging
import secrets
from datetime import date, timedelta
from decimal import Decimal

import httpx
import pytest

from app import config
from app.models.accounts import Account, AccountType
from app.models.banking import BankAccount, BankTransaction
from app.models.bills import BillPayment
from app.models.settings import Settings
from app.models.transactions import Transaction
from app.services import ledgersync_service as ledgersync
from app.services.settings_service import get_setting_raw, set_setting
from tests.test_bank_import_check_number import two_checks  # noqa: F401  (a fixture)

# made for this run: no token is written in this file
SETUP_TOKEN = secrets.token_urlsafe(24)
TOKEN = secrets.token_urlsafe(24)

ACCOUNT = "acc_TEST_1"
SECOND = "acc_TEST_2"
CONNECTION = "con_TEST_1"
TRADE = "/v3/client-token"
ACCOUNTS = "/v3/accounts"
TRANSACTIONS = f"/v3/accounts/{ACCOUNT}/transactions"
BANK = f"/v3/connections/{CONNECTION}"
SINCE = {"since": "2026-08-01"}


def account(**changes):
    return {
        "id": ACCOUNT,
        "connection_id": CONNECTION,
        "source": "TEST",
        "name": "Prairie Checking",
        "type": "checking",
        "mask": "0001",
        "iso_currency_code": "USD",
        "current_balance": 1000.00,
        **changes,
    }


def transaction(**changes):
    return {
        "id": "txn_TEST_1",
        "account_id": ACCOUNT,
        "amount": 250.00,
        "iso_currency_code": "USD",
        "date": "2026-08-10",
        "description": "ACH CREDIT EXAMPLE CLIENT",
        "merchant_name": "Example Client",
        "payment_meta": {"payment_method": "ACH", "payer": "EXAMPLE CLIENT CO"},
        "check_number": None,
        "pending": False,
        **changes,
    }


def page(*rows, cursor=None):
    return {"data": list(rows), "next_cursor": cursor, "has_more": cursor is not None}


def refusal(status, code="", message="", trace="trace-1"):
    return httpx.Response(
        status,
        json={"error": {"code": code, "message": message, "type": "api_error"}},
        headers={"X-LS-Trace-Id": trace},
    )


class Fake:
    """LedgerSync, as far as the feed sees it: an answer for each method and
    path (a body, a response, an exception to raise, or a function of the
    request), and every request that was made."""

    def __init__(self):
        self.requests = []
        self.answers = {
            ("POST", TRADE): {
                "token": TOKEN,
                "client_id": "cli_test",
                "client_name": "Example Company",
                "created_at": "2026-08-01T00:00:00Z",
            },
            ("DELETE", TRADE): httpx.Response(204),
            ("GET", ACCOUNTS): page(account()),
            ("GET", TRANSACTIONS): page(transaction()),
            ("GET", BANK): {"id": CONNECTION, "status": "active"},
        }

    def __call__(self, request):
        self.requests.append(request)
        assert request.url.scheme == "https"
        assert request.url.host == "api.ledgersyncappv2.com"
        assert "client_id" not in request.url.params
        trade = (request.method, request.url.path) == ("POST", TRADE)
        sent = SETUP_TOKEN if trade else TOKEN
        assert request.headers["Authorization"] == f"Bearer {sent}"
        answer = self.answers[request.method, request.url.path]
        if callable(answer):
            answer = answer(request)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, httpx.Response):
            return httpx.Response(
                answer.status_code, content=answer.content, headers=answer.headers
            )
        return httpx.Response(200, json=answer)

    def made(self, method, path):
        return [r for r in self.requests if (r.method, r.url.path) == (method, path)]


@pytest.fixture
def fake(monkeypatch):
    fake, original = Fake(), httpx.Client

    def make_client(**kwargs):
        assert kwargs["follow_redirects"] is False
        assert kwargs["trust_env"] is False
        return original(transport=httpx.MockTransport(fake), **kwargs)

    monkeypatch.setattr(
        config, "LEDGERSYNC_API_URL", "https://api.ledgersyncappv2.com/v3"
    )
    monkeypatch.setattr(ledgersync.httpx, "Client", make_client)
    return fake


@pytest.fixture
def bank(db_session, seed_accounts):
    bank = BankAccount(name="Prairie", account_id=seed_accounts["1000"].id)
    db_session.add(bank)
    db_session.commit()
    return bank


def another_bank(db_session, name="Savings", kind="bank"):
    ledger = Account(name=name, bank_kind=kind, account_type=AccountType.ASSET)
    db_session.add(ledger)
    db_session.flush()
    feed = BankAccount(name=name, account_id=ledger.id)
    db_session.add(feed)
    db_session.commit()
    return feed


def connect(client):
    r = client.post("/api/ledgersync/connect", json={"setup_token": SETUP_TOKEN})
    assert r.status_code == 200, r.text
    return r.json()


def connect_and_map(client, bank, mapping=None):
    connect(client)
    r = client.post(
        "/api/ledgersync/map", json={"mapping": mapping or {ACCOUNT: bank.id}}
    )
    assert r.status_code == 200, r.text


def stored(db_session):
    db_session.expire_all()
    return get_setting_raw(db_session, "ledgersync_client_token")


# ---- the trade -------------------------------------------------------------


def test_connect_trades_the_setup_token_once_and_forgets_it(client, db_session, fake):
    r = client.post(
        "/api/ledgersync/connect", json={"setup_token": f"  {SETUP_TOKEN}\n"}
    )
    assert r.status_code == 200, r.text
    (trade,) = fake.made("POST", TRADE)
    assert trade.content == b""
    status = client.get("/api/ledgersync/status").json()
    assert status["connected"] and status["client_name"] == "Example Company"
    # nothing imports until an account is mapped
    assert status["account_map"] == {}
    assert status["since"] == date.today().replace(day=1).isoformat()
    values = [row.value or "" for row in db_session.query(Settings)]
    assert not any(SETUP_TOKEN in v for v in values)


def test_the_token_is_encrypted_and_never_shown(client, db_session, fake):
    from app.services.settings_service import get_all_settings, redact_secrets

    connect(client)
    row = db_session.query(Settings).filter_by(key="ledgersync_client_token").one()
    assert row.value.startswith("fernet:") and TOKEN not in row.value
    assert stored(db_session) == TOKEN
    for path in ("/api/settings", "/api/ledgersync/status", "/api/audit"):
        r = client.get(path)
        assert TOKEN not in r.text and SETUP_TOKEN not in r.text, path
    # what an email template or anything else handed the settings is given
    assert TOKEN not in json.dumps(redact_secrets(get_all_settings(db_session)))


def test_a_refused_setup_token_shows_ledgersyncs_sentence(client, db_session, fake):
    sentence = "This setup token was already used. Get a new one."
    fake.answers["POST", TRADE] = refusal(401, "setup_token_used", sentence)
    r = client.post("/api/ledgersync/connect", json={"setup_token": SETUP_TOKEN})
    assert r.status_code == 400 and r.json()["detail"] == sentence
    assert not stored(db_session)
    assert len(fake.requests) == 1


@pytest.mark.parametrize("error", [httpx.ReadTimeout, httpx.ConnectError])
def test_no_answer_to_the_trade_is_not_tried_again(client, db_session, fake, error):
    fake.answers["POST", TRADE] = error("no answer")
    r = client.post("/api/ledgersync/connect", json={"setup_token": SETUP_TOKEN})
    assert r.status_code == 400
    assert "Get a new setup token at LedgerSync" in r.json()["detail"]
    assert len(fake.requests) == 1
    assert not stored(db_session)


@pytest.mark.parametrize("answer", [{"client_id": "cli_test"}, ["x"], {"token": "a b"}])
def test_an_answer_with_no_usable_token_asks_for_a_new_setup_token(
    client, db_session, fake, answer
):
    fake.answers["POST", TRADE] = answer
    r = client.post("/api/ledgersync/connect", json={"setup_token": SETUP_TOKEN})
    assert r.status_code == 400 and "new setup token" in r.json()["detail"]
    assert not stored(db_session)


def test_the_token_is_kept_when_the_accounts_cannot_be_read_yet(
    client, db_session, fake
):
    """The setup token is spent by then: losing what it bought would send
    the person back for another."""
    fake.answers["GET", ACCOUNTS] = refusal(503)
    body = connect(client)
    assert "could not be read yet" in body["warning"]
    assert stored(db_session) == TOKEN
    fake.answers["GET", ACCOUNTS] = page(account())
    r = client.post("/api/ledgersync/refresh")
    assert [a["id"] for a in r.json()["accounts"]] == [ACCOUNT]


def test_connecting_twice_does_not_spend_a_second_setup_token(client, fake):
    connect(client)
    before = len(fake.requests)
    r = client.post("/api/ledgersync/connect", json={"setup_token": SETUP_TOKEN})
    assert r.status_code == 400 and "already connected" in r.json()["detail"]
    assert len(fake.requests) == before


@pytest.mark.parametrize("typed", ["", "   ", "two words", "caf\u00e9"])
def test_what_cannot_be_a_setup_token_is_not_sent(client, fake, typed):
    r = client.post("/api/ledgersync/connect", json={"setup_token": typed})
    assert r.status_code == 400
    assert fake.requests == []


def test_the_api_address_is_a_setting_of_the_install(monkeypatch):
    monkeypatch.setattr(config, "LEDGERSYNC_API_URL", "https://sandbox.example/v3/")
    assert ledgersync._url("accounts") == "https://sandbox.example/v3/accounts"


# ---- accounts and the mapping ----------------------------------------------


def test_every_shared_account_is_listed_and_two_types_import(client, fake):
    kinds = ["checking", "savings", "credit_card", "loan", "investment", "other"]
    first = [account(id=f"acc_{k}", type=k) for k in kinds]
    foreign = account(id="acc_cad", iso_currency_code="CAD", current_balance=None)

    def accounts(request):
        assert request.url.params["limit"] == "500"
        if "cursor" not in request.url.params:
            return httpx.Response(200, json=page(*first, cursor="cur_2"))
        assert request.url.params["cursor"] == "cur_2"
        return httpx.Response(200, json=page(foreign))

    fake.answers["GET", ACCOUNTS] = accounts
    listed = {a["id"]: a for a in connect(client)["accounts"]}
    assert len(listed) == 7
    assert [k for k, a in listed.items() if a["importable"]] == [
        "acc_checking",
        "acc_savings",
    ]
    assert listed["acc_checking"]["balance"] == "1000.00"
    assert listed["acc_checking"]["last_four"] == "0001"
    assert listed["acc_cad"]["balance"] == ""


@pytest.mark.parametrize("changes", [{"type": "loan"}, {"iso_currency_code": "CAD"}])
def test_an_account_this_version_does_not_import_cannot_be_mapped(
    client, bank, fake, changes
):
    fake.answers["GET", ACCOUNTS] = page(account(**changes))
    connect(client)
    r = client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    assert r.status_code == 400
    assert "not imported in this version" in r.json()["detail"]


def test_mapping_refuses_what_it_cannot_import_into(client, db_session, bank, fake):
    fake.answers["GET", ACCOUNTS] = page(account(), account(id=SECOND))
    connect(client)
    card = another_bank(db_session, "Card", kind="credit_card")
    unlinked = BankAccount(name="Unlinked")
    # a second feed record on the same chart account is the same register
    same = BankAccount(name="Same register", account_id=bank.account_id)
    db_session.add_all([unlinked, same])
    db_session.commit()
    for mapping in (
        {"acc_unknown": bank.id},
        {ACCOUNT: unlinked.id},
        {ACCOUNT: card.id},
        {ACCOUNT: 999999},
        {ACCOUNT: bank.id, SECOND: bank.id},
        {ACCOUNT: bank.id, SECOND: same.id},
    ):
        r = client.post("/api/ledgersync/map", json={"mapping": mapping})
        assert r.status_code == 400, mapping
    assert client.get("/api/ledgersync/status").json()["account_map"] == {}


def test_a_chart_account_can_be_chosen_and_an_imported_one_stays_put(
    client, db_session, bank, fake
):
    connect(client)
    r = client.post(
        "/api/ledgersync/map", json={"ledger_mapping": {ACCOUNT: bank.account_id}}
    )
    assert r.json()["account_map"] == {ACCOUNT: bank.id}
    assert client.post("/api/ledgersync/sync", json=SINCE).status_code == 200
    other = another_bank(db_session)
    r = client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: other.id}})
    assert r.status_code == 400 and "original mapping" in r.json()["detail"]


def test_an_underscore_in_an_id_is_not_a_wildcard(client, db_session, bank, fake):
    """acc_TEST_1 has nothing to do with accXTEST_1's imports."""
    connect(client)
    other = another_bank(db_session)
    db_session.add(
        BankTransaction(
            bank_account_id=other.id,
            date=date(2026, 8, 1),
            amount=Decimal("1.00"),
            import_id="ledgersync:accXTEST_1:txn_TEST_1",
        )
    )
    db_session.commit()
    r = client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    assert r.status_code == 200, r.text


def test_a_mapped_account_no_longer_shared_is_kept_and_marked(client, bank, fake):
    connect_and_map(client, bank)
    fake.answers["GET", ACCOUNTS] = page(account(id=SECOND))
    client.post("/api/ledgersync/refresh")
    listed = client.get("/api/ledgersync/status").json()["accounts"]
    assert [(a["id"], a.get("gone", False)) for a in listed] == [
        (SECOND, False),
        (ACCOUNT, True),
    ]
    # unmapped, it goes from the list
    assert client.post("/api/ledgersync/map", json={"mapping": {}}).status_code == 200
    listed = client.get("/api/ledgersync/status").json()["accounts"]
    assert [a["id"] for a in listed] == [SECOND]


# ---- sync ------------------------------------------------------------------


def test_a_transaction_becomes_a_statement_line():
    (row,) = ledgersync.to_import_rows([transaction(amount=Decimal("-12.50"))], ACCOUNT)
    assert row == {
        "fitid": f"ledgersync:{ACCOUNT}:txn_TEST_1",
        "date": date(2026, 8, 10),
        "amount": Decimal("-12.50"),
        "payee": "Example Client",
        "memo": "ACH CREDIT EXAMPLE CLIENT",
        "check_number": None,
    }


@pytest.mark.parametrize(
    "changes, payee",
    [
        ({"merchant_name": None}, "EXAMPLE CLIENT CO"),
        (
            {"merchant_name": None, "payment_meta": {"payee": "Example Supplier"}},
            "Example Supplier",
        ),
        ({"merchant_name": None, "payment_meta": {}}, "ACH CREDIT EXAMPLE CLIENT"),
        ({"merchant_name": " ", "payment_meta": None}, "ACH CREDIT EXAMPLE CLIENT"),
    ],
)
def test_the_payee_is_the_best_name_there_is(changes, payee):
    (row,) = ledgersync.to_import_rows([transaction(**changes)], ACCOUNT)
    assert row["payee"] == payee


def test_long_words_are_cut_to_their_columns():
    long = transaction(merchant_name="m" * 900, description="d" * 900)
    (row,) = ledgersync.to_import_rows([long], ACCOUNT)
    assert (len(row["payee"]), len(row["memo"])) == (200, 500)


def test_pending_transactions_wait():
    # a pending one's date is not the posted date, and is not read
    rows = [transaction(pending=True, date=None)]
    assert ledgersync.to_import_rows(rows, ACCOUNT) == []


def test_the_posted_date_is_read_in_both_shapes_ledgersync_sends():
    # YYYY-MM-DD from some of its sources, MM/DD/YYYY from others
    for sent in ("2026-08-10", "08/10/2026"):
        (row,) = ledgersync.to_import_rows([transaction(date=sent)], ACCOUNT)
        assert row["date"] == date(2026, 8, 10)
    # month first: 03/04 is March 4th
    (row,) = ledgersync.to_import_rows([transaction(date="03/04/2026")], ACCOUNT)
    assert row["date"] == date(2026, 3, 4)


@pytest.mark.parametrize(
    "changes",
    [
        {"amount": "NaN"},
        {"amount": Decimal("1.001")},
        {"amount": None},
        {"date": "20260810"},
        {"date": "2026-02-30"},
        {"date": "8/10/2026"},
        {"date": "02/30/2026"},
        {"date": "13/10/2026"},
        {"date": "08-10-2026"},
        {"date": None},
        {"account_id": SECOND},
        {"iso_currency_code": "CAD"},
        {"id": "t" * 100},
    ],
)
def test_a_transaction_that_cannot_be_read_is_never_guessed_at(changes):
    with pytest.raises(ledgersync.UnreadableTransaction):
        ledgersync.to_import_rows([transaction(**changes)], ACCOUNT)


def test_sync_reads_every_page_and_a_second_one_adds_nothing(
    client, db_session, bank, fake
):
    connect_and_map(client, bank)

    def transactions(request):
        assert request.url.params["from"] == "2026-08-01"
        if "cursor" not in request.url.params:
            return httpx.Response(200, json=page(transaction(), cursor="cur_2"))
        return httpx.Response(
            200,
            json=page(
                # changed while the pages were read, so it came again
                transaction(),
                transaction(id="txn_TEST_2", amount=-15.10, merchant_name="Shop"),
                transaction(id="txn_TEST_3", pending=True),
                # a source that does not apply the date asked for
                transaction(id="txn_TEST_4", date="2026-07-31"),
            ),
        )

    fake.answers["GET", TRANSACTIONS] = transactions
    for imported, skipped in [(2, 0), (0, 2)]:
        r = client.post("/api/ledgersync/sync", json=SINCE)
        assert r.status_code == 200, r.text
        assert (r.json()["imported"], r.json()["skipped"]) == (imported, skipped)
        assert r.json()["warnings"] == []
    rows = db_session.query(BankTransaction).order_by(BankTransaction.id).all()
    assert [r.amount for r in rows] == [Decimal("250.00"), Decimal("-15.10")]
    assert {r.import_source for r in rows} == {"ledgersync"}
    assert {r.match_status for r in rows} == {"unmatched"}
    assert db_session.query(Transaction).count() == 0
    status = client.get("/api/ledgersync/status").json()
    assert status["since"] == "2026-08-01" and status["last_sync"]


def test_a_paid_check_finds_the_check_in_the_books_by_its_number(
    client, db_session, fake, two_checks  # noqa: F811
):
    """Two checks for the same amount on the same day: only the number
    tells them apart."""
    feed_id, paid = two_checks
    connect(client)
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: feed_id}})
    fake.answers["GET", TRANSACTIONS] = page(
        *(
            transaction(
                id=f"txn_{number}",
                amount=-450.00,
                date="2026-09-06",
                description="CHECK",
                merchant_name=None,
                payment_meta={"payment_method": "CHECK"},
                check_number=number,
            )
            for number in ("1051", "1050", "0042")
        )
    )
    r = client.post("/api/ledgersync/sync", json=SINCE)
    assert (r.json()["imported"], r.json()["matched"]) == (3, 2)
    lines = {t.check_number: t for t in db_session.query(BankTransaction)}
    assert set(lines) == {"1050", "1051", "0042"}  # leading zeros kept
    for number, payment_id in paid.items():
        payment = db_session.get(BillPayment, payment_id)
        assert lines[number].transaction_id == payment.transaction_id


def test_one_unreadable_date_stops_that_account_only(client, db_session, bank, fake):
    fake.answers["GET", ACCOUNTS] = page(account(), account(id=SECOND, name="Reserve"))
    fake.answers["GET", f"/v3/accounts/{SECOND}/transactions"] = page(
        transaction(id="txn_TEST_8", account_id=SECOND),
        transaction(id="txn_TEST_9", account_id=SECOND, date="soon"),
    )
    other = another_bank(db_session)
    connect_and_map(client, bank, {ACCOUNT: bank.id, SECOND: other.id})
    r = client.post("/api/ledgersync/sync", json=SINCE).json()
    assert r["imported"] == 1
    (warning,) = r["warnings"]
    assert warning.startswith("Reserve: ") and "date cannot be read" in warning
    assert [t.bank_account_id for t in db_session.query(BankTransaction)] == [bank.id]
    # not a whole sync, so not the last successful one
    assert client.get("/api/ledgersync/status").json()["last_sync"] == ""
    # with nothing else to import, it is the sync that failed
    client.post("/api/ledgersync/map", json={"mapping": {SECOND: other.id}})
    r = client.post("/api/ledgersync/sync", json=SINCE)
    assert r.status_code == 502 and "date cannot be read" in r.json()["detail"]


def test_an_account_no_longer_shared_does_not_hold_up_the_others(
    client, db_session, bank, fake
):
    fake.answers["GET", ACCOUNTS] = page(account(), account(id=SECOND, name="Reserve"))
    other = another_bank(db_session)
    connect_and_map(client, bank, {ACCOUNT: bank.id, SECOND: other.id})
    fake.answers["GET", ACCOUNTS] = page(account())
    r = client.post("/api/ledgersync/sync", json=SINCE).json()
    assert r["imported"] == 1
    assert "Reserve can no longer be read" in r["warnings"][0]


def test_a_failure_on_a_later_page_imports_nothing(client, db_session, bank, fake):
    connect_and_map(client, bank)
    fake.answers["GET", TRANSACTIONS] = lambda request: (
        refusal(503)
        if "cursor" in request.url.params
        else httpx.Response(200, json=page(transaction(), cursor="cur_2"))
    )
    r = client.post("/api/ledgersync/sync", json=SINCE)
    assert r.status_code == 502
    assert db_session.query(BankTransaction).count() == 0


def test_a_repeated_cursor_does_not_loop(fake):
    fake.answers["GET", ACCOUNTS] = page(account(), cursor="cur_same")
    with pytest.raises(ledgersync.LedgerSyncError, match="repeated"):
        ledgersync.fetch_accounts(TOKEN)
    assert len(fake.requests) == 2


def test_sync_refuses_bad_dates_foreign_books_and_no_mapping(
    client, db_session, bank, fake
):
    def sync(since):
        return client.post("/api/ledgersync/sync", json={"since": since}).status_code

    assert sync("2026-08-01") == 400  # not connected
    connect(client)
    assert sync("2026-08-01") == 400  # nothing mapped
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    assert sync((date.today() + timedelta(days=1)).isoformat()) == 400
    set_setting(db_session, "home_currency", "EUR")
    db_session.commit()
    assert sync("2026-08-01") == 400


# ---- errors ----------------------------------------------------------------

SAYS_ITSELF = "Example words LedgerSync wrote for its customer."


@pytest.mark.parametrize(
    "answer, words",
    [
        (refusal(401, "revoked_api_key", SAYS_ITSELF), SAYS_ITSELF),
        (refusal(403, "access_not_active", SAYS_ITSELF), SAYS_ITSELF),
        (refusal(401, "unknown_api_key", "internal words"), "refused the saved token"),
        (refusal(403, "forbidden", "internal words"), "refused the saved token"),
        (refusal(429, "rate_limit_exceeded", "internal words"), "Try again later"),
        (refusal(500, "server_error", "internal words"), "Try again later"),
        (httpx.Response(503, text="not json"), "Try again later"),
        (httpx.Response(302, headers={"Location": "https://e.example"}), "Try again"),
        (httpx.Response(200, text="not json"), "unreadable"),
        (httpx.Response(200, json={"data": {}}), "unreadable"),
        (httpx.ReadTimeout("no answer"), "Try again later"),
    ],
)
def test_every_error_is_said_plainly_and_keeps_the_token(
    client, db_session, bank, fake, caplog, answer, words
):
    connect_and_map(client, bank)
    fake.answers["GET", ACCOUNTS] = answer
    with caplog.at_level(logging.DEBUG):
        for path, body in (("refresh", None), ("sync", SINCE)):
            r = client.post(f"/api/ledgersync/{path}", json=body)
            assert r.status_code == 502
            assert words in r.json()["detail"]
            assert "internal words" not in r.text and TOKEN not in r.text
    assert TOKEN not in caplog.text
    assert stored(db_session) == TOKEN
    status = client.get("/api/ledgersync/status").json()
    assert status["connected"] and status["account_map"] == {ACCOUNT: bank.id}


def test_a_failed_call_is_logged_with_its_trace_id_and_no_token(fake, caplog):
    fake.answers["GET", ACCOUNTS] = refusal(500, "server_error", trace="trace-77")
    with caplog.at_level(logging.WARNING), pytest.raises(ledgersync.LedgerSyncError):
        ledgersync.fetch_accounts(TOKEN)
    assert "trace-77" in caplog.text and "server_error" in caplog.text
    assert TOKEN not in caplog.text


# ---- a bank that needs a new sign-in ---------------------------------------


@pytest.mark.parametrize(
    "connection, words",
    [
        ({"status": "active"}, None),
        ({"status": "initiated"}, None),
        ({"status": "failed"}, None),
        ({"status": "requires_action"}, "sign in again"),
        ({"status": "disconnected"}, "sign in again"),
        (
            {"status": "requires_action", "last_error": {"is_user_actionable": False}},
            "at the bank itself",
        ),
    ],
)
def test_a_bank_waiting_on_the_person_is_one_line(
    client, bank, fake, connection, words
):
    fake.answers["GET", BANK] = {
        "id": CONNECTION,
        "institution": {"name": "Prairie Bank"},
        **connection,
    }
    # two accounts of the one bank: asked once, said once
    fake.answers["GET", ACCOUNTS] = page(
        account(), account(id=SECOND), account(id="acc_3", connection_id="con_TEST_3")
    )
    connect(client)
    # nothing is mapped, so no bank is asked about
    assert client.post("/api/ledgersync/refresh").json()["notices"] == []
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    assert not fake.made("GET", BANK)
    # the plain status answers from what is kept here
    assert client.get("/api/ledgersync/status").json()["notices"] == []
    assert not fake.made("GET", BANK)
    for r in (
        client.post("/api/ledgersync/refresh"),
        client.get("/api/ledgersync/status?check=true"),
    ):
        notices = r.json()["notices"]
        if words is None:
            assert notices == []
        else:
            (line,) = notices
            assert line.startswith("Prairie Bank needs you to ") and words in line
    assert len(fake.made("GET", BANK)) == 2


@pytest.mark.parametrize(
    "answer, notices",
    [
        (refusal(503), []),
        (httpx.ReadTimeout("no answer"), []),
        (refusal(404, "not_found"), []),
        (refusal(401, "revoked_api_key", SAYS_ITSELF), [SAYS_ITSELF]),
        (refusal(403, "access_not_active", SAYS_ITSELF), [SAYS_ITSELF]),
    ],
)
def test_the_status_never_fails_on_the_bank_question(
    client, db_session, bank, fake, answer, notices
):
    connect_and_map(client, bank)
    fake.answers["GET", BANK] = answer
    r = client.get("/api/ledgersync/status?check=true")
    assert r.status_code == 200 and r.json()["notices"] == notices
    assert stored(db_session) == TOKEN


# ---- disconnect and roles --------------------------------------------------


@pytest.mark.parametrize(
    "answer, warned",
    [
        (httpx.Response(204), False),
        (refusal(401, "revoked_api_key", SAYS_ITSELF), False),  # ended already
        (httpx.ConnectError("no answer"), True),
        (refusal(500), True),
        (refusal(403, "access_not_active", SAYS_ITSELF), True),
    ],
)
def test_disconnect_forgets_the_feed_whatever_ledgersync_answers(
    client, db_session, bank, fake, answer, warned
):
    connect_and_map(client, bank)
    client.post("/api/ledgersync/sync", json=SINCE)
    fake.answers["DELETE", TRADE] = answer
    r = client.post("/api/ledgersync/disconnect")
    assert r.status_code == 200 and len(fake.made("DELETE", TRADE)) == 1
    assert ("may still be active" in r.json()["warning"]) is warned
    assert not stored(db_session)
    status = client.get("/api/ledgersync/status").json()
    assert not status["connected"]
    assert (status["accounts"], status["account_map"]) == ([], {})
    assert db_session.query(BankTransaction).count() == 1
    # connected again to the same account, nothing comes in twice
    connect_and_map(client, bank)
    assert client.post("/api/ledgersync/sync", json=SINCE).json()["imported"] == 0


def test_readonly_and_bookkeeper_permissions(client, db_session, bank, fake):
    from tests.test_rbac_users import _login_as, _mk_user

    connect_and_map(client, bank)
    password = secrets.token_urlsafe(18)
    for role in ("bookkeeper", "readonly"):
        _mk_user(db_session, role, password, role)
        _login_as(client, role, password)
        assert client.get("/api/ledgersync/status").status_code == 200
        for path, body in (
            ("connect", {"setup_token": SETUP_TOKEN}),
            ("map", {"mapping": {}}),
            ("disconnect", None),
        ):
            r = client.post(f"/api/ledgersync/{path}", json=body)
            assert r.status_code == 403, (role, path)
        allowed = 200 if role == "bookkeeper" else 403
        assert client.post("/api/ledgersync/refresh").status_code == allowed
        r = client.post("/api/ledgersync/sync", json=SINCE)
        assert r.status_code == allowed
