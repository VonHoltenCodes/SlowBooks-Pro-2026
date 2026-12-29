"""Employee weekly sheets are native time, not another payroll or billing ledger."""

from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.contacts import Customer
from app.models.items import Item, ItemType
from app.models.jobs import Job
from app.models.payroll import Employee
from app.models.time_entries import TimeEntry, TimeEntryStatus

WEEK = "2026-09-14"
PORTAL = "/portal/timesheets/data"
HEADERS = {"X-Timesheet-Request": "1"}


def employee(client, name):
    # off until a company turns it on
    on = client.put("/api/settings", json={"feature_portal_timesheets": "true"})
    assert on.status_code == 200, on.text
    response = client.post(
        "/api/employees",
        json={
            "first_name": name,
            "last_name": "Tester",
            "pay_type": "hourly",
            "pay_rate": 20,
            "work_state": "TX",
        },
    )
    assert response.status_code == 201, response.text
    eid = response.json()["id"]
    token = client.post(f"/api/employees/{eid}/portal-token").json()["portal_token"]
    portal = TestClient(app)
    assert portal.get(f"/portal/{token}", follow_redirects=False).status_code == 303
    return eid, portal


def dimensions(db_session):
    a = Customer(name="Farm A", balance=4321)
    b = Customer(name="Farm B")
    work = Item(name="Bookkeeping", item_type=ItemType.SERVICE, rate=1234)
    payroll = Item(name="Payroll", item_type=ItemType.LABOR)
    product = Item(name="Inventory", item_type=ItemType.PRODUCT)
    db_session.add_all([a, b, work, payroll, product])
    db_session.flush()
    job = Job(name="Farm project", customer_id=a.id)
    db_session.add(job)
    db_session.commit()
    return a.id, b.id, work.id, payroll.id, product.id, job.id


def get_week(portal):
    r = portal.get(PORTAL, params={"week": WEEK})
    assert r.status_code == 200, r.text
    assert "no-store" in r.headers["cache-control"]
    return r.json()


def row(work, hours, customer=None, job=None, billable=False):
    return {
        "customer_id": customer,
        "job_id": job,
        "work_type_id": work,
        "billable": billable,
        "hours": [hours, 0, 0, 0, 0, 0, 0],
    }


def save(portal, version, rows, submit=False, **extra):
    return portal.post(
        PORTAL,
        json={
            "week": WEEK,
            "version": version,
            "rows": rows,
            "submit": submit,
            **extra,
        },
        headers=HEADERS,
    )


def review(client, eid, version, approve, reason=""):
    return client.post(
        "/api/time-entries/weekly/review",
        json={
            "employee_id": eid,
            "week": WEEK,
            "version": version,
            "approve": approve,
            "reason": reason,
        },
    )


def test_weekly_draft_return_approve_payroll_and_report(
    client, db_session, seed_accounts
):
    eid, portal = employee(client, "Employee")
    a, b, work, payroll, _, job = dimensions(db_session)
    rows = [
        row(work, "2.50", a, job, True),
        row(payroll, "1.50", a, billable=True),
        row(work, "3.00", b, billable=True),
        row(work, 1),
    ]
    sheet = get_week(portal)
    assert sheet["customers"] == [
        {"id": a, "name": "Farm A"},
        {"id": b, "name": "Farm B"},
    ]
    assert all(set(i) == {"id", "name"} for i in sheet["work_types"])
    assert all(set(i) == {"id", "name", "customer_id"} for i in sheet["jobs"])
    draft = save(portal, sheet["version"], rows)
    assert draft.status_code == 200, draft.text
    assert draft.json()["total"] == "8.00"
    assert db_session.query(TimeEntry).count() == 4
    submitted = save(portal, draft.json()["version"], rows, True)
    assert submitted.status_code == 200, submitted.text
    assert save(portal, draft.json()["version"], rows, True).status_code == 200
    assert db_session.query(TimeEntry).count() == 4
    assert save(portal, submitted.json()["version"], rows).status_code == 409
    assert portal.post(
        "/api/time-entries/weekly/review",
        json={
            "employee_id": eid,
            "week": WEEK,
            "version": submitted.json()["version"],
            "approve": True,
        },
    ).status_code in (401, 403)
    entry = submitted.json()["entries"][0]
    assert (
        client.post(f"/api/time-entries/{entry['id']}/approve", json={}).status_code
        == 409
    )
    assert (
        client.post(f"/api/time-entries/{entry['id']}/post-to-job").status_code == 400
    )
    assert review(client, eid, submitted.json()["version"], False).status_code == 422
    returned = review(client, eid, submitted.json()["version"], False, "Check hours")
    assert returned.status_code == 200, returned.text
    assert all(e["return_reason"] == "Check hours" for e in returned.json()["entries"])
    resubmitted = save(portal, get_week(portal)["version"], rows, True)
    assert resubmitted.status_code == 200, resubmitted.text
    approved = review(client, eid, resubmitted.json()["version"], True)
    assert approved.status_code == 200, approved.text
    assert not approved.json()["editable"]
    assert all(e["status"] == "approved" for e in approved.json()["entries"])
    assert all(e.approved_by for e in db_session.query(TimeEntry).all())
    report = client.get(
        "/api/time-entries/hours-report",
        params={"start": WEEK, "end": WEEK, "status": "approved"},
    )
    assert report.status_code == 200, report.text
    assert sum(Decimal(r["hours"]) for r in report.json()) == 8
    assert sum(Decimal(r["billable_hours"]) for r in report.json()) == 7
    assert sum(Decimal(r["nonbillable_hours"]) for r in report.json()) == 1
    exported = client.get(
        "/api/time-entries/hours-report",
        params={"start": WEEK, "end": WEEK, "csv_export": True},
    )
    assert exported.status_code == 200 and "Bookkeeping" in exported.text
    pay = client.post(
        "/api/payroll",
        json={
            "period_start": WEEK,
            "period_end": "2026-09-20",
            "pay_date": "2026-09-25",
            "stubs": [{"employee_id": eid, "use_time_entries": True}],
        },
    )
    assert pay.status_code == 201, pay.text
    assert pay.json()["stubs"][0]["gross_pay"] == 160
    assert not get_week(portal)["editable"]
    logs = (
        db_session.query(AuditLog).filter(AuditLog.table_name == "time_entries").all()
    )
    assert any(log.username and log.username.endswith("(portal)") for log in logs)
    assert any(log.username and not log.username.endswith("(portal)") for log in logs)


def test_portal_identity_validation_and_no_duplicate_save(client, db_session):
    eid, portal = employee(client, "First")
    other, other_portal = employee(client, "Second")
    a, b, work, _, product, job = dimensions(db_session)
    sheet = get_week(portal)
    version = sheet["version"]
    valid = [row(work, 8, a, job)]
    for invalid in (
        [row(work, 8, b, job)],
        [row(product, 8, a)],
        [row(work, 8, billable=True)],
        [row(work, "-0.01")],
        [row(work, "0.001")],
        [row(work, 13, a), row(work, 13, b)],
        valid + valid,
    ):
        r = save(portal, version, invalid)
        assert r.status_code == 422, r.text
    assert save(portal, version, valid, employee_id=other).status_code == 422
    assert (
        portal.post(
            PORTAL, json={"week": WEEK, "version": version, "rows": valid}
        ).status_code
        == 403
    )
    assert save(portal, version, valid).status_code == 200
    assert save(portal, version, valid).status_code in (200, 409)
    assert db_session.query(TimeEntry).count() == 1
    assert db_session.query(TimeEntry).one().employee_id == eid
    assert not get_week(other_portal)["entries"]
    assert TestClient(app).get(PORTAL, params={"week": WEEK}).status_code == 401
    db_session.get(Item, work).is_active = False
    db_session.commit()
    assert save(portal, get_week(portal)["version"], valid).status_code == 422
    assert get_week(portal)["entries"][0]["work_type_name"] == "Bookkeeping"


def test_legacy_time_and_weekly_overtime(client, db_session):
    eid, portal = employee(client, "Overtime")
    _, _, work, _, _, _ = dimensions(db_session)
    db_session.add(
        TimeEntry(
            employee_id=eid,
            date=date(2026, 9, 14),
            hours_regular=2,
            source="quickbooks",
            status=TimeEntryStatus.APPROVED,
        )
    )
    db_session.commit()
    r = row(work, 0)
    r["hours"] = [8, 8, 8, 8, 8, 3, 0]
    submitted = save(portal, get_week(portal)["version"], [r], True)
    assert submitted.status_code == 200, submitted.text
    approved = review(client, eid, submitted.json()["version"], True)
    assert approved.status_code == 200, approved.text
    time = db_session.query(TimeEntry).filter(TimeEntry.portal_entered.is_(True)).all()
    assert sum(e.hours_regular for e in time) == 40
    assert sum(e.hours_overtime for e in time) == 3
    assert approved.json()["total"] == "43.00"
    assert (
        db_session.query(TimeEntry)
        .filter(TimeEntry.source.is_not(None))
        .one()
        .hours_regular
        == 2
    )


def test_existing_job_cost_locks_whole_week_and_report_is_admin_only(
    client, db_session
):
    from app.models.job_costing import JobCost

    eid, portal = employee(client, "Locked")
    a, _, work, _, _, job = dimensions(db_session)
    cost = JobCost(number="JCTEST-1805", date=date(2026, 9, 14), job_id=job)
    db_session.add(cost)
    db_session.flush()
    db_session.add(
        TimeEntry(
            employee_id=eid,
            date=date(2026, 9, 14),
            job_id=job,
            job_cost_id=cost.id,
            hours_regular=2,
            status=TimeEntryStatus.APPROVED,
        )
    )
    db_session.commit()
    sheet = get_week(portal)
    assert not sheet["editable"]
    assert save(portal, sheet["version"], [row(work, 2, a, job)]).status_code == 409
    key = client.post(
        "/api/tokens", json={"label": "reader", "role": "readonly"}
    ).json()["token"]
    reader = TestClient(app)
    reader.headers["Authorization"] = f"Bearer {key}"
    assert (
        reader.get(
            "/api/time-entries/weekly", params={"employee_id": eid, "week": WEEK}
        ).status_code
        == 403
    )
    assert (
        reader.get(
            "/api/time-entries/hours-report", params={"start": WEEK, "end": WEEK}
        ).status_code
        == 403
    )


def test_native_api_references_and_legacy_job_only(client, db_session):
    eid, _ = employee(client, "Staff")
    a, b, work, _, product, job = dimensions(db_session)
    body = {"employee_id": eid, "date": WEEK, "hours_regular": 2, "job_id": job}
    assert client.post("/api/time-entries", json=body).status_code == 201
    assert (
        client.post(
            "/api/time-entries", json={**body, "customer_id": b, "work_type_id": work}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/time-entries",
            json={**body, "customer_id": a, "work_type_id": product},
        ).status_code
        == 422
    )
    good = client.post(
        "/api/time-entries",
        json={**body, "customer_id": a, "work_type_id": work, "billable": True},
    )
    assert good.status_code == 201, good.text
    assert good.json()["customer_name"] == "Farm A"
    assert good.json()["work_type_name"] == "Bookkeeping"
    assert (
        client.put(
            f"/api/time-entries/{good.json()['id']}", json={"customer_id": b}
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("hours", "regular", "overtime"),
    [
        ([0, 0, 0, 0, 0, 0, 3], 3, 0),
        ([1, 1, 1, 0, 1, 1, 3], 8, 0),
        ([1, 1, 1, 1, 1, 1, 3], 6, 3),
    ],
)
def test_weekly_classification_counts_worked_days_only(
    client, db_session, hours, regular, overtime
):
    eid, portal = employee(client, "Sunday")
    _, _, work, _, _, _ = dimensions(db_session)
    db_session.get(Employee, eid).work_state = "CA"
    db_session.commit()
    weekly = row(work, 0)
    weekly["hours"] = hours
    submitted = save(portal, get_week(portal)["version"], [weekly], True)
    assert submitted.status_code == 200, submitted.text
    approved = review(client, eid, submitted.json()["version"], True)
    assert approved.status_code == 200, approved.text
    entries = db_session.query(TimeEntry).filter_by(employee_id=eid).all()
    assert sum(e.hours_regular for e in entries) == regular
    assert sum(e.hours_overtime for e in entries) == overtime
    assert sum(e.hours_doubletime for e in entries) == 0
