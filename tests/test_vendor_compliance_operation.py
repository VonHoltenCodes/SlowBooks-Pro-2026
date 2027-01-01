"""A vendor's paperwork facts on their own (#1897).

A program that tracks subcontractor paperwork reads and changes the W-9,
the trade license and the certificate of insurance at
/api/vendors/{vendor_id}/compliance, without the whole vendor: the answer
is the vendor's id, name and those facts, and never the tax ID, the account
number, an address, a balance or the notes. The change takes those fields
alone, answers to the role a vendor edit answers to, and is in the
activity trail as a vendor edit is.
"""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.contacts import Vendor
from app.services import api_packs

TAX_ID = "00-0000001"
SHAPE = {
    "id",
    "name",
    "is_active",
    "vendor_type",
    "w9_on_file",
    "license_number",
    "coi_carrier",
    "coi_policy_number",
    "coi_expires",
}
# everything of a vendor that is not a paperwork fact stays out of the answer
NEVER = (
    "tax_id",
    "account_number",
    "notes",
    "balance",
    "balance_today",
    "email",
    "phone",
    "address1",
    "contacts",
    "default_expense_account_id",
)
OPERATIONS = (
    ("GET", "/api/vendors/compliance"),
    ("GET", "/api/vendors/{vendor_id}/compliance"),
    ("PATCH", "/api/vendors/{vendor_id}/compliance"),
)


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _sub(client, name="Northside Electric", **more):
    r = client.post(
        "/api/vendors",
        json={
            "name": name,
            "vendor_type": "sub",
            "tax_id": TAX_ID,
            "account_number": "ACCT-7781",
            "notes": "Gate code on file",
            "email": "office@example.com",
            "address1": "12 Yard Road",
            "license_number": "EC-1300",
            "coi_carrier": "Harbor Mutual",
            "coi_policy_number": "POL-100",
            "coi_expires": "2027-03-31",
            **more,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _token(client, role, **more):
    r = client.post(
        "/api/tokens", json={"label": f"{role} tracker", "role": role, **more}
    )
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def _narrow(answer: dict):
    assert set(answer) == SHAPE, sorted(answer)
    for key in NEVER:
        assert key not in answer, key
    assert TAX_ID not in str(answer)


# ---- reading ---------------------------------------------------------------


def test_one_vendor_reads_as_its_paperwork_and_nothing_more(client):
    v = _sub(client)
    r = client.get(f"/api/vendors/{v['id']}/compliance")
    assert r.status_code == 200, r.text
    _narrow(r.json())
    assert r.json() == {
        "id": v["id"],
        "name": "Northside Electric",
        "is_active": True,
        "vendor_type": "sub",
        "w9_on_file": False,
        "license_number": "EC-1300",
        "coi_carrier": "Harbor Mutual",
        "coi_policy_number": "POL-100",
        "coi_expires": "2027-03-31",
    }
    assert client.get("/api/vendors/987654/compliance").status_code == 404


def test_the_list_is_every_vendor_by_name_and_can_be_the_subs_alone(client):
    b = _sub(client, "Birch Plumbing", coi_expires="2026-11-30")
    a = _sub(client, "Alder Roofing")
    plain = client.post("/api/vendors", json={"name": "Cedar Paper", "tax_id": TAX_ID})
    assert plain.status_code == 201, plain.text
    gone = _sub(client, "Dogwood Drywall")
    assert client.delete(f"/api/vendors/{gone['id']}").status_code == 200

    rows = client.get("/api/vendors/compliance").json()
    assert [r["name"] for r in rows] == [
        "Alder Roofing",
        "Birch Plumbing",
        "Cedar Paper",
        "Dogwood Drywall",
    ]
    for row in rows:
        _narrow(row)
    assert rows[2]["vendor_type"] is None and rows[2]["coi_expires"] is None
    assert rows[3]["is_active"] is False

    subs = client.get("/api/vendors/compliance?subs_only=true&active_only=true")
    assert [r["id"] for r in subs.json()] == [a["id"], b["id"]]
    assert subs.json()[1]["coi_expires"] == "2026-11-30"


# ---- changing --------------------------------------------------------------


def test_the_change_touches_its_fields_and_nothing_else(client, db_session):
    v = _sub(client)
    before = client.get(f"/api/vendors/{v['id']}").json()
    r = client.patch(
        f"/api/vendors/{v['id']}/compliance",
        json={"coi_expires": "2028-03-31", "w9_on_file": True},
    )
    assert r.status_code == 200, r.text
    _narrow(r.json())
    assert r.json()["coi_expires"] == "2028-03-31" and r.json()["w9_on_file"] is True
    # what was left out stays
    assert r.json()["coi_carrier"] == "Harbor Mutual"
    assert r.json()["license_number"] == "EC-1300"

    after = client.get(f"/api/vendors/{v['id']}").json()
    changed = {k for k in after if after[k] != before[k]}
    # the record's version moves with any change to it (#1949)
    assert changed <= {"coi_expires", "w9_on_file", "updated_at", "version"}, changed
    assert after["tax_id"] == TAX_ID and after["notes"] == "Gate code on file"
    assert client.get(f"/api/vendors/{v['id']}/compliance").json() == r.json()


def test_null_clears_a_certificate_field_and_an_empty_body_changes_nothing(client):
    v = _sub(client)
    r = client.patch(
        f"/api/vendors/{v['id']}/compliance",
        json={"coi_policy_number": None, "coi_expires": None},
    )
    assert r.status_code == 200, r.text
    assert r.json()["coi_policy_number"] is None and r.json()["coi_expires"] is None
    assert r.json()["coi_carrier"] == "Harbor Mutual"
    same = client.patch(f"/api/vendors/{v['id']}/compliance", json={})
    assert same.status_code == 200 and same.json() == r.json()
    null_w9 = client.patch(
        f"/api/vendors/{v['id']}/compliance", json={"w9_on_file": None}
    )
    assert null_w9.status_code == 422, null_w9.text


@pytest.mark.parametrize(
    "field,value",
    [
        ("tax_id", "00-0000002"),
        ("name", "Another Name"),
        ("notes", "x"),
        ("vendor_type", "sub"),
        ("is_active", False),
        ("account_number", "1"),
        ("is_1099_vendor", True),
        ("w9_document_id", 1),
        ("no_such_field", 1),
    ],
)
def test_any_other_field_is_refused_and_nothing_is_saved(client, field, value):
    v = _sub(client)
    r = client.patch(
        f"/api/vendors/{v['id']}/compliance",
        json={"coi_expires": "2029-01-01", field: value},
    )
    assert r.status_code == 422, r.text
    assert TAX_ID not in r.text
    after = client.get(f"/api/vendors/{v['id']}").json()
    assert after["coi_expires"] == "2027-03-31"
    assert after["tax_id"] == TAX_ID and after["name"] == "Northside Electric"


def test_a_vendor_that_is_not_a_subcontractor_takes_the_w9_alone(client):
    r = client.post("/api/vendors", json={"name": "Cedar Paper", "tax_id": TAX_ID})
    assert r.status_code == 201, r.text
    vid = r.json()["id"]
    w9 = client.patch(f"/api/vendors/{vid}/compliance", json={"w9_on_file": True})
    assert w9.status_code == 200, w9.text
    assert w9.json()["w9_on_file"] is True and w9.json()["vendor_type"] is None
    # a certificate date would be dropped, as the vendor form drops it:
    # refused in a sentence instead of answered as saved
    coi = client.patch(
        f"/api/vendors/{vid}/compliance",
        json={"coi_expires": "2027-01-01", "w9_on_file": False},
    )
    assert coi.status_code == 422, coi.text
    assert "not marked a subcontractor" in coi.json()["detail"]
    assert "coi_expires" in coi.json()["detail"]
    assert client.get(f"/api/vendors/{vid}/compliance").json()["w9_on_file"] is True


def test_a_date_that_is_not_one_and_a_missing_vendor_are_refused(client):
    v = _sub(client)
    bad = client.patch(
        f"/api/vendors/{v['id']}/compliance", json={"coi_expires": "soon"}
    )
    assert bad.status_code == 422, bad.text
    long = client.patch(
        f"/api/vendors/{v['id']}/compliance", json={"license_number": "x" * 101}
    )
    assert long.status_code == 422, long.text
    none = client.patch("/api/vendors/987654/compliance", json={"w9_on_file": True})
    assert none.status_code == 404


# ---- the activity trail ----------------------------------------------------


def test_the_change_is_in_the_activity_trail_as_a_vendor_edit_is(client, db_session):
    v = _sub(client)
    r = client.patch(
        f"/api/vendors/{v['id']}/compliance",
        json={"coi_expires": "2028-03-31", "coi_carrier": "Lakeshore Casualty"},
    )
    assert r.status_code == 200, r.text
    row = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.table_name == "vendors",
            AuditLog.record_id == v["id"],
            AuditLog.action == "UPDATE",
        )
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert row is not None
    assert {"coi_expires", "coi_carrier"} <= set(row.changed_fields)
    assert "tax_id" not in row.changed_fields and "name" not in row.changed_fields
    assert row.old_values["coi_carrier"] == "Harbor Mutual"
    assert row.new_values["coi_carrier"] == "Lakeshore Casualty"
    assert row.username  # who changed it

    # and by a token, under the token's own name
    api = _token(client, "bookkeeper")
    assert (
        api.patch(
            f"/api/vendors/{v['id']}/compliance", json={"w9_on_file": True}
        ).status_code
        == 200
    )
    db_session.expire_all()
    last = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "vendors", AuditLog.record_id == v["id"])
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert last.changed_fields == ["w9_on_file"] and last.username
    assert last.username != row.username


# ---- who may ---------------------------------------------------------------


def test_a_token_reads_and_changes_without_the_tax_id(client):
    v = _sub(client)
    api = _token(client, "bookkeeper")
    one = api.get(f"/api/vendors/{v['id']}/compliance")
    assert one.status_code == 200, one.text
    _narrow(one.json())
    listed = api.get("/api/vendors/compliance")
    assert listed.status_code == 200 and len(listed.json()) == 1
    _narrow(listed.json()[0])
    changed = api.patch(
        f"/api/vendors/{v['id']}/compliance", json={"coi_expires": "2028-06-30"}
    )
    assert changed.status_code == 200, changed.text
    _narrow(changed.json())
    assert changed.json()["coi_expires"] == "2028-06-30"


@pytest.mark.parametrize("role", ["readonly", "accountant"])
def test_the_change_answers_to_the_role_a_vendor_edit_does(client, role):
    v = _sub(client)
    api = _token(client, role)
    # the same answer the vendor edit gives this role
    whole = api.put(f"/api/vendors/{v['id']}", json={"coi_expires": "2030-01-01"})
    narrow = api.patch(
        f"/api/vendors/{v['id']}/compliance", json={"coi_expires": "2030-01-01"}
    )
    assert whole.status_code == 403 and narrow.status_code == 403, narrow.text
    assert narrow.json()["detail"] == whole.json()["detail"]
    assert client.get(f"/api/vendors/{v['id']}").json()["coi_expires"] == "2027-03-31"
    # and reads as it reads a vendor
    read = api.get(f"/api/vendors/{v['id']}/compliance")
    assert read.status_code == api.get(f"/api/vendors/{v['id']}").status_code == 200
    _narrow(read.json())


def test_no_sign_in_is_refused(client):
    v = _sub(client)
    nobody = TestClient(app)
    assert nobody.get(f"/api/vendors/{v['id']}/compliance").status_code == 401
    assert nobody.get("/api/vendors/compliance").status_code == 401
    r = nobody.patch(f"/api/vendors/{v['id']}/compliance", json={"w9_on_file": True})
    assert r.status_code == 401


# ---- usable by a pack ------------------------------------------------------


def test_the_operations_are_the_app_s_and_one_pack_holds_them():
    paths = app.openapi()["paths"]
    for method, path in OPERATIONS:
        assert method.lower() in paths[path], (method, path)
    held = {p.key: set(OPERATIONS) & set(p.operations()) for p in api_packs.PACKS}
    assert {key: ops for key, ops in held.items() if ops} == {
        "subcontractor-compliance": set(OPERATIONS)
    }
    schema = app.openapi()["components"]["schemas"]
    assert set(schema["VendorComplianceResponse"]["properties"]) == SHAPE
    assert set(schema["VendorComplianceUpdate"]["properties"]) == SHAPE - {
        "id",
        "name",
        "is_active",
        "vendor_type",
    }
    assert schema["VendorComplianceUpdate"]["additionalProperties"] is False


def test_a_token_limited_to_a_pack_of_them_reaches_them_and_not_the_vendor(
    client, monkeypatch
):
    """A pack made of the three operations (the test's own, with
    nothing else in it) lets its token track paperwork and read no whole vendor."""
    tracking = replace(
        api_packs.RECEIPT_CAPTURE,
        key="test-paperwork-tracking",
        title="Test paperwork tracking",
        groups=(
            api_packs.Group(
                title="Paperwork",
                about="Read and change a vendor's paperwork facts.",
                operations=OPERATIONS,
            ),
        ),
        withholds=(),
    )
    monkeypatch.setattr(api_packs, "PACKS", api_packs.PACKS + (tracking,))
    v = _sub(client)
    made = client.post("/api/tokens", json={"label": "tracker", "pack": tracking.key})
    assert made.status_code == 201, made.text
    api = TestClient(app)
    api.headers["Authorization"] = f"Bearer {made.json()['token']}"

    assert api.get("/api/vendors/compliance").status_code == 200
    assert api.get(f"/api/vendors/{v['id']}/compliance").status_code == 200
    r = api.patch(f"/api/vendors/{v['id']}/compliance", json={"w9_on_file": True})
    assert r.status_code == 200, r.text
    _narrow(r.json())
    # the whole vendor, with its tax ID, is not in the pack
    for method, path in (
        ("get", "/api/vendors"),
        ("get", f"/api/vendors/{v['id']}"),
        ("put", f"/api/vendors/{v['id']}"),
        ("get", f"/api/vendors/{v['id']}/summary"),
    ):
        refused = api.request(method, path, json={} if method == "put" else None)
        assert refused.status_code == 403, (method, path, refused.text)
        assert TAX_ID not in refused.text
    assert not api_packs.allows(tracking, "GET", "/api/vendors/check-duplicate")
    whole = client.get(f"/api/vendors/{v['id']}").json()
    assert whole["tax_id"] == TAX_ID and whole["w9_on_file"] is True


def test_the_model_s_paperwork_columns_are_the_ones_the_operation_takes():
    """A paperwork column added to the vendor later is added here on
    purpose, or left out on purpose: this names the set."""
    from app.schemas.contacts import VendorComplianceUpdate

    paperwork = {
        c.name
        for c in Vendor.__table__.columns
        if c.name.startswith(("coi_", "license_")) or c.name == "w9_on_file"
    }
    assert paperwork == set(VendorComplianceUpdate.model_fields)
