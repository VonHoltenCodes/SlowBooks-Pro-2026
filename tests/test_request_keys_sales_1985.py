"""A new invoice, a new credit memo and a credit application honor an
Idempotency-Key the way a payment does (#1985).

A program that works offline queues what it made and sends it again after a
dropped connection. With the header, the same key and body answer with the
first record and make nothing more; the same key with another body is
refused; and no header is an ordinary POST, as before. The key is the
route's own, and is not kept apart by who sent it: that is the rule the
payment routes already had.
"""

import secrets

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.credit_memos import CreditApplication, CreditMemo
from app.models.invoices import Invoice
from app.models.request_keys import RequestKey
from app.models.transactions import Transaction


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _key():
    return {"Idempotency-Key": "route-" + secrets.token_hex(8)}


def _invoice_body(customer_id, rate="120.00", **more):
    return {
        "customer_id": customer_id,
        "date": "2026-11-03",
        "lines": [{"description": "Two cases, delivered", "quantity": 2, "rate": rate}],
        **more,
    }


def _memo_body(customer_id, rate=30, **more):
    return {
        "customer_id": customer_id,
        "date": "2026-11-04",
        "tax_rate": 0,
        "lines": [{"description": "One case, damaged", "quantity": 1, "rate": rate}],
        **more,
    }


def _program(client, label):
    """A program holding a Bookkeeper token of its own."""
    made = client.post("/api/tokens", json={"label": label, "role": "bookkeeper"})
    assert made.status_code == 201, made.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {made.json()['token']}"
    return c


def _made(r, status=201):
    assert r.status_code == status, r.text
    return r.json()


# ── invoices ────────────────────────────────────────────────────────────


def test_the_same_key_and_body_makes_one_invoice(client, db_session, seed_customer):
    key = _key()
    body = _invoice_body(seed_customer.id)
    first = client.post("/api/invoices", json=body, headers=key)
    again = client.post("/api/invoices", json=body, headers=key)
    assert _made(again) == _made(first)
    assert again.headers.get("X-Replayed") == "true"
    assert "X-Replayed" not in first.headers
    # every keyed answer names the key it was made or replayed under
    assert first.headers.get("Idempotency-Key") == key["Idempotency-Key"]
    assert again.headers.get("Idempotency-Key") == key["Idempotency-Key"]
    assert db_session.query(Invoice).count() == 1
    assert db_session.query(Transaction).filter_by(source_type="invoice").count() == 1
    row = db_session.query(RequestKey).one()
    assert (row.route, row.key) == ("POST /api/invoices", key["Idempotency-Key"])
    assert row.status_code == 201 and row.actor


def test_an_invoice_respelled_is_the_same_request(client, db_session, seed_customer):
    key = _key()
    first = client.post(
        "/api/invoices", json=_invoice_body(seed_customer.id), headers=key
    )
    respelled = {
        "lines": [
            {"rate": 120, "quantity": "2.0", "description": "Two cases, delivered"}
        ],
        "date": "2026-11-03",
        "customer_id": seed_customer.id,
    }
    again = client.post("/api/invoices", json=respelled, headers=key)
    assert _made(again)["id"] == _made(first)["id"]
    assert db_session.query(Invoice).count() == 1


def test_an_invoice_key_with_another_body_is_refused(client, db_session, seed_customer):
    key = _key()
    _made(
        client.post("/api/invoices", json=_invoice_body(seed_customer.id), headers=key)
    )
    other = client.post(
        "/api/invoices", json=_invoice_body(seed_customer.id, "95.00"), headers=key
    )
    assert other.status_code == 409, other.text
    assert "already used for a different request" in other.json()["detail"]
    assert other.json()["detail"].endswith("Use a new key for a new invoice.")
    assert db_session.query(Invoice).count() == 1


def test_invoices_with_new_keys_or_none_are_each_made(
    client, db_session, seed_customer
):
    body = _invoice_body(seed_customer.id)
    a = _made(client.post("/api/invoices", json=body, headers=_key()))
    b = _made(client.post("/api/invoices", json=body, headers=_key()))
    plain = client.post("/api/invoices", json=body)
    c = _made(plain)
    assert len({a["id"], b["id"], c["id"]}) == 3
    assert "Idempotency-Key" not in plain.headers
    assert db_session.query(RequestKey).count() == 2


def test_a_refused_invoice_keeps_no_key(client, db_session, seed_customer):
    key = _key()
    missing = client.post("/api/invoices", json=_invoice_body(987654), headers=key)
    assert missing.status_code == 404, missing.text
    assert db_session.query(RequestKey).count() == 0
    # corrected, the same key goes through
    _made(
        client.post("/api/invoices", json=_invoice_body(seed_customer.id), headers=key)
    )
    assert db_session.query(Invoice).count() == 1


def test_a_malformed_key_is_refused_and_no_invoice_is_made(
    client, db_session, seed_customer
):
    r = client.post(
        "/api/invoices",
        json=_invoice_body(seed_customer.id),
        headers={"Idempotency-Key": "two words"},
    )
    assert r.status_code == 400, r.text
    assert db_session.query(Invoice).count() == 0


# ── credit memos ────────────────────────────────────────────────────────


def test_the_same_key_and_body_makes_one_credit_memo(client, db_session, seed_customer):
    key = _key()
    body = _memo_body(seed_customer.id)
    first = client.post("/api/credit-memos", json=body, headers=key)
    # the quantity left out the second time: the default is the same request
    respelled = _memo_body(seed_customer.id, rate=30.0)
    del respelled["lines"][0]["quantity"]
    again = client.post("/api/credit-memos", json=respelled, headers=key)
    assert _made(again) == _made(first)
    assert again.headers.get("X-Replayed") == "true"
    assert first.headers.get("Idempotency-Key") == key["Idempotency-Key"]
    assert db_session.query(CreditMemo).count() == 1
    assert (
        db_session.query(Transaction).filter_by(source_type="credit_memo").count() == 1
    )
    row = db_session.query(RequestKey).one()
    assert (row.route, row.status_code) == ("POST /api/credit-memos", 201)


def test_a_credit_memo_key_with_another_body_is_refused(
    client, db_session, seed_customer
):
    key = _key()
    _made(
        client.post("/api/credit-memos", json=_memo_body(seed_customer.id), headers=key)
    )
    other = client.post(
        "/api/credit-memos", json=_memo_body(seed_customer.id, 45), headers=key
    )
    assert other.status_code == 409, other.text
    assert other.json()["detail"].endswith("Use a new key for a new credit memo.")
    assert db_session.query(CreditMemo).count() == 1


def test_a_credit_memo_with_no_key_is_made_each_time(client, db_session, seed_customer):
    body = _memo_body(seed_customer.id)
    a = _made(client.post("/api/credit-memos", json=body))
    b = _made(client.post("/api/credit-memos", json=body))
    assert a["id"] != b["id"]
    assert db_session.query(RequestKey).count() == 0


# ── applying a credit ───────────────────────────────────────────────────


def _invoice_and_memo(client, customer_id):
    inv = _made(client.post("/api/invoices", json=_invoice_body(customer_id)))
    memo = _made(client.post("/api/credit-memos", json=_memo_body(customer_id)))
    return inv, memo


def test_a_credit_applied_twice_with_one_key_is_applied_once(
    client, db_session, seed_customer
):
    inv, memo = _invoice_and_memo(client, seed_customer.id)
    key = _key()
    apply = f"/api/credit-memos/{memo['id']}/apply"
    body = {"invoice_id": inv["id"], "amount": 10}
    first = client.post(apply, json=body, headers=key)
    again = client.post(apply, json={**body, "amount": 10.0}, headers=key)
    assert _made(again, 200) == _made(first, 200)
    assert again.headers.get("X-Replayed") == "true"
    assert db_session.query(CreditApplication).count() == 1
    assert (
        _made(client.get(f"/api/invoices/{inv['id']}"), 200)["balance_due"] == "230.00"
    )
    # without the key the same body is a second application, as before
    _made(client.post(apply, json=body), 200)
    assert db_session.query(CreditApplication).count() == 2


def test_an_application_key_with_another_amount_is_refused(
    client, db_session, seed_customer
):
    inv, memo = _invoice_and_memo(client, seed_customer.id)
    key = _key()
    apply = f"/api/credit-memos/{memo['id']}/apply"
    _made(
        client.post(apply, json={"invoice_id": inv["id"], "amount": 10}, headers=key),
        200,
    )
    other = client.post(
        apply, json={"invoice_id": inv["id"], "amount": 12}, headers=key
    )
    assert other.status_code == 409, other.text
    assert other.json()["detail"].endswith(
        "Use a new key for a new credit application."
    )
    assert db_session.query(CreditApplication).count() == 1


def test_an_application_key_belongs_to_its_credit_memo(
    client, db_session, seed_customer
):
    """The same key on another credit memo is another request."""
    inv, memo = _invoice_and_memo(client, seed_customer.id)
    second = _made(client.post("/api/credit-memos", json=_memo_body(seed_customer.id)))
    key = _key()
    body = {"invoice_id": inv["id"], "amount": 10}
    _made(
        client.post(f"/api/credit-memos/{memo['id']}/apply", json=body, headers=key),
        200,
    )
    other = client.post(
        f"/api/credit-memos/{second['id']}/apply", json=body, headers=key
    )
    assert _made(other, 200) and "X-Replayed" not in other.headers
    assert db_session.query(CreditApplication).count() == 2


# ── the key and who sent it ─────────────────────────────────────────────


def test_a_key_is_the_route_s_own(client, db_session, seed_customer):
    """One key on a new invoice and on a new credit memo is two requests."""
    key = _key()
    _made(
        client.post("/api/invoices", json=_invoice_body(seed_customer.id), headers=key)
    )
    memo = client.post(
        "/api/credit-memos", json=_memo_body(seed_customer.id), headers=key
    )
    assert _made(memo) and "X-Replayed" not in memo.headers
    assert {r.route for r in db_session.query(RequestKey)} == {
        "POST /api/invoices",
        "POST /api/credit-memos",
    }


def test_two_callers_with_keys_of_their_own_each_make_an_invoice(
    client, db_session, seed_customer
):
    first, second = _program(client, "truck one"), _program(client, "truck two")
    body = _invoice_body(seed_customer.id)
    a = _made(first.post("/api/invoices", json=body, headers=_key()))
    b = _made(second.post("/api/invoices", json=body, headers=_key()))
    assert a["id"] != b["id"]
    assert db_session.query(Invoice).count() == 2
    actors = {r.actor for r in db_session.query(RequestKey)}
    assert len(actors) == 2, actors


def test_one_key_from_two_callers_is_one_request_as_on_payments(
    client, db_session, seed_customer
):
    """A key is kept by route and key, with the sender recorded beside it,
    as the payment routes keep theirs: two programs that send one key are
    read as one request sent twice. The second, with another body, is
    refused and told to use a new key; nothing of its own is ever answered
    with the first one's record. A program makes its keys so that no other
    makes the same (a random one, or its own name in front)."""
    first, second = _program(client, "truck one"), _program(client, "truck two")
    key = _key()
    a = _made(
        first.post("/api/invoices", json=_invoice_body(seed_customer.id), headers=key)
    )
    other = second.post(
        "/api/invoices", json=_invoice_body(seed_customer.id, "64.00"), headers=key
    )
    assert other.status_code == 409, other.text
    same = second.post(
        "/api/invoices", json=_invoice_body(seed_customer.id), headers=key
    )
    assert _made(same)["id"] == a["id"] and same.headers["X-Replayed"] == "true"
    assert db_session.query(Invoice).count() == 1
    assert db_session.query(RequestKey).one().actor
