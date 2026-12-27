"""The restricted key for Stripe Invoicing never leaves the settings store
(#1692): not in the company's data in the clear, a backup, the accountant's
copy, an export, a log line, an error, the audit log, an API answer or an
assistant's tools; and only an administrator sets it."""

import json
import logging
import socket
import sqlite3

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from app.main import app
from app.services import stripe_invoicing
from app.services.api_packs import PACKS
from app.services.settings_service import get_setting_raw
from tests.stripe_double import make_key, stripe_fixture  # noqa: F401
from tests.test_stripe_invoicing_1692 import (  # noqa: F401
    customer,
    goods,
    invoice,
    labor,
    send,
)

NAME = "stripe_invoicing_key"
STARS = "********"


def save(client, key, **more):
    return client.put("/api/settings", json={NAME: key, **more})


def holds(haystack, key):
    """The key, or the part after rk_test_ that makes it one."""
    return key in haystack or key[8:] in haystack


@pytest.fixture
def key(client, stripe):
    """Saved the way a person saves it: the double answers to it."""
    stripe.key = make_key()
    assert save(client, stripe.key).status_code == 200
    return stripe.key


def token_client(client, role, **permissions):
    r = client.post(
        "/api/tokens", json={"label": f"t-{role}", "role": role, **permissions}
    )
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def test_the_settings_answer_says_only_that_one_is_saved(client, db_session, key):
    r = client.get("/api/settings")
    assert r.json()[NAME] == STARS and not holds(r.text, key)
    # the form sends the stars back with everything else, and changes nothing
    assert save(client, STARS, stripe_invoicing_enabled="true").status_code == 200
    assert get_setting_raw(db_session, NAME) == key
    r = client.get("/api/stripe-invoicing/status")
    assert r.json() == {"enabled": True, "key_mode": "test"}


@pytest.mark.parametrize("prefix", ["sk_live_", "sk_test_", "pk_live_", ""])
def test_another_kind_of_key_is_refused_without_repeating_it(
    client, db_session, stripe, prefix
):
    before = get_setting_raw(db_session, NAME)
    wrong = prefix + make_key()[8:]
    r = save(client, wrong)
    assert r.status_code == 422 and "restricted key" in r.text
    assert wrong[8:] not in r.text
    assert get_setting_raw(db_session, NAME) == before


def test_nothing_in_the_data_holds_it_in_the_clear(
    client, db_session, stripe, key, invoice  # noqa: F811
):
    """Every column of every row, which is what a backup and the company's
    file are made of; the audit log is one of the tables."""
    send(client, invoice)
    save(client, make_key())
    save(client, key)
    seen = 0
    for table in inspect(db_session.connection()).get_table_names():
        for row in db_session.execute(text(f'SELECT * FROM "{table}"')):
            seen += 1
            assert not holds(repr(tuple(row)), key), table
    assert seen > 100
    stored = db_session.execute(
        text("SELECT value FROM settings WHERE key = :k"), {"k": NAME}
    ).scalar()
    assert stored.startswith("fernet:")


def test_the_audit_log_tells_it_was_changed_and_not_to_what(client, key):
    r = client.get("/api/audit?table_name=settings&limit=200")
    assert r.status_code == 200 and NAME in r.text
    assert not holds(r.text, key)


def test_the_accountants_copy_is_made_without_it(tmp_path, key):
    from app.services.accountants_copy import _strip_owner

    path = tmp_path / "copy.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE settings (key TEXT, value TEXT)")
    conn.execute("INSERT INTO settings VALUES (?, ?)", (NAME, "fernet:whatever"))
    conn.commit()
    conn.close()
    names = ("copy_id", "token", "dividing_date", "made_at", "company_name")
    _strip_owner(path, {**{n: "x" for n in names}, "last_txn_id": 1})
    conn = sqlite3.connect(path)
    kept = {k for (k,) in conn.execute("SELECT key FROM settings")}
    conn.close()
    assert NAME not in kept and "company_name" in kept


def test_no_read_in_the_api_answers_with_it(
    client, stripe, key, invoice, monkeypatch  # noqa: F811
):
    """Every GET with nothing to fill in, the exports among them, asked by the
    administrator: who sees the most. An assistant's tools are these same
    routes, asked with a token that sees less. A PDF is compressed, so it
    could not be read here, and is drawn from the redacted settings."""

    really = socket.socket.connect

    def no_network(sock, address, *rest):
        # On Windows an event loop makes its own pair of sockets by
        # connecting one to the other on this machine; that is not a call
        # out, and each request here starts a loop.
        host = address[0] if isinstance(address, tuple) else address
        if host in ("127.0.0.1", "::1"):
            return really(sock, address, *rest)
        raise OSError("no network in this test")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    send(client, invoice)
    asked = 0
    for path, methods in client.get("/openapi.json").json()["paths"].items():
        if "get" not in methods or "{" in path or path.endswith("pdf"):
            continue
        r = client.get(path)
        asked += 1
        assert not holds(r.content.decode("utf-8", "replace"), key), path
    assert asked > 300
    r = client.get(f"/api/stripe-invoicing/invoices/{invoice['id']}")
    assert not holds(r.text, key)


def test_no_log_line_or_error_carries_it(
    client, db_session, stripe, key, invoice, caplog  # noqa: F811
):
    caplog.set_level(logging.DEBUG)
    quoted = f"Bad key {key} and also whsec_{key[8:]}"
    stripe.fail("POST", "/customers", 400, "odd", quoted)
    out = send(client, invoice)
    assert "Bad key [key] and also [key]" in out["problem"]
    for status in (401, 403, 429, 500):
        stripe.fail("POST", "/customers", status, "odd", quoted)
        assert not holds(json.dumps(send(client, invoice)), key)
        if status == 500:
            send(client, invoice, "cancel")
    api = stripe_invoicing.connection(db_session)
    assert not holds(repr(api), key)
    assert not holds(caplog.text, key)


def test_the_connection_check_names_what_is_missing(client, stripe, key):
    ok = client.post("/api/stripe-invoicing/check-connection")
    assert ok.json() == {
        "ok": True,
        "key_mode": "test",
        "problems": [],
        "registrations": ["IL"],
    }
    stripe.registrations.clear()
    stripe.tax_settings = {"status": "pending"}
    r = client.post("/api/stripe-invoicing/check-connection").json()
    assert not r["ok"] and len(r["problems"]) == 2
    stripe.fail("GET", "/settings", 403, "", f"key {key} may not")
    r = client.post("/api/stripe-invoicing/check-connection")
    assert "permission" in r.text and not holds(r.text, key)
    stripe.fail("GET", "/tax_rates", 403, "", f"{key}: 'rak_tax_rate_read' would do")
    r = client.post("/api/stripe-invoicing/check-connection")
    assert "(Stripe calls it tax_rate_read)" in r.text and not holds(r.text, key)


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_no_token_sets_it_or_reads_it(client, db_session, stripe, key, role):
    c = token_client(client, role)
    assert save(c, make_key()).status_code == 403
    assert c.post("/api/stripe-invoicing/check-connection").status_code == 403
    assert get_setting_raw(db_session, NAME) == key
    assert not holds(c.get("/api/settings").text, key)
    status = c.get("/api/stripe-invoicing/status")
    assert status.status_code == 200 and not holds(status.text, key)


@pytest.mark.parametrize("role", ["accountant", "readonly"])
def test_who_only_reads_sends_nothing_and_is_not_given_the_pay_page(
    client, stripe, key, invoice, role  # noqa: F811
):
    c = token_client(client, role)
    path = f"/api/stripe-invoicing/invoices/{invoice['id']}"
    for step in ("send", "check", "cancel"):
        assert c.post(f"{path}/{step}").status_code == 403
    assert stripe.invoices == {}
    assert send(client, invoice)["hosted_url"]
    seen = c.get(path).json()
    assert seen["state"] == "sent" and seen["hosted_url"] is None


def test_no_api_pack_reaches_it():
    for p in PACKS:
        for method, path in p.operations():
            assert not path.startswith("/api/stripe-invoicing"), p.key
            assert path != "/api/settings", p.key


def test_a_developer_sandbox_takes_no_live_key(
    client, db_session, stripe, invoice  # noqa: F811
):
    from app.seed.sandbox_books import SANDBOX_KEY
    from app.services.settings_service import set_setting

    set_setting(db_session, SANDBOX_KEY, "true")
    db_session.commit()
    assert save(client, make_key("live")).status_code == 200
    r = client.post(f"/api/stripe-invoicing/invoices/{invoice['id']}/send")
    assert r.status_code == 422 and "developer sandbox" in r.text
    assert stripe.requests == []
