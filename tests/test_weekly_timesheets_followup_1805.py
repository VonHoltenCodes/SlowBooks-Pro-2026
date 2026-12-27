"""An administrator can always put a portal week right (#1805): return an
approved one, code a row for pay, clear away one nobody can finish."""

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

import app as app_package
from app.main import app
from app.models.jobs import Job
from app.models.settings import Settings
from app.models.time_entries import TimeEntry, TimeEntryStatus
from app.services import job_costing, nonprofit
from tests.test_prevailing_wage_1654 import book
from tests.test_union_options_1654 import mini, set_options
from tests.test_weekly_timesheets_1805 import (
    HEADERS,
    PORTAL,
    WEEK,
    dimensions,
    employee,
    get_week,
    review,
    row,
    save,
)


def approved_week(client, db_session, name="Fixable", hours=8):
    eid, portal = employee(client, name)
    a, _, work, _, _, job = dimensions(db_session)
    r = save(portal, get_week(portal)["version"], [row(work, hours, a, job)], True)
    assert r.status_code == 200, r.text
    r = review(client, eid, r.json()["version"], True)
    assert r.status_code == 200, r.text
    return eid, portal, r.json(), (a, work, job)


def pay(client, eid):
    r = client.post(
        "/api/payroll",
        json={
            "period_start": WEEK,
            "period_end": "2026-09-20",
            "pay_date": "2026-09-25",
            "stubs": [{"employee_id": eid, "use_time_entries": True}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_an_approved_week_goes_back_to_the_employee(client, db_session):
    eid, portal, week, (a, work, job) = approved_week(client, db_session)
    # one row is not decided alone, and the refusal names a screen that works
    for r in (
        client.put(
            f"/api/time-entries/{week['entries'][0]['id']}", json={"hours_regular": 4}
        ),
        client.post(f"/api/time-entries/{week['entries'][0]['id']}/reject"),
    ):
        assert r.status_code == 409
        assert "Weekly Review" in r.json()["detail"]
    assert review(client, eid, week["version"], True).status_code == 409
    assert review(client, eid, week["version"], False).status_code == 422
    r = review(client, eid, week["version"], False, "Four hours, not eight")
    assert r.status_code == 200, r.text
    entry = db_session.query(TimeEntry).one()
    assert entry.status == TimeEntryStatus.REJECTED
    assert entry.approved_by is None and entry.approved_at is None
    r = save(portal, get_week(portal)["version"], [row(work, 4, a, job)], True)
    assert r.status_code == 200, r.text
    r = review(client, eid, r.json()["version"], True)
    assert r.status_code == 200, r.text
    assert r.json()["total"] == "4.00"


def test_returning_a_week_drops_the_split_the_approval_made(client, db_session):
    eid, portal = employee(client, "Splits")
    _, _, work, *_ = dimensions(db_session)
    long_week = {**row(work, 0), "hours": [9, 9, 9, 9, 9, 0, 0]}
    r = save(portal, get_week(portal)["version"], [long_week], True)
    r = review(client, eid, r.json()["version"], True)
    entries = db_session.query(TimeEntry).all()
    assert sum(e.hours_overtime for e in entries) == 5
    r = review(client, eid, r.json()["version"], False, "Check Friday")
    assert r.status_code == 200, r.text
    db_session.expire_all()
    assert sum(e.hours_overtime for e in entries) == 0
    assert sum(e.hours_regular for e in entries) == 45


def test_a_paid_week_is_returned_after_its_pay_run_is_voided(
    client, db_session, seed_accounts
):
    eid, portal, _, _ = approved_week(client, db_session)
    run = pay(client, eid)
    assert client.post(f"/api/payroll/{run['id']}/process").status_code == 200
    r = review(client, eid, get_week(portal)["version"], False, "Wrong hours")
    assert r.status_code == 409
    assert "Void the pay run first" in r.json()["detail"]
    r = client.post(f"/api/payroll/{run['id']}/void")
    assert r.status_code == 200, r.text
    r = review(client, eid, get_week(portal)["version"], False, "Wrong hours")
    assert r.status_code == 200, r.text
    assert get_week(portal)["editable"]


def test_a_job_costed_week_is_returned_after_the_cost_is_voided(
    client, db_session, seed_accounts
):
    assert client.post("/api/cost-types/setup-offsets").status_code == 200
    eid, portal, week, _ = approved_week(client, db_session)
    r = client.post(f"/api/time-entries/{week['entries'][0]['id']}/post-to-job")
    assert r.status_code == 200, r.text
    refused = review(client, eid, get_week(portal)["version"], False, "Wrong job")
    assert refused.status_code == 409
    assert "cost entry first" in refused.json()["detail"]
    r = client.post(f"/api/job-costs/{r.json()['job_cost_id']}/void")
    assert r.status_code == 200, r.text
    r = review(client, eid, get_week(portal)["version"], False, "Wrong job")
    assert r.status_code == 200, r.text


def _week_on(client, portal, eid, week, rows):
    """The rows submitted and approved for a week of a test's own."""
    version = portal.get(PORTAL, params={"week": week}).json()["version"]
    r = portal.post(
        PORTAL,
        json={"week": week, "version": version, "rows": rows, "submit": True},
        headers=HEADERS,
    )
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/time-entries/weekly/review",
        json={
            "employee_id": eid,
            "week": week,
            "version": r.json()["version"],
            "approve": True,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_an_administrator_codes_portal_time_for_a_prevailing_wage_job(
    client, db_session, seed_accounts
):
    b = book(client, union=False)
    eid, portal = employee(client, "Prevail")
    _, _, work, *_ = dimensions(db_session)
    owner = db_session.get(Job, b["school"]).customer_id
    week = _week_on(
        client, portal, eid, "2026-07-06", [row(work, 8, owner, b["school"])]
    )
    url = f"/api/time-entries/{week['entries'][0]['id']}"
    body = {
        "period_start": "2026-07-06",
        "period_end": "2026-07-12",
        "pay_date": "2026-07-17",
        "stubs": [{"employee_id": eid, "use_time_entries": True}],
    }
    assert client.post("/api/payroll", json=body).status_code == 422
    # the hours, the date and the job stay the employee's
    for change in (
        {"hours_regular": 4},
        {"date": "2026-07-07"},
        {"job_id": b["shop"]},
        {"customer_id": None},
        {"union_split_by_hand": True},
        {"status": "draft"},
    ):
        r = client.put(url, json={**change, "union_classification_id": b["lab"]})
        assert r.status_code == 409, (change, r.text)
    code = client.post(
        "/api/cost-codes", json={"code": "01", "name": "Site", "cost_type": "labor"}
    ).json()["id"]
    # what stands may be sent back with the coding
    r = client.put(
        url,
        json={
            "union_classification_id": b["lab"],
            "cost_code_id": code,
            "hours_regular": 8,
            "job_id": b["school"],
            "status": "approved",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["union_classification_id"] == b["lab"]
    assert r.json()["cost_code_id"] == code
    assert r.json()["status"] == "approved" and r.json()["hours_regular"] == 8
    r = client.post("/api/payroll", json=body)
    assert r.status_code == 201, r.text
    # paid: the coding is what it was paid by
    assert client.put(url, json={"cost_code_id": None}).status_code == 400


def test_only_an_administrator_codes_portal_time(client, db_session):
    _, _, week, _ = approved_week(client, db_session)
    token = client.post(
        "/api/tokens", json={"label": "clerk", "role": "bookkeeper"}
    ).json()["token"]
    clerk = TestClient(app)
    clerk.headers["Authorization"] = f"Bearer {token}"
    url = f"/api/time-entries/{week['entries'][0]['id']}"
    assert clerk.put(url, json={"cost_code_id": None}).status_code == 403
    assert client.put(url, json={"cost_code_id": None}).status_code == 200


def test_a_new_classification_splits_an_approved_week_by_its_sheet(
    client, db_session, seed_accounts
):
    m = mini(client, options={"overtime_rule": {"daily_after_hours": 8}})
    eid, portal = employee(client, "Member")
    _, _, work, *_ = dimensions(db_session)
    r = client.put(
        f"/api/employees/{eid}",
        json={
            "union_local_id": m["local"],
            "union_classification_id": m["cls"]["Journeyman"],
        },
    )
    assert r.status_code == 200, r.text
    week = _week_on(client, portal, eid, "2026-07-06", [row(work, 10)])
    entry = db_session.query(TimeEntry).one()
    assert (entry.hours_regular, entry.hours_overtime) == (8, 2)
    # the option alone leaves the approved split; a sheet with a later limit
    # behind another classification does not
    url = f"/api/time-entries/{week['entries'][0]['id']}"
    set_options(client, m["sheet"], {"overtime_rule": {"daily_after_hours": 9}})
    r = client.put(url, json={"union_second_wage": True})
    assert r.status_code == 200, r.text
    assert (r.json()["hours_regular"], r.json()["hours_overtime"]) == (8, 2)
    r = client.put(url, json={"union_classification_id": m["cls"]["Apprentice 1"]})
    assert r.status_code == 200, r.text
    assert (r.json()["hours_regular"], r.json()["hours_overtime"]) == (9, 1)
    assert r.json()["status"] == "approved"


def _delete_week(client, eid, version):
    return client.delete(
        "/api/time-entries/weekly",
        params={"employee_id": eid, "week": WEEK, "version": version},
    )


def _pending(client, eid):
    rows = client.get(
        "/api/time-entries/summary",
        params={"period_start": WEEK, "period_end": "2026-09-20"},
    ).json()
    return sum(r["pending_count"] for r in rows if r["employee_id"] == eid)


def test_a_draft_left_by_an_employee_who_left_is_cleared_away(
    client, db_session, seed_accounts
):
    eid, portal = employee(client, "Leaver")
    _, _, work, *_ = dimensions(db_session)
    office = client.post(
        "/api/time-entries",
        json={"employee_id": eid, "date": "2026-09-15", "hours_regular": 3},
    ).json()["id"]
    client.post(f"/api/time-entries/{office}/approve", json={})
    draft = save(portal, get_week(portal)["version"], [row(work, 8)]).json()
    r = client.put(f"/api/employees/{eid}", json={"is_active": False})
    assert r.status_code == 200, r.text
    assert _pending(client, eid) == 1
    run = pay(client, eid)
    assert "not approved and not paid" in str(run)
    assert client.delete(f"/api/payroll/{run['id']}").status_code == 200

    portal_row = next(e for e in draft["entries"] if e["portal_entered"])
    r = client.delete(f"/api/time-entries/{portal_row['id']}")
    assert r.status_code == 409 and "Weekly Review" in r.json()["detail"]
    assert _delete_week(client, eid, "0" * 64).status_code == 409
    version = client.get(
        "/api/time-entries/weekly", params={"employee_id": eid, "week": WEEK}
    ).json()["version"]
    r = _delete_week(client, eid, version)
    assert r.status_code == 200, r.text
    assert r.json()["count"] == 1
    # the office's own entry stays, and nothing waits any more
    assert [e.id for e in db_session.query(TimeEntry).all()] == [office]
    assert _pending(client, eid) == 0
    assert "not approved and not paid" not in str(pay(client, eid))


def test_only_a_draft_or_returned_week_is_deleted(client, db_session):
    eid, portal, week, _ = approved_week(client, db_session)
    r = _delete_week(client, eid, week["version"])
    assert r.status_code == 409 and "Return this week first" in r.json()["detail"]
    returned = review(client, eid, week["version"], False, "Not worked").json()
    assert portal.delete(
        "/api/time-entries/weekly",
        params={"employee_id": eid, "week": WEEK, "version": returned["version"]},
    ).status_code in (401, 403)
    assert _delete_week(client, eid, returned["version"]).status_code == 200
    assert db_session.query(TimeEntry).count() == 0
    empty = get_week(portal)
    assert empty["editable"] and not empty["entries"]
    assert _delete_week(client, eid, empty["version"]).status_code == 409
    assert _delete_week(client, 10**6, empty["version"]).status_code == 404


def test_portal_time_weighs_an_allocation_only_once_approved(client, db_session):
    eid, portal = employee(client, "Weights")
    a, _, work, _, _, job = dimensions(db_session)
    office = {"employee_id": eid, "date": "2026-09-15", "job_id": job}
    r = client.post("/api/time-entries", json={**office, "hours_regular": 2})
    assert r.status_code == 201, r.text
    office_id = r.json()["id"]

    def weights():
        rule = SimpleNamespace(
            basis="hours", targets=[SimpleNamespace(id=1, job_id=job)]
        )
        db_session.expire_all()
        functional = nonprofit.allocation_weights(db_session, rule, None, None)
        overhead = job_costing.allocation_weights(
            db_session, "hours", [job], None, None
        )
        return functional[1], overhead[job]

    # the office's draft counts, as it always has
    assert weights() == (2, 2)
    rows = [row(work, 8, a, job)]
    r = save(portal, get_week(portal)["version"], rows)
    assert weights() == (2, 2)
    r = save(portal, r.json()["version"], rows, True)
    assert weights() == (2, 2)
    client.post(f"/api/time-entries/{office_id}/approve", json={})
    version = get_week(portal)["version"]
    r = review(client, eid, version, True)
    assert r.status_code == 200, r.text
    assert weights() == (10, 10)
    r = review(client, eid, r.json()["version"], False, "Wrong job")
    assert weights() == (2, 2)


def test_the_office_notes_are_not_sent_to_the_employee(client, db_session):
    eid, portal = employee(client, "Private")
    _, _, work, *_ = dimensions(db_session)
    r = client.post(
        "/api/time-entries",
        json={
            "employee_id": eid,
            "date": WEEK,
            "hours_regular": 2,
            "notes": "Sent home early",
        },
    )
    assert r.status_code == 201, r.text
    sheet = get_week(portal)
    assert "Sent home early" not in str(sheet)
    mine = {**row(work, 1), "notes": "Filing"}
    saved = save(portal, sheet["version"], [mine])
    assert saved.status_code == 200, saved.text
    assert "Sent home early" not in saved.text and "Filing" in saved.text
    office = client.get(
        "/api/time-entries/weekly", params={"employee_id": eid, "week": WEEK}
    )
    assert "Sent home early" in office.text


def test_rejected_office_time_does_not_fill_the_day(client, db_session):
    eid, portal = employee(client, "Capped")
    _, _, work, *_ = dimensions(db_session)
    r = client.post(
        "/api/time-entries",
        json={"employee_id": eid, "date": WEEK, "hours_regular": 20},
    )
    assert save(portal, get_week(portal)["version"], [row(work, 8)]).status_code == 422
    client.post(f"/api/time-entries/{r.json()['id']}/reject")
    sheet = get_week(portal)
    assert Decimal(sheet["total"]) == 0
    r = save(portal, sheet["version"], [row(work, 8)], True)
    assert r.status_code == 200, r.text
    assert r.json()["total"] == "8.00"
    # the employee's own returned hours are still the week to correct
    r = review(client, eid, r.json()["version"], False, "Check")
    assert r.json()["total"] == "8.00"


def test_log_time_takes_the_customer_from_the_job(client, db_session):
    eid, _ = employee(client, "Jobs")
    a, b, work, _, _, job = dimensions(db_session)
    body = {"employee_id": eid, "date": WEEK, "hours_regular": 2, "job_id": job}
    for extra in ({"work_type_id": work}, {"billable": True}):
        r = client.post("/api/time-entries", json={**body, **extra})
        assert r.status_code == 201, r.text
        assert r.json()["customer_id"] == a
    r = client.post("/api/time-entries", json={**body, "customer_id": b})
    assert r.status_code == 422
    # and on an entry logged to the job alone, marked billable afterwards
    r = client.post("/api/time-entries", json=body)
    r = client.put(f"/api/time-entries/{r.json()['id']}", json={"billable": True})
    assert r.status_code == 200, r.text
    assert r.json()["customer_id"] == a
    # billable time still needs somebody to bill
    del body["job_id"]
    r = client.post("/api/time-entries", json={**body, "billable": True})
    assert r.status_code == 422


def test_an_id_past_the_database_is_refused_not_an_error(client, db_session):
    eid, portal = employee(client, "Huge")
    a, _, work, *_ = dimensions(db_session)
    version = get_week(portal)["version"]
    huge = 2**70
    for bad in (row(huge, 8, a), row(work, 8, huge), row(work, 8, a, huge)):
        assert save(portal, version, [bad]).status_code == 422
    assert review(client, huge, version, True).status_code == 422
    params = {"employee_id": huge, "week": WEEK, "version": version}
    assert client.get("/api/time-entries/weekly", params=params).status_code == 422
    assert client.delete("/api/time-entries/weekly", params=params).status_code == 422
    body = {"employee_id": eid, "date": WEEK, "hours_regular": 1}
    for name in ("employee_id", "customer_id", "work_type_id", "job_id"):
        r = client.post("/api/time-entries", json={**body, name: huge})
        assert r.status_code == 422, name


def test_a_week_far_ahead_is_refused(client, db_session):
    _, portal = employee(client, "Ahead")
    _, _, work, *_ = dimensions(db_session)
    this_week = date.today() - timedelta(days=date.today().weekday())
    near = {"week": (this_week + timedelta(weeks=8)).isoformat()}
    far = {"week": (this_week + timedelta(weeks=9)).isoformat()}
    r = portal.get(PORTAL, params=near)
    assert r.status_code == 200, r.text
    body = {"version": r.json()["version"], "rows": [row(work, 8)]}
    assert portal.post(PORTAL, json={**near, **body}, headers=HEADERS).is_success
    for r in (
        portal.get(PORTAL, params=far),
        portal.post(PORTAL, json={**far, **body}, headers=HEADERS),
    ):
        assert r.status_code == 422
        assert r.json()["detail"] == "Choose a week no more than 8 weeks from now"


def _switch(client, on):
    r = client.put("/api/settings", json={"feature_portal_timesheets": on})
    assert r.status_code == 200, r.text
    return r.json()


def test_the_portal_has_no_timesheets_until_they_are_turned_on(client, db_session):
    _, portal = employee(client, "Switched")
    a, _, work, *_ = dimensions(db_session)
    # an upgraded company has no row for the switch
    db_session.query(Settings).filter_by(key="feature_portal_timesheets").delete()
    db_session.commit()
    home = portal.get("/portal/")
    assert home.status_code == 200 and "imesheet" not in home.text
    for visitor in (portal, TestClient(app)):
        for r in (
            visitor.get("/portal/timesheets"),
            visitor.get(PORTAL, params={"week": WEEK}),
            visitor.get(PORTAL, params={"week": "never"}),
            visitor.post(PORTAL, json={}, headers=HEADERS),
            save(visitor, "0" * 64, [row(work, 8, a)]),
        ):
            assert r.status_code == 404, r.text
            assert "Farm" not in r.text
    _switch(client, "true")
    assert 'href="/portal/timesheets"' in portal.get("/portal/").text
    assert portal.get("/portal/timesheets").status_code == 200
    assert get_week(portal)["customers"]


def test_turned_off_again_the_time_stays_and_can_be_reviewed(client, db_session):
    eid, portal = employee(client, "Stopped")
    _, _, work, *_ = dimensions(db_session)
    r = save(portal, get_week(portal)["version"], [row(work, 8)], True)
    notes = _switch(client, "false")["feature_notes"]
    assert len(notes) == 1
    assert notes[0].startswith("1 time entry employees entered (1 waiting for review)")
    assert portal.get(PORTAL, params={"week": WEEK}).status_code == 404
    assert review(client, eid, r.json()["version"], True).status_code == 200


def test_the_switch_says_what_employees_will_see():
    js = (Path(app_package.__file__).parent / "static/js/app.js").read_text("utf-8")
    text = js[js.index("portal_timesheets: {") :].split("\n        //")[0]
    assert (
        "Employees will see the names of your active customers and jobs to pick from."
        in text
    )
