"""An administrator can always put a portal week right (#1805): return an
approved one, code a row for pay, clear away one nobody can finish."""

from app.models.time_entries import TimeEntry, TimeEntryStatus
from tests.test_weekly_timesheets_1805 import (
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
