"""A hold SlowBooks Pro placed does not outlive its paperwork (round 13,
from #1569).

When the facts a program hold was placed for (bills.hold_facts) are read
again (whenever holds are looked at, and when a waiver, a W-9 or a
certificate date is recorded):
- every fact cleared: SlowBooks Pro releases its own hold, and the audit
  log has the release as SlowBooks Pro's, with "paperwork on file";
- some remain: the hold stays, naming only what is still missing;
- a person's hold is never touched, and a hold a person released stays
  released for the facts that stood then.
This holds with the automatic-hold setting on or off.
"""

from datetime import timedelta

from app.models.audit import AuditLog
from app.models.bills import BillHoldRelease
from app.models.contacts import Vendor
from tests.test_document_activity_894 import _age
from tests.test_incoming_lien_waivers_1569 import (
    TODAY,
    _bill,
    _holds_on,
    _job,
    _ok,
    _pay,
    _paid_draw,
    _sub,
    _waiver,
)


def _bill_rows(db_session, bill_id):
    return (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "bills", AuditLog.record_id == bill_id)
        .order_by(AuditLog.id)
        .all()
    )


def _hold_events(client, bill_id):
    events = _ok(client.get(f"/api/activity?type=bill&id={bill_id}&tz_offset=0"))[
        "events"
    ]
    return [e["text"] for e in events if e["kind"] == "hold"]


def test_the_waiver_recorded_lifts_the_hold_it_was_waiting_for(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    assert second["on_hold"] is True and second["hold_placed_by"] == "program"
    _age(db_session)
    _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)

    got = _ok(client.get(f"/api/bills/{second['id']}"))
    assert got["on_hold"] is False
    assert got["hold_reason"] is None and got["hold_placed_by"] is None
    assert got["hold_suggestions"] == []

    # the audit log has the release as SlowBooks Pro's, and why
    lifted = [
        r
        for r in _bill_rows(db_session, second["id"])
        if r.action == "UPDATE"
        and (r.old_values or {}).get("hold_placed_by") == "program"
        and (r.new_values or {}).get("on_hold") in (False, "false", 0)
    ]
    assert len(lifted) == 1
    assert lifted[0].username == "SlowBooks Pro"
    assert lifted[0].source == "paperwork on file"
    # no person's release is recorded for it
    assert (
        db_session.query(BillHoldRelease)
        .filter(BillHoldRelease.bill_id == second["id"])
        .count()
        == 0
    )
    assert (
        "Hold released by SlowBooks Pro: the paperwork it was placed for is on "
        "file or no longer needed." in _hold_events(client, second["id"])
    )
    # the bill pays
    _ok(_pay(client, seed_accounts, v["id"], second["id"], amount=100), 201)


def test_a_fact_that_comes_back_holds_the_bill_again(
    client, seed_accounts, seed_customer
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    w = _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is False
    # lifted by SlowBooks Pro, not released by a person: the waiver taken
    # away puts the hold back
    _ok(client.delete(f"/api/incoming-lien-waivers/{w['id']}"))
    again = _ok(client.get(f"/api/bills/{second['id']}"))
    assert again["on_hold"] is True and again["hold_placed_by"] == "program"


def test_some_paperwork_on_file_keeps_the_hold_for_what_is_still_missing(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    v = _sub(client, "Lakeview Masonry", w9=False)
    job = _job(client, seed_customer.id)
    first = _ok(_bill(client, seed_accounts, v["id"], job["id"], "L-1"))
    assert first["on_hold"] is True
    # a person releases the first and pays it: a paid draw with no waiver
    _ok(client.post(f"/api/bills/{first['id']}/release-hold"))
    _ok(_pay(client, seed_accounts, v["id"], first["id"]), 201)
    second = _ok(_bill(client, seed_accounts, v["id"], job["id"], "L-2"))
    assert second["on_hold"] is True and second["hold_placed_by"] == "program"
    assert "No W-9 on file" in second["hold_reason"]
    assert "bill L-1 was paid" in second["hold_reason"]

    _age(db_session)
    _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    got = _ok(client.get(f"/api/bills/{second['id']}"))
    assert got["on_hold"] is True and got["hold_placed_by"] == "program"
    assert got["hold_reason"] == (
        "Placed by SlowBooks Pro: No W-9 on file for Lakeview Masonry."
    )
    narrowed = [
        r for r in _bill_rows(db_session, second["id"]) if r.username == "SlowBooks Pro"
    ]
    assert narrowed and narrowed[-1].new_values.get("hold_facts") == "no_w9"
    assert (
        "Hold kept by SlowBooks Pro for what is still missing: No W-9 on file "
        "for Lakeview Masonry." in _hold_events(client, second["id"])
    )

    # the W-9 recorded clears the rest
    _ok(client.put(f"/api/vendors/{v['id']}", json={"w9_on_file": True}))
    assert _ok(client.get(f"/api/bills/{second['id']}"))["on_hold"] is False


def test_a_persons_hold_is_never_lifted(client, seed_accounts, seed_customer):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(
        client.post(
            f"/api/bills/{second['id']}/hold", json={"reason": "Waiting on the count"}
        )
    )
    _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    _ok(client.post("/api/bills/apply-program-holds"))
    got = _ok(client.get(f"/api/bills/{second['id']}"))
    assert got["on_hold"] is True and got["hold_placed_by"] is None
    assert got["hold_reason"] == "Waiting on the count"


def test_a_hold_a_person_released_stays_released(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    _ok(client.post(f"/api/bills/{second['id']}/release-hold"))
    released = (
        db_session.query(BillHoldRelease)
        .filter(BillHoldRelease.bill_id == second["id"])
        .count()
    )
    assert released
    # the moments a hold is read again leave it released
    _ok(client.put(f"/api/vendors/{v['id']}", json={"notes": "checked"}))
    _ok(client.post("/api/bills/apply-program-holds"))
    w = _ok(_waiver(client, v["id"], bill_id=first["id"]), 201)
    _ok(client.delete(f"/api/incoming-lien-waivers/{w['id']}"))
    got = _ok(client.get(f"/api/bills/{second['id']}"))
    assert got["on_hold"] is False
    assert (
        db_session.query(BillHoldRelease)
        .filter(BillHoldRelease.bill_id == second["id"])
        .count()
        == released
    )


def test_with_the_setting_off_a_stale_program_hold_is_still_lifted(
    client, seed_accounts, db_session
):
    _holds_on(client)
    past = TODAY - timedelta(days=3)
    v = _sub(client, "Quarry Road Glazing", coi=past)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    assert bill["on_hold"] is True and "certificate of insurance" in bill["hold_reason"]
    _holds_on(client, on=False)
    # a new certificate date written straight to the vendor: nothing told
    # the holds, so Pay Bills opening reads them again
    row = db_session.get(Vendor, v["id"])
    row.coi_expires = TODAY + timedelta(days=300)
    db_session.commit()
    answer = _ok(client.post("/api/bills/apply-program-holds"))
    assert answer["enabled"] is False and answer["placed"] == 0
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is False and got["hold_placed_by"] is None
    # and with it off, nothing is held again
    row.coi_expires = past
    db_session.commit()
    _ok(client.post("/api/bills/apply-program-holds"))
    assert _ok(client.get(f"/api/bills/{bill['id']}"))["on_hold"] is False


def test_a_payment_reads_the_hold_again_before_it_refuses(
    client, seed_accounts, db_session
):
    _holds_on(client)
    v = _sub(client, "Harbor Tile", w9=False)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    assert bill["on_hold"] is True
    _holds_on(client, on=False)
    row = db_session.get(Vendor, v["id"])
    row.w9_on_file = True
    db_session.commit()
    _ok(_pay(client, seed_accounts, v["id"], bill["id"]), 201)
