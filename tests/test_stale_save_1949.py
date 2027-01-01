"""A save against a record someone else changed is refused (#1949).

Invoices, estimates, bills, customers, vendors and items answer a
`version`. An edit that sends it back in `If-Match` is saved while the
record is as it was read, and refused with 409 and one sentence (what
changed, who changed it and when) once someone else has changed it. An
edit that sends no `If-Match` is saved as it always was.
"""

import re
from datetime import datetime, timezone

import pytest
from starlette.testclient import TestClient

from app.main import app
from app.models.users import ROLE_BOOKKEEPER, User
from app.services import auth as auth_service
from app.services.record_version import RECORD_CHANGED_CODE, changed_sentence
from tests import made_up

LINE = {"description": "Service", "quantity": 1, "rate": "100.00"}


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


@pytest.fixture
def dana(client, db_session):
    """A second person signed in at another desk."""
    secret = made_up.password()
    db_session.add(
        User(
            username="dana",
            display_name="Dana Reyes",
            password_hash=auth_service.hash_password(secret),
            role=ROLE_BOOKKEEPER,
            is_active=True,
        )
    )
    db_session.commit()
    other = TestClient(app)
    r = other.post("/api/auth/login", json={"username": "dana", "password": secret})
    assert r.status_code == 200, r.text
    return other


def _vendor(client, name="Gulf Supply"):
    expense = next(
        a["id"]
        for a in client.get("/api/accounts").json()
        if a["account_number"] == "6000"
    )
    r = client.post(
        "/api/vendors", json={"name": name, "default_expense_account_id": expense}
    )
    assert r.status_code == 201, r.text
    return r.json()


def _invoice(client, customer):
    return client.post(
        "/api/invoices",
        json={"customer_id": customer.id, "date": "2026-10-05", "lines": [LINE]},
    )


def _estimate(client, customer):
    return client.post(
        "/api/estimates",
        json={"customer_id": customer.id, "date": "2026-10-05", "lines": [LINE]},
    )


def _bill(client, customer):
    return client.post(
        "/api/bills",
        json={
            "vendor_id": _vendor(client)["id"],
            "bill_number": "B-1949",
            "date": "2026-10-05",
            "lines": [{"description": "Lumber", "quantity": 1, "rate": "500.00"}],
        },
    )


def _customer(client, customer):
    return client.post("/api/customers", json={"name": "Harbor Cafe"})


def _a_vendor(client, customer):
    return client.post("/api/vendors", json={"name": "North Mill"})


def _item(client, customer):
    return client.post(
        "/api/items", json={"name": "Consulting", "item_type": "service", "rate": 90}
    )


# kind: (path, the sentence's word, how one is made, one change, another change)
KINDS = {
    "invoice": ("/api/invoices", "invoice", _invoice, {"po_number": "PO-7"}),
    "estimate": (
        "/api/estimates",
        "estimate",
        _estimate,
        {"expiration_date": "2026-11-05"},
    ),
    "bill": ("/api/bills", "bill", _bill, {"ref_number": "D-2"}),
    "customer": ("/api/customers", "customer", _customer, {"phone": "555-0101"}),
    "vendor": ("/api/vendors", "vendor", _a_vendor, {"phone": "555-0102"}),
    "item": ("/api/items", "item", _item, {"description": "By the hour"}),
}
MINE = {"notes": "Mine"}
ITEM_MINE = {"rate": 95}


def _made(client, seed_customer, kind):
    path, word, make, change = KINDS[kind]
    r = make(client, seed_customer)
    assert r.status_code in (200, 201), r.text
    url = f"{path}/{r.json()['id']}"
    return url, word, change, (ITEM_MINE if kind == "item" else MINE)


def _match(version):
    return {"If-Match": f'"{version}"'}


@pytest.mark.parametrize("kind", KINDS)
def test_a_read_answers_a_version_that_moves_with_an_edit(client, seed_customer, kind):
    url, _word, change, _mine = _made(client, seed_customer, kind)
    first = client.get(url).json()["version"]
    assert first and client.get(url).json()["version"] == first
    saved = client.put(url, json=change)
    assert saved.status_code == 200, saved.text
    assert saved.json()["version"] != first
    assert client.get(url).json()["version"] == saved.json()["version"]


@pytest.mark.parametrize("kind", KINDS)
def test_a_fresh_save_is_accepted(client, seed_customer, kind):
    url, _word, change, mine = _made(client, seed_customer, kind)
    version = client.get(url).json()["version"]
    saved = client.put(url, json=change, headers=_match(version))
    assert saved.status_code == 200, saved.text
    # and the answer's version is good for the next save
    again = client.put(url, json=mine, headers=_match(saved.json()["version"]))
    assert again.status_code == 200, again.text


@pytest.mark.parametrize("kind", KINDS)
def test_a_stale_save_is_refused_naming_who_and_when(client, dana, seed_customer, kind):
    url, word, change, mine = _made(client, seed_customer, kind)
    opened = client.get(url).json()
    before = datetime.now(timezone.utc).replace(microsecond=0)
    theirs = dana.put(url, json=change)
    assert theirs.status_code == 200, theirs.text

    r = client.put(
        url, json=mine, headers=_match(opened["version"]), params={"tz_offset": 0}
    )
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail["code"] == RECORD_CHANGED_CODE
    assert detail["changed_by"] == "Dana Reyes"
    changed_at = datetime.fromisoformat(detail["changed_at"])
    assert before <= changed_at.replace(microsecond=0)
    when = changed_at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M")
    assert detail["message"] == changed_sentence(word, "Dana Reyes", when)
    assert re.fullmatch(
        rf"This {word} was changed by Dana Reyes on \d{{4}}-\d\d-\d\d at \d\d:\d\d "
        r"after you opened it\. Reload it and make your change again\.",
        detail["message"],
    )
    # nothing of the refused save was written, and theirs stands
    now = client.get(url).json()
    assert now["version"] == detail["version"] == theirs.json()["version"]
    for field, value in change.items():
        assert now[field] == value
    for field in mine:
        assert now[field] == opened[field]
    # reloaded, the same change is saved
    assert client.put(url, json=mine, headers=_match(now["version"])).status_code == 200


@pytest.mark.parametrize("kind", KINDS)
def test_a_save_with_no_version_is_saved_as_before(client, dana, seed_customer, kind):
    url, _word, change, mine = _made(client, seed_customer, kind)
    assert dana.put(url, json=change).status_code == 200
    r = client.put(url, json=mine)
    assert r.status_code == 200, r.text
    # "*" asks for no particular version either
    assert client.put(url, json=mine, headers={"If-Match": "*"}).status_code == 200


def test_a_changed_line_makes_the_document_stale(client, dana, seed_customer):
    url, _word, _change, mine = _made(client, seed_customer, "invoice")
    opened = client.get(url).json()
    line = {"description": "Service", "quantity": 2, "rate": "100.00"}
    assert dana.put(url, json={"lines": [line]}).status_code == 200
    r = client.put(url, json=mine, headers=_match(opened["version"]))
    assert r.status_code == 409, r.text
    assert "Dana Reyes" in r.json()["detail"]["message"]


def test_a_payment_does_not_make_an_open_invoice_stale(client, dana, seed_customer):
    """A payment moves the invoice's balance and status, which the invoice
    form does not write: the form's save still goes through."""
    url, _word, _change, mine = _made(client, seed_customer, "invoice")
    opened = client.get(url).json()
    paid = dana.post(
        "/api/payments",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-10-06",
            "amount": "40.00",
            "allocations": [{"invoice_id": opened["id"], "amount": "40.00"}],
        },
    )
    assert paid.status_code == 201, paid.text
    now = client.get(url).json()
    assert float(now["balance_due"]) == 60.0
    assert now["version"] == opened["version"]
    r = client.put(url, json=mine, headers=_match(opened["version"]))
    assert r.status_code == 200, r.text


def test_the_sentence_says_the_companys_word(client, dana, seed_customer):
    """A nonprofit's customer is a donor, in this sentence too."""
    from app.services.terminology import Terms

    word = Terms("nonprofit")("customer")
    assert word != "customer"
    assert (
        client.put("/api/settings", json={"company_type": "nonprofit"}).status_code
        == 200
    )
    url, _word, change, mine = _made(client, seed_customer, "customer")
    opened = client.get(url).json()
    assert dana.put(url, json=change).status_code == 200
    r = client.put(url, json=mine, headers=_match(opened["version"]))
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["message"].startswith(f"This {word} was changed by ")


def test_a_read_only_sign_in_is_refused_as_before(client, db_session, seed_customer):
    """The version changes nothing about who may save."""
    from app.models.users import ROLE_READONLY

    url, _word, change, _mine = _made(client, seed_customer, "customer")
    version = client.get(url).json()["version"]
    secret = made_up.password()
    db_session.add(
        User(
            username="viewer",
            display_name="Viewer",
            password_hash=auth_service.hash_password(secret),
            role=ROLE_READONLY,
            is_active=True,
        )
    )
    db_session.commit()
    viewer = TestClient(app)
    login = viewer.post(
        "/api/auth/login", json={"username": "viewer", "password": secret}
    )
    assert login.status_code == 200, login.text
    assert viewer.get(url).json()["version"] == version
    plain = viewer.put(url, json=change)
    sent = viewer.put(url, json=change, headers=_match(version))
    assert plain.status_code == sent.status_code == 403
    assert plain.json() == sent.json()
