"""Round 14 on the holds from the paperwork (#1569).

NEW-308: a Sub's expired certificate of insurance whose date is changed to
another date that is still past is the same missing paper. The hold
SlowBooks Pro placed for it stays: no release row, no second hold, no
"released" line in the bill's Activity. Its reason and its stored key are
brought up to the new date, in one audit row as SlowBooks Pro's. This
holds with the setting on and off, and when the certificate is one of
several facts. A date of today or later, or none, lifts the hold as before.

The hold's two sides under one name: a hold SlowBooks Pro places is in the
audit log as SlowBooks Pro's ("paperwork missing"), however the placing was
reached; the change of the person that set it off stays theirs.
"""

from datetime import date, timedelta

from app.models.audit import AuditLog
from app.models.bills import Bill, BillHoldRelease
from app.models.contacts import Vendor
from app.services import program_holds
from tests.test_document_activity_894 import _age
from tests.test_incoming_lien_waivers_1569 import (
    TODAY,
    _bill,
    _holds_on,
    _job,
    _ok,
    _paid_draw,
    _pay,
    _sub,
    _waiver,
)

PAST_1 = TODAY - timedelta(days=60)
PAST_2 = TODAY - timedelta(days=30)
PROGRAM = "SlowBooks Pro"
PERSON = "admin"  # the test client's sign-in


def _rows(db_session, table, record_id=None, since=0):
    q = db_session.query(AuditLog).filter(
        AuditLog.table_name == table, AuditLog.id > since
    )
    if record_id is not None:
        q = q.filter(AuditLog.record_id == record_id)
    return q.order_by(AuditLog.id).all()


def _last_id(db_session):
    last = db_session.query(AuditLog.id).order_by(AuditLog.id.desc()).first()
    return last[0] if last else 0


def _hold_events(client, bill_id):
    events = _ok(client.get(f"/api/activity?type=bill&id={bill_id}&tz_offset=0"))[
        "events"
    ]
    return [e["text"] for e in events if e["kind"] == "hold"]


def _set_coi(client, vendor_id, when, **extra):
    body = {"coi_expires": when.isoformat() if when else None}
    body.update(extra)
    _ok(client.put(f"/api/vendors/{vendor_id}", json=body))


def _held_for_coi(client, seed_accounts, name, **sub):
    _holds_on(client)
    v = _sub(client, name, coi=PAST_1, **sub)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    assert bill["on_hold"] is True and bill["hold_placed_by"] == "program"
    return v, bill


def _assert_kept_for_the_new_date(client, db_session, bill, since, facts):
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is True and got["hold_placed_by"] == "program"
    assert f"expired on {PAST_2.isoformat()}" in got["hold_reason"]
    assert PAST_1.isoformat() not in got["hold_reason"]
    stored = db_session.get(Bill, bill["id"])
    db_session.refresh(stored)
    assert stored.hold_facts == facts
    rows = _rows(db_session, "bills", bill["id"], since)
    # one row, SlowBooks Pro's, changing only the reason and the key
    assert len(rows) == 1, [(r.username, r.changed_fields) for r in rows]
    assert rows[0].username == PROGRAM
    assert rows[0].source == "paperwork on file"
    assert set(rows[0].changed_fields) <= {"hold_reason", "hold_facts"}
    # no person's release is recorded
    assert (
        db_session.query(BillHoldRelease)
        .filter(BillHoldRelease.bill_id == bill["id"])
        .count()
        == 0
    )
    events = _hold_events(client, bill["id"])
    assert not [e for e in events if "released" in e], events
    return events


# ── NEW-308 ──────────────────────────────────────────────────────────────


def test_a_still_expired_date_edited_keeps_the_hold_with_the_setting_on(
    client, seed_accounts, db_session
):
    v, bill = _held_for_coi(client, seed_accounts, "Granite Bay Roofing")
    _age(db_session)
    since = _last_id(db_session)
    _set_coi(client, v["id"], PAST_2)
    events = _assert_kept_for_the_new_date(
        client, db_session, bill, since, f"coi_expired:{PAST_2.isoformat()}"
    )
    assert (
        "Hold kept by SlowBooks Pro with the certificate of insurance date now on "
        f"file: Granite Bay Roofing's certificate of insurance expired on "
        f"{PAST_2.isoformat()}." in events
    ), events
    # the moments holds are looked at again leave it as it is
    _age(db_session)
    since = _last_id(db_session)
    _ok(client.post("/api/bills/apply-program-holds"))
    assert _rows(db_session, "bills", bill["id"], since) == []


def test_a_still_expired_date_edited_keeps_the_hold_with_the_setting_off(
    client, seed_accounts, db_session
):
    v, bill = _held_for_coi(client, seed_accounts, "Copper Hill Siding")
    _holds_on(client, on=False)
    _age(db_session)
    since = _last_id(db_session)
    _set_coi(client, v["id"], PAST_2)
    _assert_kept_for_the_new_date(
        client, db_session, bill, since, f"coi_expired:{PAST_2.isoformat()}"
    )
    _ok(client.post("/api/bills/apply-program-holds"))
    assert _ok(client.get(f"/api/bills/{bill['id']}"))["on_hold"] is True


def test_a_current_or_cleared_date_lifts_the_hold_as_before(
    client, seed_accounts, db_session
):
    v, bill = _held_for_coi(client, seed_accounts, "Birchwood Drywall")
    _age(db_session)
    # today as it is now, not as it was at import: a certificate dated the
    # day the suite started has expired once a run crosses midnight
    _set_coi(client, v["id"], date.today())
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is False and got["hold_placed_by"] is None
    assert (
        "Hold released by SlowBooks Pro: the paperwork it was placed for is on "
        "file or no longer needed." in _hold_events(client, bill["id"])
    )

    w, other = _held_for_coi(client, seed_accounts, "Elm Street Plumbing")
    _set_coi(client, w["id"], None)
    assert _ok(client.get(f"/api/bills/{other['id']}"))["on_hold"] is False


def test_the_date_moved_and_another_fact_cleared(client, seed_accounts, db_session):
    v, bill = _held_for_coi(client, seed_accounts, "Ridge Point Masonry", w9=False)
    assert "no W-9 on file" in bill["hold_reason"]
    _age(db_session)
    since = _last_id(db_session)
    _set_coi(client, v["id"], PAST_2, w9_on_file=True)
    events = _assert_kept_for_the_new_date(
        client, db_session, bill, since, f"coi_expired:{PAST_2.isoformat()}"
    )
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert "W-9" not in got["hold_reason"]
    # the W-9 did arrive: said as what is still missing
    assert (
        "Hold kept by SlowBooks Pro for what is still missing: Ridge Point "
        f"Masonry's certificate of insurance expired on {PAST_2.isoformat()}." in events
    ), events


def test_the_date_moved_and_another_fact_still_standing(
    client, seed_accounts, db_session
):
    v, bill = _held_for_coi(client, seed_accounts, "Summit Glass", w9=False)
    _age(db_session)
    since = _last_id(db_session)
    _set_coi(client, v["id"], PAST_2)
    events = _assert_kept_for_the_new_date(
        client, db_session, bill, since, f"coi_expired:{PAST_2.isoformat()},no_w9"
    )
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert "no W-9 on file for Summit Glass" in got["hold_reason"]
    assert [e for e in events if "with the certificate of insurance date" in e]
    # and the date made current then leaves only the W-9
    _set_coi(client, v["id"], TODAY + timedelta(days=90))
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is True
    assert (
        got["hold_reason"]
        == "Placed by SlowBooks Pro: No W-9 on file for Summit Glass."
    )


def test_a_cut_list_of_facts_keeps_its_hold_for_the_new_date(
    client, seed_accounts, seed_customer, db_session
):
    v = _sub(client, "Longview Electric")
    job = _job(client, seed_customer.id)
    for n in range(36):
        b = _ok(_bill(client, seed_accounts, v["id"], job["id"], f"LE-{n:02d}"))
        _ok(_pay(client, seed_accounts, v["id"], b["id"]), 201)
    last = _ok(_bill(client, seed_accounts, v["id"], job["id"], "LE-99"))
    _set_coi(client, v["id"], PAST_1)
    _holds_on(client)
    stored = db_session.get(Bill, last["id"])
    db_session.refresh(stored)
    assert stored.on_hold is True and len(stored.hold_facts) == 500, stored.hold_facts[
        -40:
    ]
    assert stored.hold_facts.startswith(f"coi_expired:{PAST_1.isoformat()},")
    _age(db_session)
    since = _last_id(db_session)
    _set_coi(client, v["id"], PAST_2)
    db_session.refresh(stored)
    assert stored.on_hold is True and stored.hold_placed_by == "program"
    assert stored.hold_facts.startswith(f"coi_expired:{PAST_2.isoformat()},")
    assert len(stored.hold_facts) == 500
    rows = _rows(db_session, "bills", last["id"], since)
    assert len(rows) == 1 and rows[0].username == PROGRAM
    assert "on_hold" not in rows[0].changed_fields
    # read again, the cut list is left as it is
    _age(db_session)
    since = _last_id(db_session)
    _ok(client.post("/api/bills/apply-program-holds"))
    assert _rows(db_session, "bills", last["id"], since) == []


def test_the_cut_last_key_and_the_moved_date_read_together():
    standing = {
        "coi_expired:2026-02-01": {"key": "coi_expired:2026-02-01"},
        "no_w9": {"key": "no_w9"},
        "waiver_missing:123": {"key": "waiver_missing:123"},
    }
    kept, changed = program_holds._still_standing(
        ["coi_expired:2026-01-01", "no_w9", "waiver_missing:12"], standing, True
    )
    assert changed is True
    assert [f["key"] for f in kept] == [
        "coi_expired:2026-02-01",
        "no_w9",
        "waiver_missing:123",
    ]
    kept, changed = program_holds._still_standing(
        ["coi_expired:2026-02-01", "no_w9", "waiver_missing:12"], standing, True
    )
    assert changed is False and len(kept) == 3
    # not cut, a key that is gone is gone
    kept, changed = program_holds._still_standing(
        ["coi_expired:2026-02-01", "waiver_missing:12"], standing, False
    )
    assert changed is True and [f["key"] for f in kept] == ["coi_expired:2026-02-01"]


def test_a_person_released_hold_is_held_again_for_a_new_past_date(
    client, seed_accounts, db_session
):
    """As in round 12: a person's release covers the facts that stood then;
    another past date is a new fact there, and the setting on holds the
    bill again for it, as SlowBooks Pro."""
    v, bill = _held_for_coi(client, seed_accounts, "Harbor Light Paving")
    _ok(client.post(f"/api/bills/{bill['id']}/release-hold"))
    assert _ok(client.get(f"/api/bills/{bill['id']}"))["on_hold"] is False
    _set_coi(client, v["id"], PAST_2)
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is True and got["hold_placed_by"] == "program"
    assert f"expired on {PAST_2.isoformat()}" in got["hold_reason"]


# ── a placed hold is SlowBooks Pro's in the audit log ────────────────────


def _placed(rows):
    return [
        r
        for r in rows
        if r.action == "UPDATE"
        and "on_hold" in (r.changed_fields or [])
        and (r.new_values or {}).get("hold_placed_by") == "program"
    ]


def test_a_hold_placed_on_a_new_bill_is_slowbooks_pros(
    client, seed_accounts, db_session
):
    _holds_on(client)
    v = _sub(client, "Oakmont Framing", w9=False)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    rows = _rows(db_session, "bills", bill["id"])
    assert rows[0].action == "INSERT" and rows[0].username == PERSON
    placed = _placed(rows)
    assert len(placed) == 1
    assert placed[0].username == PROGRAM and placed[0].source == "paperwork missing"
    events = _hold_events(client, bill["id"])
    assert (
        "Put on hold by SlowBooks Pro: No W-9 on file for Oakmont Framing." in events
    ), events


def test_a_hold_placed_by_a_vendors_paperwork_changing_is_slowbooks_pros(
    client, seed_accounts, db_session
):
    _holds_on(client)
    v = _sub(client, "Pinecrest Concrete")
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    assert bill["on_hold"] is False
    _age(db_session)
    since = _last_id(db_session)
    _ok(client.put(f"/api/vendors/{v['id']}", json={"w9_on_file": False}))
    vendor_rows = _rows(db_session, "vendors", v["id"], since)
    assert vendor_rows and all(r.username == PERSON for r in vendor_rows)
    placed = _placed(_rows(db_session, "bills", bill["id"], since))
    assert len(placed) == 1
    assert placed[0].username == PROGRAM and placed[0].source == "paperwork missing"
    assert placed[0].id > vendor_rows[-1].id
    # the Activity names SlowBooks Pro and the fact, and guesses at no one
    events = _hold_events(client, bill["id"])
    assert (
        "Put on hold by SlowBooks Pro: No W-9 on file for Pinecrest Concrete." in events
    ), events
    assert not any("after a change by" in e for e in events)


def test_a_hold_placed_by_turning_the_setting_on_is_slowbooks_pros(
    client, seed_accounts, db_session
):
    v = _sub(client, "Westfield Insulation", w9=False)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    assert bill["on_hold"] is False
    since = _last_id(db_session)
    _holds_on(client)
    settings_rows = _rows(db_session, "settings", since=since)
    assert settings_rows and all(r.username == PERSON for r in settings_rows)
    placed = _placed(_rows(db_session, "bills", bill["id"], since))
    assert len(placed) == 1 and placed[0].username == PROGRAM
    assert placed[0].source == "paperwork missing"


def test_a_hold_placed_by_a_waiver_taken_away_is_slowbooks_pros(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    w = _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is False
    since = _last_id(db_session)
    _ok(client.delete(f"/api/incoming-lien-waivers/{w['id']}"))
    waiver_rows = _rows(db_session, "incoming_lien_waivers", w["id"], since)
    assert waiver_rows and waiver_rows[0].username == PERSON
    placed = _placed(_rows(db_session, "bills", second["id"], since))
    assert len(placed) == 1 and placed[0].username == PROGRAM


def test_a_hold_placed_with_no_change_before_it_names_no_one(
    client, seed_accounts, db_session
):
    """Pay Bills opening, a certificate expired by the date alone: the
    person who opened the page changed nothing, and is not named."""
    _holds_on(client)
    v = _sub(client, "Lakeshore Tile")
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    row = db_session.get(Vendor, v["id"])
    row.coi_expires = PAST_1
    db_session.commit()
    _age(db_session)
    _ok(client.post("/api/bills/apply-program-holds"))
    placed = _placed(_rows(db_session, "bills", bill["id"]))
    assert len(placed) == 1 and placed[0].username == PROGRAM
    events = _hold_events(client, bill["id"])
    assert (
        "Put on hold by SlowBooks Pro: Lakeshore Tile's certificate of insurance "
        f"expired on {PAST_1.isoformat()}." in events
    ), events
