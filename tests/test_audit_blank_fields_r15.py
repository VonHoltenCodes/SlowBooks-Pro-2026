"""A field with nothing in it before and nothing in it after is not a change
(2.33.0 round 15).

A vendor made with only a name has none of its other text fields set. The
Edit Vendor form saves its empty boxes as "", and the audit row for one real
change listed every one of those boxes as changed, null to empty. The audit
hook now leaves out a field that is blank on both sides; a field emptied, or
filled in, is still a change, and so is a number set to 0.
"""

from app.models.audit import AuditLog

BLANKS = {
    "company": "",
    "email": "",
    "fax": "",
    "website": "",
    "address1": "",
    "address2": "",
    "city": "",
    "state": "",
    "zip": "",
    "account_number": "",
    "tax_id": "",
    "notes": "",
}


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _last_id(db_session) -> int:
    last = db_session.query(AuditLog.id).order_by(AuditLog.id.desc()).first()
    return last[0] if last else 0


def _vendor_rows(db_session, vendor_id, after):
    db_session.expire_all()
    return (
        db_session.query(AuditLog)
        .filter(
            AuditLog.table_name == "vendors",
            AuditLog.record_id == vendor_id,
            AuditLog.action == "UPDATE",
            AuditLog.id > after,
        )
        .order_by(AuditLog.id)
        .all()
    )


def test_a_form_save_lists_the_real_change_and_not_its_empty_boxes(client, db_session):
    v = _ok(client.post("/api/vendors", json={"name": "Blank Slate Supply"}))
    after = _last_id(db_session)
    _ok(client.put(f"/api/vendors/{v['id']}", json={**BLANKS, "phone": "555-0100"}))
    rows = _vendor_rows(db_session, v["id"], after)
    assert len(rows) == 1
    assert rows[0].changed_fields == ["phone"]
    assert rows[0].old_values == {"phone": None}
    assert rows[0].new_values == {"phone": "555-0100"}


def test_a_save_of_empty_boxes_alone_writes_no_row(client, db_session):
    v = _ok(client.post("/api/vendors", json={"name": "Nothing New Hardware"}))
    after = _last_id(db_session)
    _ok(client.put(f"/api/vendors/{v['id']}", json=BLANKS))
    assert _vendor_rows(db_session, v["id"], after) == []
    # and the same boxes saved again
    _ok(client.put(f"/api/vendors/{v['id']}", json=BLANKS))
    assert _vendor_rows(db_session, v["id"], after) == []


def test_a_field_emptied_or_filled_in_is_still_a_change(client, db_session):
    v = _ok(
        client.post(
            "/api/vendors", json={"name": "Full Then Empty Co", "city": "Sampletown"}
        )
    )
    after = _last_id(db_session)
    _ok(client.put(f"/api/vendors/{v['id']}", json={"city": "", "notes": "Net 30"}))
    rows = _vendor_rows(db_session, v["id"], after)
    assert len(rows) == 1
    assert sorted(rows[0].changed_fields) == ["city", "notes"]
    assert rows[0].old_values == {"city": "Sampletown", "notes": None}
    assert rows[0].new_values == {"city": "", "notes": "Net 30"}


def test_only_text_with_nothing_in_it_counts_as_blank():
    from app.services.audit import _blank

    assert _blank(None) and _blank("")
    # a space, a zero and False are values
    assert not any(_blank(v) for v in (" ", 0, 0.0, False, "0"))
