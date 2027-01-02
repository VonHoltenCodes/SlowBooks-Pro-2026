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
# made-up connection ids: one that names its data provider, one that does not
FINICITY_CONNECTION = "con_FINICITY_12"
PLAIN_CONNECTION = "con_12"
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


# A bank's second connection, for its statements and check images: its
# accounts have no transactions.
DOCUMENTS = "acc_FDE_1"
DOCUMENTS_CONNECTION = "con_FDE_1"
DOCUMENTS_BANK = f"/v3/connections/{DOCUMENTS_CONNECTION}"
STATEMENTS = f"/v3/accounts/{DOCUMENTS}/statements"
CHECKS = f"/v3/accounts/{DOCUMENTS}/checks"
PDF_BYTES = b"%PDF-1.7\n" + secrets.token_bytes(64) + b"\n%%EOF\n"
PNG_BYTES = b"\x89PNG\r\n\x1a\n" + secrets.token_bytes(64)
JPEG_BYTES = b"\xff\xd8\xff\xe0" + secrets.token_bytes(64)


def documents_account(**changes):
    return account(
        **{
            "id": DOCUMENTS,
            "connection_id": DOCUMENTS_CONNECTION,
            "source": "FDE",
            "current_balance": None,
            **changes,
        }
    )


def statement(n=1, day="2026-08-31", **changes):
    return {
        "id": f"stmt_FDE_{n}",
        "account_id": DOCUMENTS,
        "source": "FDE",
        "statement_date": day,
        "download_url": f"/v3/statements/stmt_FDE_{n}/download",
        "exported_to": None,
        **changes,
    }


def check(n=1, **changes):
    return {
        "id": f"chk_FDE_{n}",
        "account_id": DOCUMENTS,
        "source": "FDE",
        "check_number": str(1000 + n),
        "amount": -424.87,
        "pay_to": "Example Supplier",
        "description": None,
        "transaction_date": "2026-08-10",
        "transaction_id": None,
        "download_url": f"/v3/accounts/{DOCUMENTS}/checks/chk_FDE_{n}/download",
        **changes,
    }


def statement_file(n=1):
    return f"/v3/statements/stmt_FDE_{n}/download"


def check_file(n=1):
    return f"/v3/accounts/{DOCUMENTS}/checks/chk_FDE_{n}/download"


def the_file(data, kind):
    return httpx.Response(200, content=data, headers={"Content-Type": kind})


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
            ("GET", DOCUMENTS_BANK): {"id": DOCUMENTS_CONNECTION, "status": "active"},
        }

    def __call__(self, request):
        self.requests.append(request)
        assert request.url.scheme == "https"
        assert request.url.host == "api.ledgersyncappv2.com"
        assert "client_id" not in request.url.params
        trade = (request.method, request.url.path) == ("POST", TRADE)
        sent = SETUP_TOKEN if trade else TOKEN
        assert request.headers["Authorization"] == f"Bearer {sent}"
        asked = (request.method, request.url.path)
        if asked not in self.answers and request.url.path.endswith(
            ("/statements", "/checks")
        ):
            # an account with no statement feed and no images lists none
            self.answers[asked] = page()
        answer = self.answers[asked]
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
    # no second between calls here; the waits a test asks about are kept
    fake.waits = []
    monkeypatch.setattr(ledgersync, "MIN_INTERVAL", 0.0)
    monkeypatch.setattr(ledgersync.time, "sleep", fake.waits.append)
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


def test_every_shared_account_is_listed_and_three_types_import(client, fake):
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
        "acc_credit_card",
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


# ---- credit cards (#1989) ---------------------------------------------------

CARD = "acc_TEST_card"
CARD_TRANSACTIONS = f"/v3/accounts/{CARD}/transactions"


def card_account(**changes):
    """A credit card as LedgerSync lists one: the fields of a checking row,
    a balance that is negative while money is owed, and its liabilities."""
    return account(
        **{
            "id": CARD,
            "name": "Prairie Rewards Card",
            "type": "credit_card",
            "subtype": "credit_card",
            "source": "MX",
            "mask": "0009",
            "current_balance": -812.40,
            "available_balance": 4187.60,
            "liabilities": {
                "credit_limit": 5000.00,
                "available_credit": 4187.60,
                "statement_balance": None,
                "statement_date": None,
                "remaining_statement_balance": None,
                "minimum_payment": None,
                "payment_due_date": None,
            },
            **changes,
        }
    )


def card_transaction(n, amount, **changes):
    return transaction(
        **{
            "id": f"txn_CARD_{n}",
            "account_id": CARD,
            "external_id": f"ext-{n}",
            "amount": amount,
            "date": "08/12/2026",  # as the MX source writes it
            "description": "EXAMPLE HARDWARE 0042",
            "merchant_name": "Example Hardware",
            "counterparties": [],
            "payment_meta": {},
            "category": None,
            **changes,
        }
    )


@pytest.fixture
def card(db_session, seed_accounts, bank):
    """The chart's own credit card account (a liability), with a feed record."""
    ledger = seed_accounts["2100"]
    assert ledger.bank_kind == "credit_card"
    assert ledger.account_type == AccountType.LIABILITY
    feed = BankAccount(name="Rewards Card", account_id=ledger.id)
    db_session.add(feed)
    db_session.commit()
    return feed


def _owed(db_session, feed):
    from app.services.bank_register import balance_as_of

    db_session.expire_all()
    return balance_as_of(db_session, feed.account, date(2026, 12, 31))[0]


def _sync(client):
    r = client.post("/api/ledgersync/sync", json=SINCE)
    assert r.status_code == 200, r.text
    return r.json()


def _add(client, line, category):
    r = client.post(
        f"/api/banking/transactions/{line.id}/add",
        json={"category_account_id": category.id},
    )
    assert r.status_code == 200, r.text


def test_a_card_imports_into_a_card_account_and_nothing_else(
    client, db_session, bank, card, fake
):
    fake.answers["GET", ACCOUNTS] = page(account(), card_account())
    listed = {a["id"]: a for a in connect(client)["accounts"]}
    assert listed[CARD]["importable"] and listed[CARD]["type"] == "credit_card"
    # as LedgerSync sends it: negative while money is owed
    assert listed[CARD]["balance"] == "-812.40"
    savings = another_bank(db_session)
    for sent, said in (
        # a card into a bank account, by its feed record and by the chart
        (
            {"mapping": {CARD: bank.id}},
            "Prairie Rewards Card is a credit card at LedgerSync, and "
            f"{bank.account.name} is a bank account. Choose a credit-card "
            "account for it.",
        ),
        (
            {"ledger_mapping": {CARD: savings.account_id}},
            "Prairie Rewards Card is a credit card at LedgerSync, and Savings "
            "is a bank account. Choose a credit-card account for it.",
        ),
        # a checking account into a card account, both ways
        (
            {"mapping": {ACCOUNT: card.id}},
            "Prairie Checking is a checking or savings account at LedgerSync, "
            f"and {card.account.name} is a credit-card account. Choose a bank "
            "account for it.",
        ),
        (
            {"ledger_mapping": {ACCOUNT: card.account_id}},
            "Prairie Checking is a checking or savings account at LedgerSync, "
            f"and {card.account.name} is a credit-card account. Choose a bank "
            "account for it.",
        ),
    ):
        r = client.post("/api/ledgersync/map", json=sent)
        assert (r.status_code, r.json()["detail"]) == (400, said), sent
    assert client.get("/api/ledgersync/status").json()["account_map"] == {}
    # each to its own kind, the card by the chart's account
    r = client.post(
        "/api/ledgersync/map",
        json={"mapping": {ACCOUNT: bank.id}, "ledger_mapping": {CARD: card.account_id}},
    )
    assert r.status_code == 200, r.text
    assert r.json()["account_map"] == {ACCOUNT: bank.id, CARD: card.id}


@pytest.mark.parametrize("kind", ["loan", "investment", "other"])
def test_a_loan_or_an_investment_account_is_still_not_imported(
    client, card, fake, kind
):
    fake.answers["GET", ACCOUNTS] = page(card_account(type=kind, subtype=kind))
    assert not connect(client)["accounts"][0]["importable"]
    r = client.post("/api/ledgersync/map", json={"mapping": {CARD: card.id}})
    assert r.status_code == 400
    assert "checking, savings and credit card accounts" in r.json()["detail"]


def test_a_card_in_a_list_kept_before_cards_imported_can_be_chosen_at_once(
    client, db_session, bank, card, fake
):
    """A company connected on a version that did not import cards has the
    card in its stored list as not importable. It is read by what it is, so
    the card is chosen with no disconnecting and no refresh."""
    fake.answers["GET", ACCOUNTS] = page(account(), card_account())
    connect_and_map(client, bank)
    kept = json.loads(get_setting_raw(db_session, "ledgersync_accounts_cache"))
    for row in kept:
        if row["id"] == CARD:
            row["importable"] = False
    set_setting(db_session, "ledgersync_accounts_cache", json.dumps(kept))
    db_session.commit()
    asked = len(fake.requests)
    status = client.get("/api/ledgersync/status").json()
    assert {a["id"]: a["importable"] for a in status["accounts"]} == {
        ACCOUNT: True,
        CARD: True,
    }
    r = client.post(
        "/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id, CARD: card.id}}
    )
    assert r.status_code == 200, r.text
    assert len(fake.requests) == asked  # LedgerSync was not asked again


def test_a_charge_raises_what_is_owed_and_a_payment_lowers_it(
    client, db_session, seed_accounts, card, fake
):
    """No sign is turned: a charge comes negative and credits the card's
    liability account, a payment or a refund comes positive and debits it."""
    fake.answers["GET", ACCOUNTS] = page(card_account())
    fake.answers["GET", CARD_TRANSACTIONS] = page(
        card_transaction(1, -74.53),
        card_transaction(2, 60.08, description="PAYMENT THANK YOU", merchant_name=None),
        card_transaction(3, -3.00, description="FOREIGN TRANSACTION FEE"),
        card_transaction(4, 12.25, description="EXAMPLE HARDWARE REFUND"),
    )
    connect_and_map(client, card, {CARD: card.id})
    result = _sync(client)
    assert (result["imported"], result["skipped"], result["warnings"]) == (4, 0, [])
    lines = {
        t.import_id.rsplit(":", 1)[1]: t
        for t in db_session.query(BankTransaction).filter_by(bank_account_id=card.id)
    }
    assert {k: t.amount for k, t in lines.items()} == {
        "txn_CARD_1": Decimal("-74.53"),
        "txn_CARD_2": Decimal("60.08"),
        "txn_CARD_3": Decimal("-3.00"),
        "txn_CARD_4": Decimal("12.25"),
    }
    assert {t.date for t in lines.values()} == {date(2026, 8, 12)}
    assert {t.check_number for t in lines.values()} == {None}
    assert _owed(db_session, card) == 0  # nothing is in the books yet
    expense = seed_accounts["6000"]
    _add(client, lines["txn_CARD_1"], expense)
    assert _owed(db_session, card) == Decimal("74.53")
    entry = db_session.get(BankTransaction, lines["txn_CARD_1"].id).transaction
    by_account = {line.account_id: line for line in entry.lines}
    assert by_account[expense.id].debit == Decimal("74.53")
    assert by_account[card.account_id].credit == Decimal("74.53")
    _add(client, lines["txn_CARD_3"], expense)
    assert _owed(db_session, card) == Decimal("77.53")
    # the payment, from the checking account
    _add(client, lines["txn_CARD_2"], seed_accounts["1000"])
    assert _owed(db_session, card) == Decimal("17.45")
    # a refund comes off the expense and off what is owed
    _add(client, lines["txn_CARD_4"], expense)
    assert _owed(db_session, card) == Decimal("5.20")
    # the same lines again add nothing
    again = _sync(client)
    assert (again["imported"], again["skipped"]) == (0, 4)


def test_a_card_whose_lines_are_nearly_all_pending_syncs_what_has_posted(
    client, db_session, card, fake
):
    fake.answers["GET", ACCOUNTS] = page(card_account())
    rows = [
        card_transaction(n, -1.00 - n, pending=n > 8, date="2026-08-12")
        for n in range(1, 195)
    ]
    rows.reverse()  # the ones recorded last, all pending, come first
    fake.answers["GET", CARD_TRANSACTIONS] = page(*rows)
    connect_and_map(client, card, {CARD: card.id})
    for imported, skipped in [(8, 0), (0, 8)]:
        result = _sync(client)
        # a pending line is neither new nor "already imported"
        assert (result["imported"], result["skipped"]) == (imported, skipped)
        assert result["warnings"] == []
    assert db_session.query(BankTransaction).count() == 8
    # one that has since posted, under the id it has now, comes in
    rows[0] = card_transaction(900, -195.00, date="2026-08-14")
    fake.answers["GET", CARD_TRANSACTIONS] = page(*rows)
    assert _sync(client)["imported"] == 1
    # and a card with nothing posted at all is a sync of nothing, not an error
    fake.answers["GET", CARD_TRANSACTIONS] = page(
        card_transaction(1000, -5.00, pending=True)
    )
    assert _sync(client)["imported"] == 0


def test_a_card_payment_that_arrives_on_both_accounts_is_one_entry(
    client, db_session, bank, card, fake
):
    """Checking and the card both import: the payment is a withdrawal on one
    and a payment on the other. Adding one as a transfer to the other account
    puts one entry in the books, and the other line is offered it to match
    (the review queue's own matching; nothing here is LedgerSync's alone)."""
    fake.answers["GET", ACCOUNTS] = page(account(), card_account())
    fake.answers["GET", TRANSACTIONS] = page(
        transaction(amount=-60.08, description="CARD PAYMENT", merchant_name=None)
    )
    fake.answers["GET", CARD_TRANSACTIONS] = page(
        card_transaction(2, 60.08, description="PAYMENT THANK YOU", date="2026-08-11")
    )
    connect_and_map(client, bank, {ACCOUNT: bank.id, CARD: card.id})
    assert _sync(client)["imported"] == 2
    paid = db_session.query(BankTransaction).filter_by(bank_account_id=bank.id).one()
    _add(client, paid, card.account)
    assert _owed(db_session, card) == Decimal("-60.08")
    received = (
        db_session.query(BankTransaction).filter_by(bank_account_id=card.id).one()
    )
    # the card's line is offered that entry to match, and Find matches takes it
    offered = client.get(f"/api/banking/transactions/{received.id}/candidates")
    assert offered.status_code == 200, offered.text
    assert paid.transaction_id in [c["transaction_id"] for c in offered.json()]
    r = client.post(f"/api/banking/accounts/{card.id}/feed/auto-match")
    assert r.json() == {"matched": 1, "already_in_books": 0}
    db_session.expire_all()
    received = db_session.get(BankTransaction, received.id)
    assert received.match_status == "auto"
    assert received.transaction_line.transaction_id == paid.transaction_id
    assert db_session.query(Transaction).count() == 1
    assert _owed(db_session, card) == Decimal("-60.08")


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
        # no dates are asked for: the newest recorded comes first
        assert "from" not in request.url.params
        assert "to" not in request.url.params
        if "cursor" not in request.url.params:
            return httpx.Response(200, json=page(transaction(), cursor="cur_2"))
        return httpx.Response(
            200,
            json=page(
                # changed while the pages were read, so it came again
                transaction(),
                transaction(id="txn_TEST_2", amount=-15.10, merchant_name="Shop"),
                transaction(id="txn_TEST_3", pending=True),
                # before the start date chosen, which is applied here
                transaction(id="txn_TEST_4", date="2026-07-31"),
            ),
        )

    fake.answers["GET", TRANSACTIONS] = transactions
    # the second one stops at the first page: it holds what was first, and
    # nothing recent
    for imported, skipped in [(2, 0), (0, 1)]:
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


def test_the_trade_says_it_has_no_body(client, fake):
    # without Content-Length: 0 the server in front of the API answers 411
    connect(client)
    (trade,) = fake.made("POST", TRADE)
    assert trade.headers["Content-Length"] == "0" and trade.content == b""


def test_calls_are_a_second_apart(client, bank, fake, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(ledgersync, "MIN_INTERVAL", 1.0)
    monkeypatch.setattr(ledgersync, "_last_call", 0.0)
    monkeypatch.setattr(ledgersync.time, "monotonic", lambda: clock[0])
    # the trade, then the accounts, then their bank: the clock has not moved
    connect(client)
    assert fake.waits == [1.0, 1.0]
    clock[0] += 0.4
    ledgersync.fetch_accounts(TOKEN)
    assert fake.waits == [1.0, 1.0, pytest.approx(0.6)]
    clock[0] += 5
    ledgersync.fetch_accounts(TOKEN)
    assert len(fake.waits) == 3


def test_a_rate_limit_waits_as_long_as_it_says_and_asks_once_more(fake):
    answers = [
        httpx.Response(429, headers={"Retry-After": "7"}, json={}),
        httpx.Response(200, json=page(account())),
    ]
    fake.answers["GET", ACCOUNTS] = lambda request: answers.pop(0)
    assert [a["id"] for a in ledgersync.fetch_accounts(TOKEN)] == [ACCOUNT]
    assert fake.waits == [7]
    # a second refusal, a long wait or none named is the customer's to retry
    for headers, words in [
        ({"Retry-After": "7"}, "in 7 seconds"),
        ({"Retry-After": "600"}, "in 600 seconds"),
        ({}, "later"),
        ({"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}, "later"),
    ]:
        fake.answers["GET", ACCOUNTS] = httpx.Response(429, headers=headers, json={})
        with pytest.raises(ledgersync.LedgerSyncError, match=words):
            ledgersync.fetch_accounts(TOKEN)


def test_an_account_with_no_transactions_to_give_is_listed_and_not_imported(
    client, bank, fake
):
    # statements and check images only
    fake.answers["GET", ACCOUNTS] = page(
        account(), account(id=SECOND, name="Images", source="FDE")
    )
    by_id = {a["id"]: a for a in connect(client)["accounts"]}
    assert by_id[ACCOUNT]["importable"] and not by_id[SECOND]["importable"]
    r = client.post("/api/ledgersync/map", json={"mapping": {SECOND: bank.id}})
    assert r.status_code == 400 and "not imported in this version" in r.json()["detail"]


def _history(newest, count=6):
    """`count` settled transactions, the newest first, a day apart."""
    return [
        transaction(id=f"txn_TEST_{n}", date=(newest - timedelta(days=i)).isoformat())
        for i, n in enumerate(range(count, 0, -1))
    ]


def _paged(fake, rows, size=2):
    """Serve `rows` in pages of `size` and count the pages asked for."""
    asked = []

    def transactions(request):
        at = int(request.url.params.get("cursor", "0"))
        asked.append(at)
        more = at + size < len(rows)
        return httpx.Response(
            200,
            json=page(*rows[at : at + size], cursor=str(at + size) if more else None),
        )

    fake.answers["GET", TRANSACTIONS] = transactions
    return asked


def test_a_later_sync_stops_once_it_is_past_what_it_read_before(
    client, db_session, bank, fake
):
    connect_and_map(client, bank)
    old = date.today() - timedelta(days=90)
    since = {"since": (old - timedelta(days=30)).isoformat()}
    rows = _history(old)
    asked = _paged(fake, rows)
    assert client.post("/api/ledgersync/sync", json=since).json()["imported"] == 6
    assert asked == [0, 2, 4]  # the first sync reads every page
    # nothing new: the first page holds what was first, and nothing recent
    del asked[:]
    assert client.post("/api/ledgersync/sync", json=since).json()["imported"] == 0
    assert asked == [0]
    # two recorded since, one of them dated long ago: both are found, and the
    # reading goes on to the page that holds what was first last time
    late = transaction(id="txn_TEST_8", date=(old - timedelta(days=20)).isoformat())
    new = transaction(id="txn_TEST_7", date=(old + timedelta(days=1)).isoformat())
    rows[:0] = [late, new]
    del asked[:]
    assert client.post("/api/ledgersync/sync", json=since).json()["imported"] == 2
    assert asked == [0, 2]


def test_a_page_with_something_recent_or_pending_is_not_the_last_one_read(
    client, bank, fake
):
    connect_and_map(client, bank)
    today = date.today()
    since = {"since": (today - timedelta(days=60)).isoformat()}
    rows = _history(today)
    asked = _paged(fake, rows)
    client.post("/api/ledgersync/sync", json=since)
    del asked[:]
    # every page has a date in the last 30 days: all are read again
    client.post("/api/ledgersync/sync", json=since)
    assert asked == [0, 2, 4]


def test_an_earlier_start_date_reads_every_page_again(client, bank, fake):
    connect_and_map(client, bank)
    old = date.today() - timedelta(days=90)
    asked = _paged(fake, _history(old))
    first = {"since": (old - timedelta(days=2)).isoformat()}
    assert client.post("/api/ledgersync/sync", json=first).json()["imported"] == 3
    del asked[:]
    earlier = {"since": (old - timedelta(days=30)).isoformat()}
    assert client.post("/api/ledgersync/sync", json=earlier).json()["imported"] == 3
    assert asked == [0, 2, 4]
    # and that reading is the one later syncs go by
    del asked[:]
    client.post("/api/ledgersync/sync", json=first)
    assert asked == [0]


def test_an_account_added_again_brings_only_what_is_after_the_last_one_here(
    client, db_session, bank, fake
):
    # removed and added again at LedgerSync, an account has new ids throughout
    connect_and_map(client, bank)
    client.post("/api/ledgersync/sync", json=SINCE)
    assert db_session.query(BankTransaction).count() == 1  # 2026-08-10
    fake.answers["GET", ACCOUNTS] = page(account(id=SECOND))
    fake.answers["GET", f"/v3/accounts/{SECOND}/transactions"] = page(
        transaction(id="txn_NEW_1", account_id=SECOND, date="2026-08-12"),
        transaction(id="txn_NEW_2", account_id=SECOND),  # the one already here
        transaction(id="txn_NEW_3", account_id=SECOND, date="2026-08-02"),
    )
    client.post("/api/ledgersync/refresh")
    r = client.post("/api/ledgersync/map", json={"mapping": {SECOND: bank.id}})
    assert r.status_code == 200, r.text
    status = client.get("/api/ledgersync/status").json()
    assert status["replaced_after"] == {SECOND: "2026-08-10"}
    r = client.post("/api/ledgersync/sync", json=SINCE).json()
    assert (r["imported"], r["warnings"]) == (1, [])
    dates = sorted(t.date.isoformat() for t in db_session.query(BankTransaction))
    assert dates == ["2026-08-10", "2026-08-12"]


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
    fake.answers["GET", "/v3/connections/con_TEST_3"] = {
        "id": "con_TEST_3",
        "status": "disconnected",
        "institution": {"name": "Second Bank"},
    }
    # two accounts of the one bank: asked once, said once
    fake.answers["GET", ACCOUNTS] = page(
        account(), account(id=SECOND), account(id="acc_3", connection_id="con_TEST_3")
    )
    connect(client)
    # nothing is mapped, so nothing is said, whatever a bank is waiting on
    assert client.post("/api/ledgersync/refresh").json()["notices"] == []
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    # each list of accounts asked each bank its name, once
    assert len(fake.made("GET", BANK)) == 2
    # the plain status answers from what is kept here
    assert client.get("/api/ledgersync/status").json()["notices"] == []
    assert len(fake.made("GET", BANK)) == 2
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
    assert len(fake.made("GET", BANK)) == 4


# ---- which bank an account is at -------------------------------------------


def _two_banks(fake):
    """Two accounts with one name at two banks, and a loan at a third."""
    fake.answers["GET", BANK] = {
        "id": CONNECTION,
        "status": "active",
        "institution": {"name": "Prairie Bank"},
    }
    fake.answers["GET", "/v3/connections/con_TEST_2"] = {
        "id": "con_TEST_2",
        "status": "active",
        "institution": {"name": "Second Bank"},
    }
    fake.answers["GET", ACCOUNTS] = page(
        account(name="Checking"),
        account(id=SECOND, name="Checking", connection_id="con_TEST_2"),
        account(id="acc_loan", type="loan", connection_id="con_TEST_LOAN"),
    )


def _banks(accounts):
    return {a["id"]: a.get("bank") for a in accounts}


def test_each_account_says_which_bank_it_is_at(client, bank, fake):
    _two_banks(fake)
    named = {ACCOUNT: "Prairie Bank", SECOND: "Second Bank", "acc_loan": None}
    assert _banks(connect(client)["accounts"]) == named
    # an account that is not imported has no dropdown: its bank is not asked
    assert not fake.made("GET", "/v3/connections/con_TEST_LOAN")
    assert _banks(client.get("/api/ledgersync/status").json()["accounts"]) == named
    assert _banks(client.post("/api/ledgersync/refresh").json()["accounts"]) == named
    asked = len(fake.requests)
    # a sync reads the accounts again and keeps each one's bank without asking
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    assert client.post("/api/ledgersync/sync", json=SINCE).status_code == 200
    assert not [r for r in fake.requests[asked:] if "/connections/" in r.url.path]
    assert _banks(client.get("/api/ledgersync/status").json()["accounts"]) == named


@pytest.mark.parametrize(
    "answer",
    [
        refusal(503),
        httpx.ReadTimeout("no answer"),
        {"id": CONNECTION, "status": "active"},
        {"id": CONNECTION, "status": "active", "institution": None},
        {"id": CONNECTION, "status": "active", "institution": {"name": 7}},
    ],
)
def test_a_bank_that_cannot_be_named_holds_nothing_up(client, fake, answer):
    _two_banks(fake)
    fake.answers["GET", BANK] = answer
    named = {ACCOUNT: None, SECOND: "Second Bank", "acc_loan": None}
    assert _banks(connect(client)["accounts"]) == named
    r = client.post("/api/ledgersync/refresh")
    assert r.status_code == 200 and _banks(r.json()["accounts"]) == named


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


# ---- add a bank, fix a connection (#2030) -----------------------------------

BANK_LINK = "/v3/client-token/bank-link"
FIX_LINK = f"/v3/client-token/connections/{CONNECTION}/fix-link"


def link_address():
    """An address like the ones LedgerSync gives, made for this run."""
    return f"https://link.example.test/s/{secrets.token_urlsafe(24)}"


def link_answer(url, **more):
    return {"url": url, "expires_at": "2026-08-01T04:00:00Z", **more}


def _every_row(db_session):
    """Every row of every table, as text."""
    from app.database import Base

    db_session.expire_all()
    return "\n".join(
        repr(tuple(row))
        for _, table in sorted(Base.metadata.tables.items())
        for row in db_session.execute(table.select())
    )


def test_add_a_bank_asks_for_a_new_link_each_time_with_no_body(client, fake):
    connect(client)
    first, second = link_address(), link_address()
    answers = [link_answer(first), link_answer(second)]
    fake.answers["POST", BANK_LINK] = lambda request: answers.pop(0)
    for url in (first, second):
        r = client.post("/api/ledgersync/bank-link")
        assert r.status_code == 200, r.text
        # the address and nothing else, and no copy kept on the way
        assert r.json() == {"url": url}
        assert r.headers["Cache-Control"] == "no-store"
    asked = fake.made("POST", BANK_LINK)
    assert len(asked) == 2
    for request in asked:
        # Fake has already checked the bearer token is the client's own
        assert request.headers["Content-Length"] == "0" and request.content == b""
    # the plain function a script calls, given the token
    fake.answers["POST", BANK_LINK] = link_answer(first)
    assert ledgersync.bank_link(TOKEN) == {
        "url": first,
        "expires_at": "2026-08-01T04:00:00Z",
    }


@pytest.mark.parametrize(
    "source, moved",
    [("TEST", False), ("test", False), ("", False), (None, False), ("MX", True)],
)
def test_fix_a_connection_says_when_the_bank_will_come_back_as_new_accounts(
    client, fake, source, moved
):
    connect(client)
    url = link_address()
    fake.answers["POST", FIX_LINK] = httpx.Response(
        201, json=link_answer(url, source=source)
    )
    r = client.post(f"/api/ledgersync/connections/{CONNECTION}/fix-link")
    assert r.status_code == 200, r.text
    assert r.json() == {"url": url, "moved": moved}
    assert r.headers["Cache-Control"] == "no-store"
    (request,) = fake.made("POST", FIX_LINK)
    assert request.headers["Content-Length"] == "0" and request.content == b""
    link = ledgersync.fix_link(TOKEN, CONNECTION)
    assert (link["url"], link["moved"]) == (url, moved)


def test_the_provider_is_the_one_named_in_the_connection_id(fake):
    assert ledgersync.provider_of(FINICITY_CONNECTION) == "FINICITY"
    assert ledgersync.provider_of(PLAIN_CONNECTION) == ""
    assert ledgersync.provider_of("") == ""
    moved = f"/v3/client-token/connections/{FINICITY_CONNECTION}/fix-link"
    fake.answers["POST", moved] = link_answer(link_address(), source="MX")
    assert ledgersync.fix_link(TOKEN, FINICITY_CONNECTION)["moved"] is True
    fake.answers["POST", moved] = link_answer(link_address(), source="Finicity")
    assert ledgersync.fix_link(TOKEN, FINICITY_CONNECTION)["moved"] is False
    # an id that names no provider says nothing either way
    plain = f"/v3/client-token/connections/{PLAIN_CONNECTION}/fix-link"
    fake.answers["POST", plain] = link_answer(link_address(), source="MX")
    assert ledgersync.fix_link(TOKEN, PLAIN_CONNECTION)["moved"] is False


def test_a_bank_not_on_the_list_is_not_asked_about(client, fake):
    connect(client)
    for unknown in ("con_OTHER_9", "con_TEST_1x"):
        r = client.post(f"/api/ledgersync/connections/{unknown}/fix-link")
        assert r.status_code == 404 and "Refresh accounts" in r.json()["detail"]
    assert not [r for r in fake.requests if r.url.path.endswith("/fix-link")]


def test_a_link_needs_a_connection(client, fake):
    for path in ("bank-link", f"connections/{CONNECTION}/fix-link"):
        r = client.post(f"/api/ledgersync/{path}")
        assert r.status_code == 400 and "not connected" in r.json()["detail"]
    assert fake.requests == []


@pytest.mark.parametrize(
    "answer, words",
    [
        # LedgerSync's sentence is written for the person: it is the one shown
        (refusal(429, "rate_limit_exceeded", SAYS_ITSELF), SAYS_ITSELF),
        (refusal(409, "connection_not_fixable", SAYS_ITSELF), SAYS_ITSELF),
        (refusal(403, "forbidden", SAYS_ITSELF), SAYS_ITSELF),
        (refusal(401, "revoked_api_key", SAYS_ITSELF), SAYS_ITSELF),
        (refusal(500, "server_error", SAYS_ITSELF), SAYS_ITSELF),
        # ...and ours where it sent none
        (
            httpx.Response(429, headers={"Retry-After": "90"}, json={}),
            "request limit is reached. Try again in 90 seconds",
        ),
        (refusal(404, "not_found"), "no longer has what was asked for"),
        (httpx.Response(503, text="not json"), "Try again later"),
        (httpx.ReadTimeout("no answer"), "Could not reach LedgerSync"),
        (httpx.Response(200, text="not json"), "unreadable"),
        (httpx.Response(200, json={"expires_at": "x"}), "unreadable"),
        (httpx.Response(200, json={"url": "http://link.example.test/s"}), "unreadable"),
        (httpx.Response(200, json={"url": "javascript:alert(1)"}), "unreadable"),
        (httpx.Response(200, json={"url": "https://"}), "unreadable"),
        (httpx.Response(200, json={"url": "https://a.example.test/ b"}), "unreadable"),
        (httpx.Response(200, json={"url": ["https://a.example.test"]}), "unreadable"),
    ],
)
def test_a_refused_link_shows_ledgersyncs_sentence_and_is_not_asked_again(
    client, db_session, fake, answer, words
):
    connect(client)
    for upstream, path in (
        (BANK_LINK, "bank-link"),
        (FIX_LINK, f"connections/{CONNECTION}/fix-link"),
    ):
        fake.answers["POST", upstream] = answer
        r = client.post(f"/api/ledgersync/{path}")
        assert r.status_code == 502, r.text
        assert words in r.json()["detail"] and TOKEN not in r.text
        # once: every asking counts against the hour's ten
        assert len(fake.made("POST", upstream)) == 1
    assert fake.waits == []
    assert stored(db_session) == TOKEN


def test_the_link_is_in_no_log_no_audit_row_and_no_setting(
    client, db_session, fake, caplog
):
    from app.models.audit import AuditLog

    connect(client)
    before = (
        db_session.query(Settings).count(),
        db_session.query(AuditLog).count(),
        _every_row(db_session),
    )
    secret_part = secrets.token_urlsafe(24)
    url = f"https://link.example.test/s/{secret_part}?k={secret_part}"
    fake.answers["POST", BANK_LINK] = link_answer(url)
    fake.answers["POST", FIX_LINK] = link_answer(url, source="MX")
    with caplog.at_level(logging.DEBUG):
        assert client.post("/api/ledgersync/bank-link").json()["url"] == url
        r = client.post(f"/api/ledgersync/connections/{CONNECTION}/fix-link")
        assert r.json() == {"url": url, "moved": True}
        # a refused asking after it logs its trace id, as every call does
        fake.answers["POST", BANK_LINK] = refusal(500, "server_error")
        assert client.post("/api/ledgersync/bank-link").status_code == 502
        # and the feed goes on as before
        assert client.post("/api/ledgersync/refresh").status_code == 200
        assert client.get("/api/ledgersync/status?check=true").status_code == 200
    for record in caplog.records:
        assert secret_part not in record.getMessage()
        assert secret_part not in repr(record.args)
    assert secret_part not in caplog.text
    after = _every_row(db_session)
    assert secret_part not in after and "link.example.test" not in after
    # nothing was written at all: no setting, no audit row
    assert (
        db_session.query(Settings).count(),
        db_session.query(AuditLog).count(),
    ) == before[:2]
    assert after == before[2]
    assert secret_part not in json.dumps(client.get("/api/settings").json())
    assert secret_part not in client.get("/api/audit").text


@pytest.mark.parametrize(
    "connection, repair, words",
    [
        ({"status": "active"}, None, None),
        ({"status": "initiated"}, None, None),
        ({"status": "requires_action"}, "fix", "needs you to sign in again"),
        (
            {"status": "requires_action", "last_error": {"is_user_actionable": True}},
            "fix",
            "needs you to sign in again",
        ),
        ({"status": "disconnected"}, "fix", "needs you to sign in again"),
        (
            {"status": "requires_action", "last_error": {"is_user_actionable": False}},
            "call_bank",
            "needs you to act at the bank itself: call the bank first",
        ),
        ({"status": "failed"}, "bank_down", "is not answering right now"),
    ],
)
def test_each_status_says_what_the_bank_needs_and_only_a_sign_in_offers_fix(
    client, db_session, bank, fake, connection, repair, words
):
    fake.answers["GET", BANK] = {
        "id": CONNECTION,
        "institution": {"name": "Prairie Bank"},
        **connection,
    }
    fake.answers["GET", ACCOUNTS] = page(account(), account(id=SECOND))
    # nothing is mapped: the bank is still listed once, from the last reading
    connect(client)
    expected = (
        []
        if repair is None
        else [
            {
                "connection_id": CONNECTION,
                "bank": "Prairie Bank",
                "repair": repair,
                "text": f"Prairie Bank {words}",
            }
        ]
    )

    def banks(r):
        assert r.status_code == 200, r.text
        return [
            {**b, "text": b["text"][: len(f"Prairie Bank {words}")]}
            for b in r.json()["banks"]
        ]

    assert banks(client.get("/api/ledgersync/status")) == expected
    assert banks(client.post("/api/ledgersync/refresh")) == expected
    # a sync reads no bank and keeps what the last Refresh read of it
    client.post("/api/ledgersync/map", json={"mapping": {ACCOUNT: bank.id}})
    assert client.post("/api/ledgersync/sync", json=SINCE).status_code == 200
    assert banks(client.get("/api/ledgersync/status")) == expected
    # the page's own question says what the bank says this moment...
    fake.answers["GET", BANK] = {"id": CONNECTION, "status": "disconnected"}
    (now,) = client.get("/api/ledgersync/status?check=true").json()["banks"]
    assert (now["repair"], now["bank"]) == ("fix", "Prairie Bank")
    # ...and a bank that is well again drops off at once
    fake.answers["GET", BANK] = {"id": CONNECTION, "status": "active"}
    assert client.get("/api/ledgersync/status?check=true").json()["banks"] == []
    assert client.post("/api/ledgersync/refresh").json()["banks"] == []
    assert client.get("/api/ledgersync/status").json()["banks"] == []
    cached = json.loads(get_setting_raw(db_session, "ledgersync_accounts_cache"))
    assert all("repair" not in a for a in cached)


def test_the_notice_away_from_the_button_says_where_the_button_is(client, bank, fake):
    fake.answers["GET", BANK] = {
        "id": CONNECTION,
        "status": "disconnected",
        "institution": {"name": "Prairie Bank"},
    }
    connect_and_map(client, bank)
    status = client.get("/api/ledgersync/status?check=true").json()
    (line,), (row,) = status["notices"], status["banks"]
    # the setup tells the two apart by this: it says the sentence once
    assert line.startswith(row["text"])
    assert line.endswith(
        "An administrator starts the sign-in with Fix this connection, in "
        "Settings → Connections → Bank Feeds."
    )
    assert "at LedgerSync, not here" not in line


def test_only_an_administrator_asks_for_a_link_and_no_api_token_does(
    client, db_session, fake
):
    from fastapi.testclient import TestClient

    from app.main import app
    from tests.test_rbac_users import _login_as, _mk_user

    connect(client)
    paths = ("bank-link", f"connections/{CONNECTION}/fix-link")
    url = link_address()
    fake.answers["POST", BANK_LINK] = link_answer(url)
    fake.answers["POST", FIX_LINK] = link_answer(url, source="TEST")
    # a token is never an administrator, so none is given a link
    made = client.post("/api/tokens", json={"label": "books", "role": "bookkeeper"})
    assert made.status_code in (200, 201), made.text
    with_token = TestClient(app)
    with_token.headers["Authorization"] = f"Bearer {made.json()['token']}"
    for path in paths:
        r = with_token.post(f"/api/ledgersync/{path}")
        assert r.status_code == 403, (path, r.text)
        assert url not in r.text
    password = secrets.token_urlsafe(18)
    for role in ("bookkeeper", "accountant", "readonly"):
        _mk_user(db_session, role, password, role)
        _login_as(client, role, password)
        for path in paths:
            r = client.post(f"/api/ledgersync/{path}")
            assert r.status_code == 403, (role, path)
            assert url not in r.text
    assert not [r for r in fake.requests if r.url.path.endswith("-link")]
    _mk_user(db_session, "boss", password, "admin")
    _login_as(client, "boss", password)
    for path in paths:
        assert client.post(f"/api/ledgersync/{path}").json()["url"] == url
