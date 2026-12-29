"""A time entry honors an Idempotency-Key the way a payment does (#1897).

A program in the field that records hours and loses the answer sends the
request again. With the header, the same key and body answer with the first
entry and record nothing more, the same key with another body is refused,
a malformed key is refused, and no header is an ordinary POST, as before.
"""

import secrets

from app.models.request_keys import RequestKey
from app.models.time_entries import TimeEntry


def _key():
    return {"Idempotency-Key": "time-" + secrets.token_hex(8)}


def _employee(client):
    r = client.post(
        "/api/employees",
        json={
            "first_name": "Field",
            "last_name": "Hand",
            "pay_type": "hourly",
            "pay_rate": 30,
            "work_state": "IL",
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _body(employee_id, hours=8, **more):
    return {
        "employee_id": employee_id,
        "date": "2026-12-14",
        "hours_regular": hours,
        **more,
    }


def test_the_same_key_and_body_records_one_entry(client, db_session, seed_accounts):
    emp = _employee(client)
    key = _key()
    first = client.post("/api/time-entries", json=_body(emp), headers=key)
    assert first.status_code == 201, first.text
    again = client.post("/api/time-entries", json=_body(emp), headers=key)
    assert again.status_code == 201, again.text
    assert again.json() == first.json()
    assert again.headers.get("X-Replayed") == "true"
    assert "X-Replayed" not in first.headers
    # every keyed answer names the key it was recorded or replayed under
    assert first.headers.get("Idempotency-Key") == key["Idempotency-Key"]
    assert again.headers.get("Idempotency-Key") == key["Idempotency-Key"]
    assert db_session.query(TimeEntry).count() == 1
    row = db_session.query(RequestKey).one()
    assert row.route == "POST /api/time-entries"
    assert row.key == key["Idempotency-Key"]
    assert row.status_code == 201 and row.actor


def test_a_retry_spelled_another_way_is_the_same_request(
    client, db_session, seed_accounts
):
    emp = _employee(client)
    key = _key()
    first = client.post("/api/time-entries", json=_body(emp, 8), headers=key)
    assert first.status_code == 201, first.text
    # the fields in another order, and the defaults written out
    respelled = {
        "notes": None,
        "billable": False,
        "hours_overtime": 0,
        "hours_regular": 8.0,
        "date": "2026-12-14",
        "employee_id": emp,
    }
    again = client.post("/api/time-entries", json=respelled, headers=key)
    assert again.status_code == 201, again.text
    assert again.json()["id"] == first.json()["id"]
    assert db_session.query(TimeEntry).count() == 1


def test_the_same_key_with_another_body_is_refused(client, db_session, seed_accounts):
    emp = _employee(client)
    key = _key()
    assert (
        client.post("/api/time-entries", json=_body(emp, 8), headers=key).status_code
        == 201
    )
    other = client.post("/api/time-entries", json=_body(emp, 6), headers=key)
    assert other.status_code == 409, other.text
    assert "already used for a different request" in other.json()["detail"]
    assert other.json()["detail"].endswith("Use a new key for a new time entry.")
    assert db_session.query(TimeEntry).count() == 1
    assert db_session.query(TimeEntry).one().hours_regular == 8


def test_a_new_key_is_a_new_entry(client, db_session, seed_accounts):
    emp = _employee(client)
    a = client.post("/api/time-entries", json=_body(emp), headers=_key())
    b = client.post("/api/time-entries", json=_body(emp), headers=_key())
    assert a.status_code == 201 and b.status_code == 201
    assert a.json()["id"] != b.json()["id"]
    assert db_session.query(TimeEntry).count() == 2


def test_no_header_behaves_as_before(client, db_session, seed_accounts):
    emp = _employee(client)
    a = client.post("/api/time-entries", json=_body(emp))
    b = client.post("/api/time-entries", json=_body(emp))
    assert a.status_code == 201 and b.status_code == 201, (a.text, b.text)
    assert a.json()["id"] != b.json()["id"]
    assert "Idempotency-Key" not in a.headers and "X-Replayed" not in b.headers
    assert db_session.query(TimeEntry).count() == 2
    assert db_session.query(RequestKey).count() == 0


def test_a_malformed_key_is_refused_and_nothing_is_recorded(
    client, db_session, seed_accounts
):
    emp = _employee(client)
    r = client.post(
        "/api/time-entries",
        json=_body(emp),
        headers={"Idempotency-Key": "two words"},
    )
    assert r.status_code == 400, r.text
    assert db_session.query(TimeEntry).count() == 0


def test_a_refused_entry_keeps_no_key_so_the_corrected_one_goes_through(
    client, db_session, seed_accounts
):
    key = _key()
    missing = client.post("/api/time-entries", json=_body(987654), headers=key)
    assert missing.status_code == 404, missing.text
    assert db_session.query(RequestKey).count() == 0
    assert db_session.query(TimeEntry).count() == 0
    # the refusal answered every time it is sent again, never a stored answer
    again = client.post("/api/time-entries", json=_body(987654), headers=key)
    assert again.status_code == 404 and "X-Replayed" not in again.headers


def test_the_key_is_the_route_s_own(client, db_session, seed_accounts, seed_customer):
    """A key used for a time entry is not the same key on a payment."""
    emp = _employee(client)
    key = _key()
    assert (
        client.post("/api/time-entries", json=_body(emp), headers=key).status_code
        == 201
    )
    inv = client.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-12-10",
            "lines": [{"description": "work", "quantity": 1, "rate": "500.00"}],
        },
    )
    assert inv.status_code == 201, inv.text
    paid = client.post(
        "/api/payments",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-12-12",
            "amount": "100.00",
            "allocations": [{"invoice_id": inv.json()["id"], "amount": "100.00"}],
        },
        headers=key,
    )
    assert paid.status_code == 201, paid.text
    assert "X-Replayed" not in paid.headers
    assert {r.route for r in db_session.query(RequestKey)} == {
        "POST /api/time-entries",
        "POST /api/payments",
    }


def test_an_api_token_s_retry_records_one_entry(client, db_session, seed_accounts):
    from fastapi.testclient import TestClient

    from app.main import app

    emp = _employee(client)
    made = client.post(
        "/api/tokens", json={"label": "field time", "role": "bookkeeper"}
    )
    assert made.status_code == 201, made.text
    program = TestClient(app)
    program.headers["Authorization"] = f"Bearer {made.json()['token']}"
    key = _key()
    first = program.post("/api/time-entries", json=_body(emp), headers=key)
    assert first.status_code == 201, first.text
    again = program.post("/api/time-entries", json=_body(emp), headers=key)
    assert again.status_code == 201 and again.json() == first.json()
    assert again.headers.get("X-Replayed") == "true"
    assert db_session.query(TimeEntry).count() == 1
    assert db_session.query(RequestKey).one().actor
