"""Contacts (#1231): the people at a customer or a vendor.

A customer or vendor holds any number of contacts beside its own email and
phone. On a send the customer's own email stays the To address and the
active contacts flagged to receive that kind of document are copied; a
customer with no email of its own is written to at its first such contact.

No test reaches WeasyPrint or SMTP: the PDFs and send_email are replaced
where each sender imports them.
"""

import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.contacts import Contact, Customer
from app.models.invoices import Invoice, InvoiceStatus
from app.services import collections as svc
from app.services.contacts import send_addresses, send_to
from app.services.settings_service import set_setting

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"


def _customer(client, name="Harbor Supply", email="office@harbor.test", **kw):
    r = client.post("/api/customers", json={"name": name, "email": email, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _vendor(client, name="Ridge Lumber", **kw):
    r = client.post("/api/vendors", json={"name": name, **kw})
    assert r.status_code == 201, r.text
    return r.json()


def _contact(client, owner, kind="customers", **body):
    body.setdefault("first_name", "Pat")
    r = client.post(f"/api/{kind}/{owner['id']}/contacts", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _token_client(client, role):
    tok = client.post("/api/tokens", json={"label": role, "role": role}).json()["token"]
    api = TestClient(app)
    api.headers["Authorization"] = f"Bearer {tok}"
    return api


# ---------------------------------------------------------------------------
# the list: add, change, make inactive
# ---------------------------------------------------------------------------


def test_a_customer_holds_several_contacts_and_answers_them(client):
    cust = _customer(client)
    buyer = _contact(
        client,
        cust,
        first_name="Pat",
        last_name="Buyer",
        title="Purchasing",
        email="pat@harbor.test",
        phone="555-0101",
        mobile="555-0102",
        notes="Orders the work",
    )
    desk = _contact(
        client,
        cust,
        first_name=None,
        title="Accounts Payable",
        email="ap@harbor.test",
        receives_invoices=True,
        receives_statements=True,
    )
    assert buyer["display_name"] == "Pat Buyer" and buyer["customer_id"] == cust["id"]
    assert buyer["vendor_id"] is None and buyer["is_active"] is True
    # a desk with no person's name is named by its title
    assert desk["display_name"] == "Accounts Payable"
    assert desk["receives_invoices"] and desk["receives_statements"]
    assert desk["receives_reminders"] is False

    listed = client.get(f"/api/customers/{cust['id']}/contacts").json()
    assert [c["id"] for c in listed] == [buyer["id"], desk["id"]]
    # the customer's own answers carry them, the one read and the list
    one = client.get(f"/api/customers/{cust['id']}").json()
    assert [c["display_name"] for c in one["contacts"]] == [
        "Pat Buyer",
        "Accounts Payable",
    ]
    assert one["email"] == "office@harbor.test"  # its own email is untouched
    rows = client.get("/api/customers").json()
    assert [len(r["contacts"]) for r in rows if r["id"] == cust["id"]] == [2]


def test_a_vendor_holds_contacts_and_their_receives_flags(client):
    vend = _vendor(client)
    rep = _contact(
        client,
        vend,
        "vendors",
        first_name="Lee",
        last_name="Rep",
        title="Sales",
        email="lee@ridge.test",
        is_primary=True,
        receives_invoices=True,
        receives_statements=True,
        receives_reminders=True,
    )
    assert rep["vendor_id"] == vend["id"] and rep["customer_id"] is None
    assert rep["is_primary"] is True
    assert rep["receives_invoices"] and rep["receives_statements"]
    assert rep["receives_reminders"]
    got = client.get(f"/api/vendors/{vend['id']}").json()
    assert [c["display_name"] for c in got["contacts"]] == ["Lee Rep"]
    assert got["contacts"][0]["receives_invoices"] is True
    assert client.get(f"/api/vendors/{vend['id']}/contacts").json()[0]["id"] == (
        rep["id"]
    )
    r = client.put(
        f"/api/vendors/{vend['id']}/contacts/{rep['id']}",
        json={"receives_statements": False},
    )
    assert r.status_code == 200, r.text
    assert r.json()["receives_statements"] is False
    # receiving a document needs an email on a vendor's contact too
    r = client.post(
        f"/api/vendors/{vend['id']}/contacts",
        json={"first_name": "Sam", "receives_invoices": True},
    )
    assert r.status_code == 422, r.text


def test_a_contact_needs_a_name_or_a_title(client):
    cust = _customer(client)
    r = client.post(
        f"/api/customers/{cust['id']}/contacts", json={"email": "who@harbor.test"}
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "A contact needs a first name, a last name or a title."
    # blank is no name: a form posts every empty box as ""
    r = client.post(
        f"/api/customers/{cust['id']}/contacts",
        json={"first_name": "  ", "last_name": "", "title": ""},
    )
    assert r.status_code == 422
    made = _contact(client, cust, first_name="Pat")
    r = client.put(
        f"/api/customers/{cust['id']}/contacts/{made['id']}", json={"first_name": ""}
    )
    assert r.status_code == 422
    assert client.get(f"/api/customers/{cust['id']}/contacts").json()[0][
        "first_name"
    ] == ("Pat")


def test_receiving_a_document_needs_an_email(client):
    cust = _customer(client)
    want = (
        "A contact needs an email address to receive documents. Add the email "
        "address, or clear the boxes under Receives."
    )
    r = client.post(
        f"/api/customers/{cust['id']}/contacts",
        json={"first_name": "Pat", "receives_reminders": True},
    )
    assert r.status_code == 422 and r.json()["detail"] == want
    made = _contact(
        client, cust, first_name="Pat", email="pat@harbor.test", receives_invoices=True
    )
    # taking the email off a contact that receives something is refused too
    r = client.put(
        f"/api/customers/{cust['id']}/contacts/{made['id']}", json={"email": ""}
    )
    assert r.status_code == 422 and r.json()["detail"] == want
    # an address that is not one never gets in
    r = client.post(
        f"/api/customers/{cust['id']}/contacts",
        json={"first_name": "Pat", "email": "not an address"},
    )
    assert r.status_code == 422


def test_a_customers_contact_has_an_address_the_sender_keeps_whole(client, db_session):
    """The sender splits a copy list at commas and drops what is not a
    plain address, so a contact's email is one address it keeps as typed."""
    cust = _customer(client)
    url = f"/api/customers/{cust['id']}/contacts"
    for bad in (
        "pat,buyer@harbor.test",
        "pat;buyer@harbor.test",
        "<pat@harbor.test>",
        "jos\u00e9@harbor.test",
    ):
        r = client.post(
            url, json={"first_name": "Pat", "email": bad, "receives_statements": True}
        )
        assert r.status_code == 422, bad
        assert "not an email address a document can be sent to" in r.text, bad
        # with no box checked too: a box can be checked later
        r = client.post(url, json={"first_name": "Pat", "email": bad})
        assert r.status_code == 422, bad
    assert client.get(url).json() == []
    made = _contact(client, cust, email="pat.buyer+ap@harbor.test")
    r = client.put(f"{url}/{made['id']}", json={"email": "pat,buyer@harbor.test"})
    assert r.status_code == 422
    r = client.put(f"{url}/{made['id']}", json={"receives_statements": True})
    assert r.status_code == 200, r.text
    assert send_addresses(db_session, _row(db_session, cust["id"]), "statement") == (
        "office@harbor.test",
        ["pat.buyer+ap@harbor.test"],
    )


def test_one_primary_contact_and_it_is_listed_first(client):
    cust = _customer(client)
    first = _contact(client, cust, first_name="Avery", is_primary=True)
    second = _contact(client, cust, first_name="Blake")
    r = client.put(
        f"/api/customers/{cust['id']}/contacts/{second['id']}",
        json={"is_primary": True},
    )
    assert r.status_code == 200 and r.json()["is_primary"] is True
    listed = client.get(f"/api/customers/{cust['id']}/contacts").json()
    assert [(c["first_name"], c["is_primary"]) for c in listed] == [
        ("Blake", True),
        ("Avery", False),
    ]
    # another customer's primary contact is its own
    other = _customer(client, "Second Harbor", "second@harbor.test")
    _contact(client, other, first_name="Casey", is_primary=True)
    listed = client.get(f"/api/customers/{cust['id']}/contacts").json()
    assert [c["is_primary"] for c in listed] == [True, False]
    assert first["id"] != second["id"]


def test_delete_makes_a_contact_inactive_and_keeps_it(client, db_session):
    cust = _customer(client)
    keep = _contact(client, cust, first_name="Avery")
    gone = _contact(
        client,
        cust,
        first_name="Blake",
        email="blake@harbor.test",
        is_primary=True,
        receives_invoices=True,
    )
    r = client.delete(f"/api/customers/{cust['id']}/contacts/{gone['id']}")
    assert r.status_code == 200 and r.json() == {"message": "Contact made inactive"}
    listed = client.get(f"/api/customers/{cust['id']}/contacts").json()
    # kept, after the active ones, and nobody's primary contact any more
    assert [(c["first_name"], c["is_active"], c["is_primary"]) for c in listed] == [
        ("Avery", True, False),
        ("Blake", False, False),
    ]
    assert db_session.query(Contact).count() == 2
    assert send_addresses(db_session, db_session.get(Customer, cust["id"]), "invoice")[
        1
    ] == ([])
    # and it comes back
    r = client.put(
        f"/api/customers/{cust['id']}/contacts/{gone['id']}", json={"is_active": True}
    )
    assert r.status_code == 200 and r.json()["is_active"] is True
    assert keep["id"] != gone["id"]


def test_a_contact_is_reached_only_through_its_own_customer_or_vendor(client):
    cust, other = _customer(client), _customer(client, "Second Harbor", None)
    vend = _vendor(client)
    made = _contact(client, cust, first_name="Avery")
    theirs = _contact(client, vend, "vendors", first_name="Lee")
    for url in (
        f"/api/customers/{other['id']}/contacts/{made['id']}",
        f"/api/customers/{cust['id']}/contacts/{theirs['id']}",
        f"/api/vendors/{vend['id']}/contacts/{made['id']}",
        f"/api/customers/{cust['id']}/contacts/987654",
    ):
        assert client.put(url, json={"title": "X"}).status_code == 404, url
        assert client.delete(url).status_code == 404, url
    assert client.get("/api/customers/987654/contacts").status_code == 404
    assert client.post(
        "/api/vendors/987654/contacts", json={"first_name": "A"}
    ).status_code == (404)


def test_an_unknown_field_or_a_null_flag_is_refused(client):
    cust = _customer(client)
    made = _contact(client, cust, first_name="Avery")
    url = f"/api/customers/{cust['id']}/contacts"
    assert client.post(url, json={"first_name": "A", "nickname": "B"}).status_code == (
        422
    )
    assert client.put(f"{url}/{made['id']}", json={"is_active": None}).status_code == (
        422
    )
    # a name too long for its column is a 422 on both databases
    assert client.post(url, json={"first_name": "x" * 101}).status_code == 422


# ---------------------------------------------------------------------------
# the lists' search
# ---------------------------------------------------------------------------


def test_the_customer_and_vendor_lists_find_a_contact(client):
    cust = _customer(client)
    _customer(client, "Second Harbor", None)
    _contact(client, cust, first_name="Avery", last_name="Quill", title="Controller")
    vend = _vendor(client)
    _vendor(client, "Stone Yard")
    _contact(client, vend, "vendors", first_name="Lee", email="lee@ridge.test")
    # the full name too, as the page shows it and its search box matches it
    for term in ("quill", "Controller", "Avery", "Avery Quill", "ery qui"):
        got = client.get("/api/customers", params={"search": term}).json()
        assert [c["name"] for c in got] == ["Harbor Supply"], term
    assert client.get("/api/customers", params={"search": "Quill Avery"}).json() == []
    assert client.get("/api/customers?search=nobody-here").json() == []
    got = client.get("/api/vendors?search=lee@ridge").json()
    assert [v["name"] for v in got] == ["Ridge Lumber"]
    _contact(client, vend, "vendors", first_name="Sam", last_name="Mill")
    got = client.get("/api/vendors", params={"search": "sam mill"}).json()
    assert [v["name"] for v in got] == ["Ridge Lumber"]
    # a vendor's contact never finds a customer
    assert client.get("/api/customers?search=lee@ridge").json() == []


def test_the_top_search_finds_a_customer_or_vendor_by_a_contact(client):
    cust = _customer(client)
    _contact(
        client,
        cust,
        first_name="Avery",
        last_name="Quill",
        title="Controller",
        email="avery@harbor.test",
        phone="555-0142",
    )
    vend = _vendor(client)
    _contact(client, vend, "vendors", first_name="Lee", mobile="555-0199")
    for term in ("Avery Quill", "controller", "avery@harbor", "555-0142"):
        got = client.get("/api/search", params={"q": term}).json()
        assert got["customers"] == [
            {
                "id": cust["id"],
                "name": "Harbor Supply",
                "company": None,
                "email": "office@harbor.test",
                "contact": "Avery Quill",
            }
        ], term
        assert "vendors" not in got, term
    got = client.get("/api/search", params={"q": "555-0199"}).json()
    assert got["vendors"] == [
        {"id": vend["id"], "name": "Ridge Lumber", "company": None, "contact": "Lee"}
    ]
    assert "customers" not in got
    # a customer matched by its own name says no contact, and comes before
    # one found only by a contact
    other = _customer(client, "Quill Builders", None)
    got = client.get("/api/search", params={"q": "quill"}).json()["customers"]
    assert [(c["id"], c["contact"]) for c in got] == [
        (other["id"], None),
        (cust["id"], "Avery Quill"),
    ]


def test_the_top_search_matches_a_contact_phone_on_its_digits(client):
    cust = _customer(client)
    _contact(client, cust, first_name="Avery", phone="(555) 014-2777")
    # typed with other marks, or none, the number still finds the customer
    for term in ("5550142777", "555-014-2777", "555.014.2777", "014-2777", "2777"):
        got = client.get("/api/search", params={"q": term}).json()
        assert [c["contact"] for c in got.get("customers", [])] == ["Avery"], term
    # a short number, or text that is not written as a phone number (a
    # document number), does not list contacts by their phones
    for term in ("55", "277", "INV-2777", "2777.5x"):
        got = client.get("/api/search", params={"q": term}).json()
        assert "customers" not in got, term


def test_the_top_search_skips_inactive_contacts_and_owners(client):
    cust = _customer(client)
    gone = _contact(client, cust, first_name="Morgan", last_name="Vale")
    assert client.get("/api/search?q=morgan").json()["customers"][0]["contact"] == (
        "Morgan Vale"
    )
    client.delete(f"/api/customers/{cust['id']}/contacts/{gone['id']}")
    assert "customers" not in client.get("/api/search?q=morgan").json()
    # the active contact of an inactive vendor is not found, as the vendor
    # itself is not
    vend = _vendor(client)
    _contact(client, vend, "vendors", first_name="Robin")
    assert client.get("/api/search?q=robin").json()["vendors"][0]["contact"] == (
        "Robin"
    )
    r = client.put(f"/api/vendors/{vend['id']}", json={"is_active": False})
    assert r.status_code == 200, r.text
    assert "vendors" not in client.get("/api/search?q=robin").json()


def test_a_read_only_token_finds_a_contact_in_the_top_search(client):
    cust = _customer(client)
    _contact(client, cust, first_name="Avery", title="Controller")
    api = _token_client(client, "readonly")
    got = api.get("/api/search?q=controller")
    assert got.status_code == 200
    assert got.json()["customers"][0]["contact"] == "Avery"


def test_the_search_results_name_the_contact_that_matched():
    src = (JS / "app.js").read_text(encoding="utf-8")
    assert "`${owner.name} · Contact: ${owner.contact}`" in src
    assert src.count("text: (c) => App.searchContactText(c)") == 1
    assert src.count("text: (v) => App.searchContactText(v)") == 1


# ---------------------------------------------------------------------------
# roles and the audit log
# ---------------------------------------------------------------------------


def test_a_read_only_token_reads_contacts_and_never_writes(client):
    cust, vend = _customer(client), _vendor(client)
    made = _contact(client, cust, first_name="Avery")
    theirs = _contact(client, vend, "vendors", first_name="Lee")
    api = _token_client(client, "readonly")
    assert api.get(f"/api/customers/{cust['id']}/contacts").status_code == 200
    assert api.get(f"/api/vendors/{vend['id']}/contacts").status_code == 200
    assert (
        api.get(f"/api/customers/{cust['id']}/send-to?document=invoice").status_code
        == 200
    )
    for kind, owner, contact in (
        ("customers", cust, made),
        ("vendors", vend, theirs),
    ):
        url = f"/api/{kind}/{owner['id']}/contacts"
        assert api.post(url, json={"first_name": "New"}).status_code == 403
        assert api.put(f"{url}/{contact['id']}", json={"title": "X"}).status_code == 403
        assert api.delete(f"{url}/{contact['id']}").status_code == 403
    assert client.get(f"/api/customers/{cust['id']}/contacts").json()[0]["title"] is (
        None
    )


def test_every_contact_write_is_in_the_audit_log(client, db_session):
    cust = _customer(client)
    first = _contact(client, cust, first_name="Avery", is_primary=True)
    second = _contact(client, cust, first_name="Blake", is_primary=True)
    client.put(
        f"/api/customers/{cust['id']}/contacts/{second['id']}",
        json={"title": "Owner"},
    )
    client.delete(f"/api/customers/{cust['id']}/contacts/{second['id']}")
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "contacts")
        .order_by(AuditLog.id)
        .all()
    )
    # updated_at moves with every change and is nobody's edit
    kept = [
        (
            r.record_id,
            r.action,
            sorted(f for f in (r.changed_fields or []) if f != "updated_at"),
        )
        for r in rows
    ]
    assert [(rid, action) for rid, action, _ in kept][:2] == [
        (first["id"], "INSERT"),
        (second["id"], "INSERT"),
    ]
    assert all(r.username for r in rows)
    # the mark taken off the first contact is its own audited change
    assert (first["id"], "UPDATE", ["is_primary"]) in kept
    assert (second["id"], "UPDATE", ["title"]) in kept
    assert (second["id"], "UPDATE", ["is_active", "is_primary"]) in kept


def test_the_customers_and_vendors_activity_names_its_contacts(client):
    cust, vend = _customer(client), _vendor(client)
    made = _contact(client, cust, first_name="Avery", last_name="Quill")
    client.put(
        f"/api/customers/{cust['id']}/contacts/{made['id']}", json={"title": "Owner"}
    )
    client.delete(f"/api/customers/{cust['id']}/contacts/{made['id']}")
    client.put(
        f"/api/customers/{cust['id']}/contacts/{made['id']}", json={"is_active": True}
    )
    _contact(client, vend, "vendors", first_name=None, title="Billing desk")

    def said(type_, id_):
        r = client.get(f"/api/activity?type={type_}&id={id_}&tz_offset=0")
        assert r.status_code == 200, r.text
        return " | ".join(e["text"] for e in r.json()["events"])

    text = said("customer", cust["id"])
    for want in (
        "Contact Avery Quill added",
        "Contact Avery Quill changed",
        "Contact Avery Quill made inactive",
        "Contact Avery Quill made active again",
    ):
        assert want in text, text
    assert "Contact Billing desk added" in said("vendor", vend["id"])
    assert "Billing desk" not in text


# ---------------------------------------------------------------------------
# who a send goes to
# ---------------------------------------------------------------------------


def _row(db, cust_id):
    return db.get(Customer, cust_id)


def test_the_customers_own_email_stays_to_and_flagged_contacts_are_copied(
    client, db_session
):
    cust = _customer(client)
    _contact(client, cust, first_name="Avery", email="avery@harbor.test")  # no flag
    _contact(
        client,
        cust,
        first_name="Blake",
        email="blake@harbor.test",
        receives_invoices=True,
    )
    _contact(
        client,
        cust,
        first_name="Casey",
        email="casey@harbor.test",
        receives_invoices=True,
        receives_statements=True,
    )
    off = _contact(
        client,
        cust,
        first_name="Drew",
        email="drew@harbor.test",
        receives_invoices=True,
    )
    client.delete(f"/api/customers/{cust['id']}/contacts/{off['id']}")
    # a contact at the customer's own address is not copied on its own mail
    _contact(
        client,
        cust,
        first_name="Emery",
        email="Office@Harbor.test",
        receives_invoices=True,
    )
    row = _row(db_session, cust["id"])
    assert send_addresses(db_session, row, "invoice") == (
        "office@harbor.test",
        ["blake@harbor.test", "casey@harbor.test"],
    )
    # an estimate goes where invoices go
    assert send_addresses(db_session, row, "estimate")[1] == [
        "blake@harbor.test",
        "casey@harbor.test",
    ]
    assert send_addresses(db_session, row, "statement") == (
        "office@harbor.test",
        ["casey@harbor.test"],
    )
    assert send_addresses(db_session, row, "reminder") == ("office@harbor.test", [])
    got = client.get(f"/api/customers/{cust['id']}/send-to?document=invoice").json()
    assert got == {
        "to": "office@harbor.test",
        "cc": ["blake@harbor.test", "casey@harbor.test"],
    }


def test_with_no_email_of_its_own_the_first_flagged_contact_is_to(client, db_session):
    cust = _customer(client, email=None)
    _contact(
        client,
        cust,
        first_name="Avery",
        email="avery@harbor.test",
        receives_statements=True,
    )
    _contact(
        client,
        cust,
        first_name="Blake",
        email="blake@harbor.test",
        receives_invoices=True,
    )
    _contact(
        client,
        cust,
        first_name="Casey",
        email="casey@harbor.test",
        receives_invoices=True,
    )
    row = _row(db_session, cust["id"])
    assert send_addresses(db_session, row, "invoice") == (
        "blake@harbor.test",
        ["casey@harbor.test"],
    )
    assert send_to(db_session, row, "statement") == "avery@harbor.test"
    # nobody receives reminders: nobody to write to
    assert send_addresses(db_session, row, "reminder") == ("", [])
    got = client.get(f"/api/customers/{cust['id']}/send-to?document=reminder").json()
    assert got == {"to": None, "cc": []}
    # the primary contact is the first one
    last = client.get(f"/api/customers/{cust['id']}/contacts").json()[-1]
    client.put(
        f"/api/customers/{cust['id']}/contacts/{last['id']}", json={"is_primary": True}
    )
    db_session.expire_all()
    assert send_addresses(db_session, row, "invoice") == (
        "casey@harbor.test",
        ["blake@harbor.test"],
    )
    assert (
        client.get(f"/api/customers/{cust['id']}/send-to?document=letter").status_code
        == 422
    )


# ---- invoices and estimates ----


@pytest.fixture
def outbox(monkeypatch, client):
    """A mail server that records each send; the PDFs are not under test."""
    import app.routes.estimates as est_routes
    import app.routes.invoices.documents as inv_routes
    import app.routes.reports.receivables as rcv
    import app.services.email_service as es

    sent = []

    def fake_send(db, to_email, subject, html_body, **kw):
        sent.append({"to": to_email, "cc": kw.get("cc"), "type": kw.get("entity_type")})
        return True

    monkeypatch.setattr(es, "send_email", fake_send)
    monkeypatch.setattr(inv_routes, "generate_invoice_pdf", lambda *a, **k: b"%PDF-")
    monkeypatch.setattr(est_routes, "generate_estimate_pdf", lambda *a, **k: b"%PDF-")
    monkeypatch.setattr(rcv, "generate_statement_pdf", lambda *a, **k: b"%PDF-")
    monkeypatch.setattr(rcv, "generate_collection_letter_pdf", lambda *a, **k: b"%PDF-")
    client.put("/api/settings", json={"smtp_host": "smtp.example.com"})
    return sent


def _invoice(client, cust, when="2026-06-01"):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": cust["id"],
            "date": when,
            "tax_rate": 0,
            "lines": [{"description": "Sign", "quantity": 1, "rate": 100}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _estimate(client, cust):
    r = client.post(
        "/api/estimates",
        json={
            "customer_id": cust["id"],
            "date": "2026-06-01",
            "tax_rate": 0,
            "lines": [{"description": "Sign", "quantity": 1, "rate": 100}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _flagged(client, cust, **flags):
    for name in ("Blake", "Casey"):
        _contact(
            client,
            cust,
            first_name=name,
            email=f"{name.lower()}@harbor.test",
            **flags,
        )


def test_an_invoice_sent_with_no_cc_named_copies_the_contacts(
    client, seed_accounts, outbox
):
    cust = _customer(client)
    _flagged(client, cust, receives_invoices=True)
    inv = _invoice(client, cust)
    r = client.post(f"/api/invoices/{inv['id']}/email", json={})
    assert r.status_code == 200, r.text
    assert outbox[-1] == {
        "to": "office@harbor.test",
        "cc": ["blake@harbor.test", "casey@harbor.test"],
        "type": "invoice",
    }
    # the send window names its CC box, a cleared one too: taken at its word
    client.post(f"/api/invoices/{inv['id']}/email", json={"cc": None})
    assert outbox[-1]["cc"] is None
    client.post(f"/api/invoices/{inv['id']}/email", json={"cc": "casey@harbor.test"})
    assert outbox[-1]["cc"] == "casey@harbor.test"
    # a typed recipient that is one of the contacts is not copied as well
    client.post(
        f"/api/invoices/{inv['id']}/email", json={"recipient": "Blake@harbor.test"}
    )
    assert outbox[-1]["to"] == "Blake@harbor.test"
    assert outbox[-1]["cc"] == ["casey@harbor.test"]


def test_an_invoice_for_a_customer_with_no_email_goes_to_the_first_contact(
    client, seed_accounts, outbox
):
    cust = _customer(client, email=None)
    inv = _invoice(client, cust)
    r = client.post(f"/api/invoices/{inv['id']}/email", json={})
    assert r.status_code == 400
    assert "no email address to send to" in r.json()["detail"]
    _flagged(client, cust, receives_invoices=True)
    r = client.post(f"/api/invoices/{inv['id']}/email", json={})
    assert r.status_code == 200, r.text
    assert outbox[-1] == {
        "to": "blake@harbor.test",
        "cc": ["casey@harbor.test"],
        "type": "invoice",
    }
    preview = client.post(f"/api/invoices/{inv['id']}/email-preview", json={}).json()
    assert preview["recipient"] == "blake@harbor.test"


def test_an_estimate_goes_where_invoices_go(client, seed_accounts, outbox):
    cust = _customer(client)
    _flagged(client, cust, receives_invoices=True)
    est = _estimate(client, cust)
    r = client.post(f"/api/estimates/{est['id']}/email", json={})
    assert r.status_code == 200, r.text
    assert outbox[-1] == {
        "to": "office@harbor.test",
        "cc": ["blake@harbor.test", "casey@harbor.test"],
        "type": "estimate",
    }
    client.post(f"/api/estimates/{est['id']}/email", json={"cc": None})
    assert outbox[-1]["cc"] is None


# ---- statements and collection letters ----


def _overdue(client, cust):
    inv = _invoice(client, cust, "2025-01-01")
    assert client.post(f"/api/invoices/{inv['id']}/send").status_code == 200
    return inv


def test_batch_statements_copy_the_statement_contacts(client, seed_accounts, outbox):
    cust = _customer(client)
    _flagged(client, cust, receives_statements=True)
    _contact(
        client,
        cust,
        first_name="Drew",
        email="drew@harbor.test",
        receives_invoices=True,
    )
    bare = _customer(client, "Second Harbor", None)
    _contact(
        client,
        bare,
        first_name="Emery",
        email="emery@second.test",
        receives_statements=True,
    )
    nobody = _customer(client, "Third Harbor", None)
    for c in (cust, bare, nobody):
        _overdue(client, c)
    body = client.post("/api/reports/batch-email-statements").json()
    assert body["sent"] == 2 and body["failed"] == 1, body
    assert body["errors"] == ["Third Harbor: no email address on file"]
    sends = {s["to"]: s["cc"] for s in outbox if s["type"] == "statement"}
    assert sends == {
        "office@harbor.test": ["blake@harbor.test", "casey@harbor.test"],
        "emery@second.test": None,
    }


def test_collection_letters_go_where_reminders_go(client, seed_accounts, outbox):
    cust = _customer(client)
    _flagged(client, cust, receives_reminders=True)
    _overdue(client, cust)
    body = client.post(
        "/api/reports/collection-letters",
        json={"letter_type": "30", "send_email": True},
    ).json()
    assert body["emailed"] == 1, body
    assert [s for s in outbox if s["type"] == "collection"] == [
        {
            "to": "office@harbor.test",
            "cc": ["blake@harbor.test", "casey@harbor.test"],
            "type": "collection",
        }
    ]


# ---- reminders and the monthly statement (the collections service) ----


@pytest.fixture
def mail(monkeypatch, db_session):
    calls = []

    def fake_send(**kw):
        calls.append(kw)
        return True

    monkeypatch.setattr("app.services.collections.send_email", fake_send)
    monkeypatch.setattr(
        "app.services.collections.generate_invoice_pdf", lambda *a, **k: b"%PDF"
    )
    monkeypatch.setattr(
        "app.services.collections.generate_statement_pdf", lambda *a, **k: b"%PDF"
    )
    set_setting(db_session, "smtp_host", "smtp.test")
    db_session.commit()
    return calls


def _open_invoice(db, cust_id, number):
    inv = Invoice(
        invoice_number=number,
        customer_id=cust_id,
        status=InvoiceStatus.SENT,
        date=date.today() - timedelta(days=60),
        due_date=date.today() - timedelta(days=5),
        total=100,
        balance_due=100,
    )
    db.add(inv)
    db.commit()
    return inv


def test_a_reminder_copies_the_reminder_contacts(client, db_session, mail):
    svc.seed_default_rules(db_session)
    cust = _customer(client)
    _flagged(client, cust, receives_reminders=True)
    bare = _customer(client, "Second Harbor", None)
    _contact(
        client,
        bare,
        first_name="Emery",
        email="emery@second.test",
        receives_reminders=True,
    )
    nobody = _customer(client, "Third Harbor", None)
    _contact(
        client,
        nobody,
        first_name="Finley",
        email="finley@third.test",
        receives_invoices=True,
    )
    _open_invoice(db_session, cust["id"], "R-1")
    _open_invoice(db_session, bare["id"], "R-2")
    _open_invoice(db_session, nobody["id"], "R-3")

    preview = client.get("/api/collections/reminders/due").json()
    assert {i["invoice_number"]: i["recipient"] for i in preview["items"]} == {
        "R-1": "office@harbor.test",
        "R-2": "emery@second.test",
    }
    assert [(k["invoice_number"], k["reason"]) for k in preview["skipped"]] == [
        ("R-3", "no email address on file")
    ]
    r = client.post("/api/collections/reminders/run", json={})
    assert r.status_code == 200, r.text
    sends = {c["to_email"]: c["cc"] for c in mail}
    assert sends == {
        "office@harbor.test": ["blake@harbor.test", "casey@harbor.test"],
        "emery@second.test": None,
    }


def test_the_monthly_statement_copies_the_statement_contacts(client, db_session, mail):
    cust = _customer(client, monthly_statement=True)
    _flagged(client, cust, receives_statements=True)
    bare = _customer(client, "Second Harbor", None, monthly_statement=True)
    _contact(
        client,
        bare,
        first_name="Emery",
        email="emery@second.test",
        receives_statements=True,
    )
    _open_invoice(db_session, cust["id"], "S-1")
    _open_invoice(db_session, bare["id"], "S-2")
    due = {
        i["customer_name"]: (i["email"], i["will_send"])
        for i in client.get("/api/collections/statements/due").json()["items"]
    }
    assert due == {
        "Harbor Supply": ("office@harbor.test", True),
        "Second Harbor": ("emery@second.test", True),
    }
    r = client.post("/api/collections/statements/run", json={})
    assert r.status_code == 200, r.text
    assert {c["to_email"]: c["cc"] for c in mail} == {
        "office@harbor.test": ["blake@harbor.test", "casey@harbor.test"],
        "emery@second.test": None,
    }


# ---------------------------------------------------------------------------
# the pages
# ---------------------------------------------------------------------------


def _src(name):
    return (JS / name).read_text(encoding="utf-8")


def test_the_panel_is_loaded_before_the_pages_that_use_it():
    index = (ROOT / "index.html").read_text(encoding="utf-8")
    at = index.index('<script src="/static/js/contacts.js"></script>')
    assert at < index.index('<script src="/static/js/customers.js"></script>')
    assert at < index.index('<script src="/static/js/vendors.js"></script>')
    assert "ContactsPanel.sectionHtml('customers', id, customer.contacts)" in _src(
        "customers.js"
    )
    assert "ContactsPanel.sectionHtml('vendors', id, vendor.contacts)" in _src(
        "vendors.js"
    )
    for page in ("customers.js", "vendors.js"):
        assert "ContactsPanel.searchText(" in _src(page), page


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_saved_contact_goes_back_to_the_vendors_page_as_to_the_customers():
    """vendors.js declares VendorsPage with a top-level const and sets no
    window.VendorsPage, so the panel reached through window found no page:
    a vendor's contact was saved and its form stayed up. Save, Make
    inactive and Cancel each redraw the page the contact belongs to."""
    out = subprocess.run(
        ["node", str(ROOT / "tests" / "js" / "contacts_back_probe.js")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    assert (
        "writes: POST /customers/4/contacts | DELETE /customers/4/contacts/2 | "
        "POST /vendors/7/contacts | DELETE /vendors/7/contacts/2"
    ) in out.stdout
    assert (
        "back to: customers 4 | customers 4 | customers 4 | "
        "vendors 7 | vendors 7 | vendors 7"
    ) in out.stdout


def test_the_send_windows_start_from_the_contacts():
    for page, call in (
        ("invoices.js", "ContactsPanel.sendTo(inv.customer_id, 'invoice')"),
        ("estimates.js", "ContactsPanel.sendTo(est.customer_id, 'estimate')"),
    ):
        src = _src(page)
        assert call in src, page
        assert 'name="cc" placeholder="office@example.com" value="${escapeHtml(' in src


def test_the_panel_names_its_controls_and_marks_its_writes():
    src = _src("contacts.js")
    # a read-only sign-in is not offered Add or Make inactive
    for label in ("+ Add contact", "'Make active' : 'Make inactive'}</button>"):
        line = next(ln for ln in src.splitlines() if label in ln and "<button" in ln)
        assert "data-write" in line, label
    # shown the form locked, it can still leave by Cancel
    cancel = next(ln for ln in src.splitlines() if ">Cancel</button>" in ln)
    assert "data-readonly-ok" in cancel
    # each row's buttons say whose they are; the columns are headers
    assert 'aria-label="Edit contact ${name}"' in src
    assert src.count('<th scope="col">') >= 5
    # every field of the form has its label
    for field in ("first_name", "last_name", "title", "email", "phone", "mobile"):
        assert f"text('{field}'," in src
    assert '<label for="contact-${name}">' in src
    assert "<legend" in src and "<fieldset" in src
    # both a customer's and a vendor's form carry the Receives boxes
    assert "const receivesHtml = !customer ? ''" not in src
    assert "ContactsPanel.RECEIVES.map(flag => box(flag," in src


def test_the_contact_routes_are_in_the_api():
    spec = app.openapi()
    for path in (
        "/api/customers/{customer_id}/contacts",
        "/api/customers/{customer_id}/contacts/{contact_id}",
        "/api/customers/{customer_id}/send-to",
        "/api/vendors/{vendor_id}/contacts",
        "/api/vendors/{vendor_id}/contacts/{contact_id}",
    ):
        assert path in spec["paths"], path


# ---------------------------------------------------------------------------
# the migration
# ---------------------------------------------------------------------------


def test_the_contacts_migration_makes_the_table_and_takes_it_away(tmp_path):
    import sqlite3

    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    db = tmp_path / "contacts.db"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()
    script = ScriptDirectory.from_config(cfg)
    assert script.get_heads() == [
        "a7c3e9f1b5d2"
    ]  # foreign-key indexes on the large tables
    assert script.get_revision("c1231a7b9d2e").down_revision == "c1295b4d6e8a"
    command.upgrade(cfg, "c1295b4d6e8a")  # the step below it
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO customers (id, name, email, is_active)"
            " VALUES (1, 'Harbor', 'office@harbor.test', 1)"
        )
    command.upgrade(cfg, "c1231a7b9d2e")  # its own step (#770)
    with sqlite3.connect(db) as conn:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(contacts)")}
        assert columns == {c.name for c in Contact.__table__.columns}
        # no contact is made for a customer already in the books
        assert conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0] == 0
        assert conn.execute("SELECT email FROM customers").fetchone()[0] == (
            "office@harbor.test"
        )
        conn.execute(
            "INSERT INTO contacts (customer_id, first_name) VALUES (1, 'Avery')"
        )
        # the flags default as the model's do
        assert conn.execute(
            "SELECT is_primary, receives_invoices, receives_statements,"
            " receives_reminders, is_active FROM contacts"
        ).fetchone() == (0, 0, 0, 0, 1)
        # a contact belongs to a customer or a vendor, never both or neither
        for owners in ("(NULL, NULL)", "(1, 1)"):
            with pytest.raises(sqlite3.IntegrityError):
                conn.execute(
                    f"INSERT INTO contacts (customer_id, vendor_id) VALUES {owners}"
                )
    command.upgrade(cfg, "c1231a7b9d2e")  # a second run changes nothing
    command.downgrade(cfg, "c1295b4d6e8a")
    with sqlite3.connect(db) as conn:
        assert conn.execute("PRAGMA table_info(contacts)").fetchall() == []
