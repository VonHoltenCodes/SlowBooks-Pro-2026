"""Round 15 on the holds from the paperwork (#1569), P14-1.

A hold SlowBooks Pro placed whose own facts are all gone while another fact
stands for the bill was written as a release and, in the same second, a new
hold: the bill's Activity said its paperwork was on file though the bill
was never payable. With the setting on the hold is now kept, in one row as
SlowBooks Pro's, naming what is missing now. With the setting off nothing
new holds a bill, so that hold is released as before; and a fact a person
released does not keep it.

The release's sentence is true of a voided payment too: the paper it
waited for was not recorded, it stopped being needed.
"""

from datetime import timedelta

from app.models.bills import Bill, BillHoldRelease
from tests.test_document_activity_894 import _age
from tests.test_incoming_lien_waivers_1569 import (
    TODAY,
    _bill,
    _holds_on,
    _ok,
    _paid_draw,
    _sub,
)
from tests.test_program_holds_r14 import (
    PROGRAM,
    _hold_events,
    _last_id,
    _rows,
    _set_coi,
)

PAST = TODAY - timedelta(days=30)
RELEASED = (
    "Hold released by SlowBooks Pro: the paperwork it was placed for is on "
    "file or no longer needed."
)


def _held_for_w9(client, seed_accounts, name):
    _holds_on(client)
    v = _sub(client, name, w9=False)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    assert bill["on_hold"] is True and bill["hold_placed_by"] == "program"
    assert bill["hold_reason"] == f"Placed by SlowBooks Pro: No W-9 on file for {name}."
    return v, bill


def _assert_one_kept_row(client, db_session, bill, since, facts):
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is True and got["hold_placed_by"] == "program"
    stored = db_session.get(Bill, bill["id"])
    db_session.refresh(stored)
    assert stored.hold_facts == facts
    rows = _rows(db_session, "bills", bill["id"], since)
    assert len(rows) == 1, [(r.username, r.source, r.changed_fields) for r in rows]
    assert (rows[0].username, rows[0].source) == (PROGRAM, "paperwork on file")
    # the hold itself never moved: only what it says and stands on
    assert set(rows[0].changed_fields) <= {"hold_reason", "hold_facts"}
    events = _hold_events(client, bill["id"])
    assert not [e for e in events if "released" in e], events
    assert len([e for e in events if e.startswith("Put on hold")]) == 1, events
    return got, events


def test_the_paper_arrives_as_another_goes_missing_in_one_save(
    client, seed_accounts, db_session
):
    v, bill = _held_for_w9(client, seed_accounts, "Gate Glazing")
    _age(db_session)
    since = _last_id(db_session)
    _set_coi(client, v["id"], PAST, w9_on_file=True)
    got, events = _assert_one_kept_row(
        client, db_session, bill, since, f"coi_expired:{PAST.isoformat()}"
    )
    assert "W-9" not in got["hold_reason"]
    assert (
        "Hold kept by SlowBooks Pro for what is still missing: Gate Glazing's "
        f"certificate of insurance expired on {PAST.isoformat()}." in events
    ), events
    # looked at again, nothing more is written
    _age(db_session)
    since = _last_id(db_session)
    _ok(client.post("/api/bills/apply-program-holds"))
    assert _rows(db_session, "bills", bill["id"], since) == []


def test_a_fact_that_arose_while_held_keeps_the_hold_when_the_first_goes(
    client, seed_accounts, db_session
):
    v, bill = _held_for_w9(client, seed_accounts, "Tall Pine Electric")
    # the certificate expires while the bill is already held for the W-9:
    # the hold is left as it is
    _set_coi(client, v["id"], PAST)
    assert (
        "certificate" not in _ok(client.get(f"/api/bills/{bill['id']}"))["hold_reason"]
    )
    _age(db_session)
    since = _last_id(db_session)
    _ok(client.put(f"/api/vendors/{v['id']}", json={"w9_on_file": True}))
    got, _events = _assert_one_kept_row(
        client, db_session, bill, since, f"coi_expired:{PAST.isoformat()}"
    )
    assert got["hold_reason"] == (
        "Placed by SlowBooks Pro: Tall Pine Electric's certificate of insurance "
        f"expired on {PAST.isoformat()}."
    )


def test_a_voided_payment_with_the_certificate_expired_keeps_the_hold(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    held = _ok(client.get(f"/api/bills/{second['id']}"))
    assert held["on_hold"] is True and "waiver" in held["hold_reason"]
    _set_coi(client, v["id"], PAST)
    payment = _ok(client.get(f"/api/bill-payments?vendor_id={v['id']}"))[0]
    _age(db_session)
    since = _last_id(db_session)
    _ok(client.post(f"/api/bill-payments/{payment['id']}/void"))
    _ok(client.post("/api/bills/apply-program-holds"))
    got, events = _assert_one_kept_row(
        client, db_session, second, since, f"coi_expired:{PAST.isoformat()}"
    )
    assert "waiver" not in got["hold_reason"]
    assert [e for e in events if e.startswith("Hold kept by SlowBooks Pro")], events


def test_with_the_setting_off_the_hold_is_released_and_nothing_new_holds(
    client, seed_accounts, db_session
):
    v, bill = _held_for_w9(client, seed_accounts, "Low Tide Concrete")
    _holds_on(client, on=False)
    _age(db_session)
    since = _last_id(db_session)
    _set_coi(client, v["id"], PAST, w9_on_file=True)
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is False and got["hold_placed_by"] is None
    rows = _rows(db_session, "bills", bill["id"], since)
    assert len(rows) == 1 and rows[0].username == PROGRAM
    assert "on_hold" in rows[0].changed_fields
    assert RELEASED in _hold_events(client, bill["id"])


def test_a_fact_a_person_released_does_not_keep_the_hold(
    client, seed_accounts, db_session
):
    _holds_on(client)
    v = _sub(client, "Far Field Fencing", coi=PAST)
    bill = _ok(_bill(client, seed_accounts, v["id"]))
    assert bill["on_hold"] is True
    # a person releases the hold for the expired certificate
    _ok(client.post(f"/api/bills/{bill['id']}/release-hold"))
    assert (
        db_session.query(BillHoldRelease)
        .filter(BillHoldRelease.bill_id == bill["id"])
        .count()
        == 1
    )
    # the W-9 taken off holds the bill again, for the W-9 alone
    _ok(client.put(f"/api/vendors/{v['id']}", json={"w9_on_file": False}))
    again = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert again["on_hold"] is True
    assert again["hold_reason"] == (
        "Placed by SlowBooks Pro: No W-9 on file for Far Field Fencing."
    )
    # and the W-9 back releases it: the certificate was a person's to waive
    _age(db_session)
    _ok(client.put(f"/api/vendors/{v['id']}", json={"w9_on_file": True}))
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is False and got["hold_placed_by"] is None
    assert RELEASED in _hold_events(client, bill["id"])
