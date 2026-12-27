"""A key, a token or a payment page's address is not said back.

The places a credential could come back out by a side door: Stripe's own
sentence for a key it refuses (it quotes the key's first characters and its
last four) carried into the log with a traceback; the last lines of that
log in a support request, which any signed-in role can ask for; the access
log's line for a page opened by its token; a refusal that echoed what it
was sent; the publishable key's box, which is stored and shown in the
clear, taking a secret key typed there by mistake; and a printed page drawn
from the settings as they are stored.
"""

import logging
import secrets

import pytest
import stripe as stripe_sdk

from app.models.settings import Settings
from app.models.stripe_invoices import UNKNOWN, StripeInvoice
from app.services import access_log, pdf_service, stripe_invoicing
from app.services.payments import stripe as pay_online
from app.services.settings_service import (
    SECRET_PLACEHOLDER,
    get_setting_raw,
    set_setting,
)
from app.services.support_diagnostics import redact
from tests.stripe_double import make_key, stripe_fixture  # noqa: F401
from tests import test_ledgersync
from tests.test_ledgersync import ACCOUNTS, account, connect_and_map
from tests.test_ledgersync import page as listed
from tests.test_stripe_invoicing_1692 import (  # noqa: F401
    customer,
    goods,
    invoice,
    labor,
)

# LedgerSync as the feed's own tests stand it up, and a bank account to map
fake = test_ledgersync.fake
bank = test_ledgersync.bank


def a_key(kind="sk", mode="live"):
    return f"{kind}_{mode}_" + secrets.token_urlsafe(24).replace("-", "a")


def as_stripe_quotes_it(key):
    """A refused key the way Stripe's sentence repeats it."""
    return key[:8] + "*" * 20 + key[-4:]


def refusal_of(key):
    return stripe_sdk.AuthenticationError(
        f"Invalid API Key provided: {as_stripe_quotes_it(key)}",
        http_status=401,
        code="api_key_invalid",
    )


@pytest.fixture
def pay_online_on(db_session, seed_accounts):
    key = a_key()
    set_setting(db_session, "stripe_enabled", "true")
    set_setting(db_session, "stripe_secret_key", key)
    db_session.commit()
    return key


def _nowhere(key, *texts):
    for text in texts:
        assert key not in text
        assert key[-4:] not in text
        assert as_stripe_quotes_it(key) not in text


# ── Stripe's sentence for a refused key ──────────────────────────────


def test_a_refused_key_at_checkout_is_answered_in_our_words(
    client, unauthed_client, pay_online_on, invoice, monkeypatch, caplog  # noqa: F811
):
    key = pay_online_on

    def refused(**_):
        raise refusal_of(key)

    monkeypatch.setattr(stripe_sdk.checkout.Session, "create", refused)
    token = client.get(f"/api/invoices/{invoice['id']}").json()["payment_token"]
    with caplog.at_level(logging.DEBUG):
        r = unauthed_client.post(
            "/api/payments/stripe/create-checkout-session",
            json={"payment_token": token},
        )
    assert r.status_code == 502, r.text
    assert "Stripe could not open a checkout" in r.json()["detail"]
    said = "\n".join(
        rec.getMessage() + (rec.exc_text or "") + str(rec.exc_info or "")
        for rec in caplog.records
    )
    assert "Stripe checkout failed (HTTP 401, api_key_invalid)" in said
    _nowhere(key, r.text, said)


def test_a_refused_key_when_asking_about_a_payment(
    client, db_session, pay_online_on, invoice, monkeypatch, caplog  # noqa: F811
):
    key = pay_online_on
    from app.models.invoices import Invoice

    row = db_session.query(Invoice).filter(Invoice.id == invoice["id"]).one()
    row.checkout_provider = "stripe"
    row.checkout_external_id = "cs_" + secrets.token_hex(8)
    db_session.commit()

    def refused(*_, **__):
        raise refusal_of(key)

    monkeypatch.setattr(stripe_sdk.checkout.Session, "retrieve", refused)
    with caplog.at_level(logging.DEBUG):
        r = client.post(f"/api/payments/stripe/check-status/{invoice['id']}")
    assert r.status_code == 502, r.text
    said = "\n".join(rec.getMessage() + (rec.exc_text or "") for rec in caplog.records)
    assert "Stripe checkout lookup failed (HTTP 401, api_key_invalid)" in said
    _nowhere(key, r.text, said)


def test_a_fee_lookup_that_fails_logs_no_part_of_the_key(monkeypatch, caplog):
    key = a_key()

    def refused(*_, **__):
        raise refusal_of(key)

    monkeypatch.setattr(stripe_sdk.PaymentIntent, "retrieve", refused)
    settings = {
        "stripe_secret_key": key,
        "stripe_clearing_enabled": "true",
        "stripe_clearing_account_id": "1",
        "stripe_fee_account_id": "2",
    }
    with caplog.at_level(logging.DEBUG):
        fee = pay_online.StripeProvider()._maybe_fee(
            {"payment_intent": "pi_" + secrets.token_hex(8)}, settings
        )
    assert fee is None
    said = "\n".join(rec.getMessage() + (rec.exc_text or "") for rec in caplog.records)
    assert "Stripe fee lookup failed (HTTP 401, api_key_invalid)" in said
    _nowhere(key, said)


def test_an_error_code_is_carried_only_if_it_reads_as_one():
    odd = stripe_sdk.APIError("x", http_status=500, code="not a code " + a_key())
    assert str(pay_online._in_our_words(odd, "checkout")) == (
        "Stripe checkout failed (HTTP 500)"
    )
    bare = stripe_sdk.APIConnectionError("could not connect")
    assert str(pay_online._in_our_words(bare, "checkout")) == (
        "Stripe checkout failed (APIConnectionError)"
    )


# ── a support request's log lines ────────────────────────────────────


@pytest.mark.parametrize(
    "kind", ["sk_live", "sk_test", "rk_live", "rk_test", "pk_live", "whsec", "sbp"]
)
def test_a_support_request_carries_no_key(kind):
    # an API token of ours is sbp_ and 43 characters
    body = secrets.token_urlsafe(32 if kind == "sbp" else 24).replace("-", "a")
    key = f"{kind}_{body}"
    line = f"AuthenticationError: Invalid API Key provided: {key} (and so on)"
    out = redact(line)
    assert key not in out and body not in out and "[key]" in out
    assert out.endswith("(and so on)")
    if kind.startswith(("sk", "rk")):
        quoted = as_stripe_quotes_it(key)
        assert key[-4:] not in redact(f"Invalid API Key provided: {quoted}")


def test_a_support_request_carries_no_other_credential():
    word = secrets.token_urlsafe(32).replace("-", "a").replace("_", "b")
    for line in (
        f"anthropic.AuthenticationError: invalid x-api-key sk-ant-{word}",
        f"openai: Incorrect API key provided: sk-proj-{word}",
        f"mercury 401 for secret-token:mercury_production_{word}",
        f"GET https://user{word}:pass{word}@bridge.example/simplefin/accounts",
        f"POST /oauth?token={word}&client_secret={word}&state=ok",
        f"refused: access_token={word}",
        f"Authorization: Bearer {word}",
    ):
        assert word not in redact(line), line
    assert redact(f"/oauth?token={word}&state=ok").endswith("&state=ok")


def test_a_support_request_carries_no_token_pages_address():
    token = secrets.token_urlsafe(32)
    for page in ("pay", "portal", "print"):
        line = f'127.0.0.1:5 - "GET /{page}/{token}?status=success HTTP/1.1" 200'
        out = redact(line)
        assert token not in out
        assert f"/{page}/[link]?status=success" in out
        assert token not in redact(f"opened https://books.example/{page}/{token}")
        assert token not in redact(f"/{page}/{token}")


@pytest.mark.parametrize(
    "line",
    [
        '"GET /api/invoices/12 HTTP/1.1" 200',
        "sqlite3.OperationalError: no such table: sbp_cash_ledger",
        "DROP VIEW IF EXISTS sbp_vendor_credit_remaining",
        "HTTPException: Invalid bearer credentials",
        '"GET /static/portal/portal_main.js HTTP/1.1" 200',
        "TemplateNotFound: /home/u/print/templates_local/invoice_custom.html",
        "the key=value pairs were read",
    ],
)
def test_a_support_request_leaves_ordinary_lines_to_read(line):
    assert redact(line) == line


def test_a_support_request_carries_nothing_of_a_statement_or_check_image(
    client, bank, fake, caplog  # noqa: F811
):
    """The log lines a sync of statements and check images writes, which a
    support request then carries: the kind of call and its status, never a
    payee, a check or account number, or a file's bytes."""
    from tests.test_ledgersync import (
        CHECKS,
        DOCUMENTS,
        PDF_BYTES,
        STATEMENTS,
        check,
        check_file,
        documents_account,
        refusal,
        statement,
        statement_file,
        the_file,
    )

    payee = "Private Payee " + secrets.token_hex(4)
    number = "".join(secrets.choice("0123456789") for _ in range(12))
    fake.answers["GET", ACCOUNTS] = listed(account(), documents_account(mask=number))
    fake.answers["GET", STATEMENTS] = listed(statement())
    fake.answers["GET", statement_file()] = the_file(PDF_BYTES, "application/pdf")
    fake.answers["GET", CHECKS] = listed(
        check(1, pay_to=payee, check_number=number, description=f"ACCT {number}"),
        check(2, pay_to=payee, check_number=number),
    )
    # one image that is not an image, one LedgerSync refuses
    fake.answers["GET", check_file(2)] = the_file(payee.encode(), "image/png")
    fake.answers["GET", check_file(1)] = refusal(503)
    connect_and_map(client, bank)
    r = client.post(
        "/api/ledgersync/documents/link", json={"mapping": {DOCUMENTS: bank.id}}
    )
    assert r.status_code == 200, r.text
    with caplog.at_level(logging.DEBUG):
        r = client.post("/api/ledgersync/sync", json={"since": "2026-08-01"})
    assert r.status_code == 200, r.text
    brought = r.json()["documents"]
    assert brought["statements_kept"] == 1 and brought["refused"] == 1
    said = "\n".join(rec.getMessage() + (rec.exc_text or "") for rec in caplog.records)
    assert "LedgerSync check image download failed: HTTP 503" in said
    for text in (said, redact(said)):
        assert payee not in text and number not in text
    # nor what the person is told
    assert payee not in r.text and number not in r.text


# ── the access log ───────────────────────────────────────────────────


def test_the_access_log_does_not_keep_a_token_pages_address():
    token = secrets.token_urlsafe(24)
    assert access_log.masked(f"/pay/{token}") == "/pay/[link]"
    assert access_log.masked(f"/pay/{token}?status=success&provider=stripe") == (
        "/pay/[link]?status=success&provider=stripe"
    )
    assert access_log.masked(f"/portal/{token}/paystubs") == "/portal/[link]/paystubs"
    assert access_log.masked(f"/print/{token}") == "/print/[link]"
    # whatever follows the token, it is not kept
    assert access_log.masked(f"/pay/{token}/api/x") == "/pay/[link]/api/x"
    for kept in (
        "/",
        "/api/invoices/12",
        "/api/checks/print/12",
        "/static/js/app.js",
        "/static/portal/portal.js",
    ):
        assert access_log.masked(kept) == kept
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5", "GET", f"/pay/{token}", "1.1", 200),
        None,
    )
    assert (
        access_log.mask_token_addresses in logging.getLogger("uvicorn.access").filters
    )
    assert access_log.mask_token_addresses(record) is True
    assert token not in record.getMessage() and "/pay/[link]" in record.getMessage()


# ── a refusal does not echo a credential ─────────────────────────────


@pytest.mark.parametrize("shape", ["misspelled", "a list", "not text", "beside"])
def test_a_refused_connect_does_not_repeat_the_setup_token(client, shape):
    token = secrets.token_urlsafe(32)
    body = {
        "misspelled": {"setup_tokn": token},
        "a list": [token],
        "not text": {"setup_token": [token]},
        "beside": {"setup_token": token, "note": token},
    }[shape]
    r = client.post("/api/ledgersync/connect", json=body)
    assert r.status_code == 422, r.text
    assert token not in r.text
    # the refusal still says which field and why
    assert all(e.get("loc") and e.get("msg") for e in r.json()["detail"])


def test_a_credential_by_its_name_is_not_repeated_anywhere(client):
    token = secrets.token_urlsafe(32)
    r = client.post(
        "/api/customers",
        json={"api_token": token, "smtp_password": token, "stripe_secret_key": token},
    )
    assert r.status_code == 422, r.text
    assert token not in r.text
    # what is not a credential is still repeated, as before
    r = client.post("/api/customers", json={"name": {"first": "Dockside"}})
    assert r.status_code == 422 and "Dockside" in r.text


def test_which_names_are_a_credential():
    from app import main
    from app.services.settings_service import ENCRYPTED_SETTINGS_KEYS

    for name in (
        "password",
        "new_password",
        "setup_token",
        "payment_token",
        "api_key",
        "client_secret",
        "simplefin_access_url",
        *ENCRYPTED_SETTINGS_KEYS,
    ):
        assert main._is_credential(name), name
    # a key that is a name and not a secret, and a record's id
    for name in ("field_key", "action_key", "doc_key", "token_id", "name", "key"):
        assert not main._is_credential(name), name


def test_a_refused_save_of_settings_repeats_nothing(client):
    word = secrets.token_urlsafe(24)
    r = client.put("/api/settings", json=[{"some_setting": word}])
    assert r.status_code == 422, r.text
    assert word not in r.text


# ── the publishable key's box ────────────────────────────────────────


@pytest.mark.parametrize("kind", ["sk", "rk", "whsec"])
def test_the_publishable_key_box_refuses_a_secret_key(client, db_session, kind):
    wrong = "whsec_" + secrets.token_hex(16) if kind == "whsec" else a_key(kind)
    r = client.put("/api/settings", json={"stripe_publishable_key": wrong})
    assert r.status_code == 422, r.text
    assert "starts with pk_" in r.text
    assert wrong not in r.text and wrong[-6:] not in r.text
    db_session.expire_all()
    assert not get_setting_raw(db_session, "stripe_publishable_key")
    assert wrong not in client.get("/api/settings").text
    assert wrong not in client.get("/api/audit?table_name=settings&limit=500").text
    good = a_key("pk", "test")
    assert (
        client.put("/api/settings", json={"stripe_publishable_key": good}).status_code
        == 200
    )
    assert client.get("/api/settings").json()["stripe_publishable_key"] == good
    assert (
        client.put("/api/settings", json={"stripe_publishable_key": ""}).status_code
        == 200
    )


# ── a printed page ───────────────────────────────────────────────────


def test_a_printed_page_is_drawn_from_settings_with_no_credential():
    key = a_key()
    page = pdf_service._jinja_env.from_string(
        "{{ company.company_name }}|{{ company.stripe_secret_key }}|{{ company }}"
    )
    out = page.render(
        company={"company_name": "Harbor Light", "stripe_secret_key": key}
    )
    assert out.startswith(f"Harbor Light|{SECRET_PLACEHOLDER}|")
    assert key not in out


# ── a write that fails in the middle of a Stripe send ────────────────


def test_a_write_that_fails_mid_send_leaves_the_invoice_to_carry_on(
    client, db_session, stripe, invoice, monkeypatch, caplog  # noqa: F811
):
    stripe.key = make_key()
    r = client.put("/api/settings", json={"stripe_invoicing_key": stripe.key})
    assert r.status_code == 200, r.text

    def breaks(db, api, row, inv, at_stripe):
        # a second row of a key that may be there once: the write is refused,
        # and the session answers nothing more until it is rolled back
        db.add(Settings(key="stripe_invoicing_key", value="again"))
        db.flush()

    monkeypatch.setattr(stripe_invoicing, "settle_final", breaks)
    with caplog.at_level(logging.DEBUG):
        r = client.post(f"/api/stripe-invoicing/invoices/{invoice['id']}/send")
    assert r.status_code == 200, r.text
    db_session.expire_all()
    row = db_session.query(StripeInvoice).filter_by(invoice_id=invoice["id"]).one()
    assert row.state == UNKNOWN
    assert "stopped in the middle" in row.problem
    said = "\n".join(rec.getMessage() + (rec.exc_text or "") for rec in caplog.records)
    assert f"sending invoice {invoice['id']} through Stripe stopped" in said
