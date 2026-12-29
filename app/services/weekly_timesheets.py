"""Weekly workflow on native daily TimeEntry records; no financial posting."""

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import json

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.contacts import Customer
from app.models.items import Item, ItemType
from app.models.jobs import Job
from app.models.payroll import Employee
from app.models.time_entries import TimeEntry, TimeEntryStatus as Status
from app.schemas.weekly_timesheets import WeeklySave, WeeklyReview

ZERO = Decimal("0")
# How far past the current week an employee may enter time: a week of leave
# booked ahead is real, a mistyped year is not.
WEEKS_AHEAD = 8
EDITABLE = (Status.DRAFT, Status.REJECTED)
RETURNABLE = (Status.SUBMITTED, Status.APPROVED)
# Why a single portal row cannot be approved, rejected or changed by itself,
# and the screen that does it.
USE_REVIEW = (
    "The employee entered this time in the portal, so it is reviewed a week at "
    "a time. An administrator opens the week from HR → Time Entries → Weekly "
    "Review, and can return it to the employee to correct, approved or not, "
    "until it is paid or posted to a job."
)
USE_REVIEW_DELETE = (
    "The employee entered this time in the portal, so it is deleted a week at a "
    "time. An administrator opens the week from HR → Time Entries → Weekly "
    "Review and deletes it there while it is a draft or returned."
)


# What the office decides about a portal row: how it is paid and costed.
# Everything else on the row is what the employee entered.
OFFICE_FIELDS = {
    "union_classification_id",
    "union_second_wage",
    "union_no_contribution",
    "union_extra_ids",
    "cost_code_id",
}


def changed_field(entry: TimeEntry, fields: dict, skip=()) -> str | None:
    """The first field sent with a value other than the one that stands, if
    any. A field sent back as it stands is no change, so a client can
    round-trip the whole entry."""
    for name, value in fields.items():
        if name in skip:
            continue
        if name == "union_extra_ids":
            from app.services.union_options import entry_extra_ids

            now, value = sorted(entry_extra_ids(entry)), sorted(value or [])
        else:
            now = getattr(entry, name)
        if name == "status":
            now = now.value
        elif name.startswith("hours_"):
            now, value = Decimal(str(now or 0)), Decimal(str(value or 0))
        if now != value:
            return name
    return None


def check_office_change(entry: TimeEntry, fields: dict) -> None:
    """Refuse a change to what the employee entered."""
    if changed_field(entry, fields, OFFICE_FIELDS):
        raise HTTPException(
            409,
            "The employee entered this time in the portal: only its union "
            "classification and options and its cost code can be set here. "
            "To correct anything else, return the week to the employee from "
            "HR → Time Entries → Weekly Review.",
        )


# An approval covers the entry as it stood. Said when a change is sent to an
# approved entry the office entered.
APPROVED_STANDS = (
    "This time entry is approved. Reject it, change it and submit it again."
)


def check_approved_change(entry: TimeEntry, fields: dict) -> None:
    """Refuse a change to an approved office entry: what a person approved
    stays as approved until it is rejected. The status has its own refusal
    in the route."""
    if changed_field(entry, fields, {"status"}):
        raise HTTPException(409, APPROVED_STANDS)


def monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def days(week: date) -> list[date]:
    if week != monday(week) or week.year < 1900 or week.year > 9998:
        raise HTTPException(422, "Choose a Monday for the week start")
    return [week + timedelta(days=i) for i in range(7)]


def check_not_far_ahead(week: date) -> None:
    if days(week)[0] > monday(date.today()) + timedelta(weeks=WEEKS_AHEAD):
        raise HTTPException(
            422,
            f"Choose a week no more than {WEEKS_AHEAD} weeks from now",
        )


def counts(entry: TimeEntry) -> bool:
    """Does the row count toward the day? Imported history never does, nor
    office time that was rejected. A returned portal row does: it is the
    employee's own week, waiting to be corrected."""
    return entry.source is None and (
        entry.portal_entered or entry.status != Status.REJECTED
    )


def customer_of(db, customer_id, job_id):
    """The customer named, else the one the job is for: time logged to a job
    needs no second pick."""
    if customer_id is None and job_id is not None:
        job = db.get(Job, job_id)
        return job.customer_id if job else None
    return customer_id


def total(entry: TimeEntry) -> Decimal:
    return sum(
        (
            Decimal(str(x or 0))
            for x in (entry.hours_regular, entry.hours_overtime, entry.hours_doubletime)
        ),
        ZERO,
    )


def validate_dimensions(db, customer_id, job_id, work_type_id, billable):
    customer = db.get(Customer, customer_id) if customer_id is not None else None
    if customer_id is not None and (customer is None or not customer.is_active):
        raise HTTPException(422, "Choose an active customer")
    if job_id is not None:
        job = db.get(Job, job_id)
        if (
            job is None
            or not job.is_active
            or customer_id is None
            or (customer_id is not None and job.customer_id != customer_id)
        ):
            raise HTTPException(422, "Choose an active job belonging to the customer")
    if work_type_id is not None:
        item = db.get(Item, work_type_id)
        if (
            item is None
            or not item.is_active
            or item.item_type not in (ItemType.SERVICE, ItemType.LABOR)
        ):
            raise HTTPException(422, "Choose an active service or labor item")
    if billable and customer_id is None:
        raise HTTPException(422, "Internal time cannot be marked billable")


def choices(db: Session) -> dict:
    # Only the identifiers and labels needed to enter time. Never serialize
    # customer/item/employee ORM objects (which hold balances and rates).
    customers = (
        db.query(Customer)
        .filter(Customer.is_active.is_(True))
        .order_by(Customer.name)
        .all()
    )
    ids = [c.id for c in customers]
    jobs = (
        db.query(Job)
        .filter(Job.is_active.is_(True), Job.customer_id.in_(ids))
        .order_by(Job.name)
        .all()
    )
    items = (
        db.query(Item)
        .filter(
            Item.is_active.is_(True),
            Item.item_type.in_((ItemType.SERVICE, ItemType.LABOR)),
        )
        .order_by(Item.name)
        .all()
    )
    return {
        "customers": [{"id": c.id, "name": c.full_name} for c in customers],
        "jobs": [
            {"id": j.id, "name": j.name, "customer_id": j.customer_id} for j in jobs
        ],
        "work_types": [{"id": i.id, "name": i.name} for i in items],
    }


def _entries(db, employee_id, week, *, lock=False):
    period = days(week)
    q = (
        db.query(TimeEntry)
        .filter(
            TimeEntry.employee_id == employee_id,
            TimeEntry.date.between(period[0], period[-1]),
        )
        .order_by(TimeEntry.date, TimeEntry.id)
    )
    if lock:
        q = q.with_for_update()
    return q.all()


def _lock(db, employee_id):
    # A no-op write serializes empty-week saves too, including on SQLite
    # (where SELECT FOR UPDATE is ignored). No employee attribute changes.
    db.execute(
        update(Employee)
        .where(Employee.id == employee_id)
        .values(id=Employee.id, updated_at=Employee.updated_at)
    )


def _key(entry):
    return (
        entry.customer_id,
        entry.job_id,
        entry.work_type_id,
        bool(entry.billable),
        entry.notes or "",
    )


def _customer(entry):
    # Older native job-only rows still have a customer through the job.
    return entry.customer or (entry.job.customer if entry.job else None)


def _public(entry):
    return {
        "id": entry.id,
        "date": entry.date.isoformat(),
        "customer_id": entry.customer_id,
        "customer_name": (
            _customer(entry).full_name if _customer(entry) else entry.customer_job
        ),
        "job_id": entry.job_id,
        "job_name": entry.job.name if entry.job else None,
        "work_type_id": entry.work_type_id,
        "work_type_name": entry.work_type.name if entry.work_type else entry.service,
        "billable": bool(entry.billable),
        "notes": entry.notes or "",
        "hours": str(total(entry)),
        "status": entry.status.value,
        "portal_entered": bool(entry.portal_entered),
        "locked": bool(entry.pay_run_id or entry.job_cost_id),
        "historical": entry.source is not None,
        "return_reason": entry.return_reason,
    }


def _snapshot(entries, week):
    public = [_public(e) for e in entries]
    # A split or the office's coding can change without changing total hours,
    # so include them in the review version without exposing any pay/rate data.
    splits = [
        [
            str(e.hours_regular),
            str(e.hours_overtime),
            str(e.hours_doubletime),
            e.pay_run_id,
            e.job_cost_id,
            e.union_classification_id,
            e.union_second_wage,
            e.union_no_contribution,
            e.union_extras_json,
            e.cost_code_id,
        ]
        for e in entries
    ]
    version = hashlib.sha256(
        json.dumps([public, splits], sort_keys=True).encode()
    ).hexdigest()
    portal = [e for e in entries if e.portal_entered]
    locked = any(e.pay_run_id is not None or e.job_cost_id is not None for e in entries)
    editable = not locked and all(e.status in EDITABLE for e in portal)
    totals = [
        sum((total(e) for e in entries if e.date == d and counts(e)), ZERO)
        for d in days(week)
    ]
    return {
        "week": week.isoformat(),
        "version": version,
        "entries": public,
        "editable": editable,
        "daily_totals": [str(t) for t in totals],
        "total": str(sum(totals, ZERO)),
    }


def snapshot(db, employee_id, week):
    return _snapshot(_entries(db, employee_id, week), week)


def for_employee(sheet: dict) -> dict:
    """The week as the portal shows it: the office's notes on time it entered
    are the office's, and an employee is not shown them."""
    return {
        **sheet,
        "entries": [
            e if e["portal_entered"] else {k: v for k, v in e.items() if k != "notes"}
            for e in sheet["entries"]
        ],
    }


def _plan(data):
    result = {}
    for row in data.rows:
        key = (
            row.customer_id,
            row.job_id,
            row.work_type_id,
            row.billable,
            row.notes.strip(),
        )
        for day, hours in zip(days(data.week), row.hours):
            if not hours:
                continue
            k = (day, key)
            if k in result:
                raise HTTPException(422, "Combine duplicate timesheet rows")
            result[k] = hours
    return result


def save_week(db, emp, data: WeeklySave):
    check_not_far_ahead(data.week)
    _lock(db, emp.id)
    entries = _entries(db, emp.id, data.week, lock=True)
    old = _snapshot(entries, data.week)
    plan = _plan(data)
    portal = [e for e in entries if e.portal_entered]
    current = {(e.date, _key(e)): total(e) for e in portal}
    # A lost response/repeated submit does not create rows or reopen a week.
    if (
        current == plan
        and data.submit
        and portal
        and all(e.status == Status.SUBMITTED for e in portal)
    ):
        return old
    if data.version != old["version"]:
        if (
            old["editable"]
            and current == plan
            and not data.submit
            and all(e.status == Status.DRAFT for e in portal)
        ):
            return old
        raise HTTPException(409, "The week changed. Reload it before saving.")
    if not old["editable"]:
        raise HTTPException(409, "This week is submitted, approved, paid or job-costed")
    if data.submit and not plan:
        raise HTTPException(422, "Enter hours before submitting")
    for key in {k for _, k in plan}:
        validate_dimensions(db, *key[:4])
    for day in days(data.week):
        existing = sum(
            (
                total(e)
                for e in entries
                if e.date == day and not e.portal_entered and counts(e)
            ),
            ZERO,
        )
        if existing + sum((h for (d, _), h in plan.items() if d == day), ZERO) > 24:
            raise HTTPException(
                422, f"Total hours on {day.isoformat()} cannot exceed 24"
            )
    existing = {(e.date, _key(e)): e for e in portal}
    for k, e in existing.items():
        if k not in plan:
            db.delete(e)
    from app.services.union_pay import union_on

    for (day, key), hours in plan.items():
        entry = existing.get((day, key))
        if entry is None:
            customer_id, job_id, work_type_id, billable, notes = key
            entry = TimeEntry(
                employee_id=emp.id,
                date=day,
                customer_id=customer_id,
                job_id=job_id,
                work_type_id=work_type_id,
                billable=billable,
                notes=notes or None,
                portal_entered=True,
            )
            if emp.union_local_id and union_on(db):
                entry.union_classification_id = emp.union_classification_id
            db.add(entry)
        if total(entry) != hours:
            entry.hours_regular, entry.hours_overtime, entry.hours_doubletime = (
                hours,
                ZERO,
                ZERO,
            )
        entry.status = Status.SUBMITTED if data.submit else Status.DRAFT
        entry.approved_by = entry.approved_at = None
        # Retain the previous return reason until the week is resubmitted.
        if data.submit:
            entry.return_reason = None
    db.flush()
    db.commit()
    return snapshot(db, emp.id, data.week)


def _refuse_locked(entries):
    """A week with paid or job-costed time stays as it is; say what frees it."""
    if any(e.pay_run_id is not None for e in entries):
        raise HTTPException(
            409,
            "Time in this week is on a pay run. Void the pay run first (or "
            "discard it, if it is still a draft), then open the week again.",
        )
    if any(e.job_cost_id is not None for e in entries):
        raise HTTPException(
            409,
            "Time in this week is posted to a job as labor cost. Void that job "
            "cost entry first, then open the week again.",
        )


def review_week(db, data: WeeklyReview):
    emp = db.get(Employee, data.employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    _lock(db, emp.id)
    entries = _entries(db, emp.id, data.week, lock=True)
    before = _snapshot(entries, data.week)
    if before["version"] != data.version:
        raise HTTPException(409, "The week changed. Reload it before reviewing.")
    portal = [e for e in entries if e.portal_entered]
    if not portal:
        raise HTTPException(409, "The employee entered no time in the portal this week")
    _refuse_locked(entries)
    # An approved week can still be returned (a wrong hour is often seen only
    # then); only a submitted one can be approved.
    decidable = (Status.SUBMITTED,) if data.approve else RETURNABLE
    if any(e.status not in decidable for e in portal):
        raise HTTPException(
            409,
            (
                "Only a submitted week can be approved"
                if data.approve
                else "Only a submitted or approved week can be returned"
            ),
        )
    if not data.approve and not data.reason.strip():
        raise HTTPException(422, "Give the employee a reason for returning the week")
    if data.approve:
        _split_for_review(db, emp, entries, portal, data.week)
    for e in portal:
        e.status = Status.APPROVED if data.approve else Status.REJECTED
        e.approved_by = (
            (db.info.get("acting_username") or "operator") if data.approve else None
        )
        e.approved_at = datetime.now(timezone.utc) if data.approve else None
        e.return_reason = None if data.approve else data.reason.strip()
        if not data.approve:
            # The overtime split belonged to the approval; the next one
            # splits the corrected week afresh.
            e.hours_regular, e.hours_overtime, e.hours_doubletime = (
                total(e),
                ZERO,
                ZERO,
            )
    db.commit()
    return snapshot(db, emp.id, data.week)


def delete_week(db, employee_id: int, week: date, version: str) -> int:
    """Clear away a portal week nobody will finish: the draft or returned
    rows of an employee who left can be neither submitted nor approved, and a
    draft would go on counting as time waiting for approval. Time the office
    entered that week stays. Returns how many rows went."""
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(404, "Employee not found")
    _lock(db, emp.id)
    entries = _entries(db, emp.id, week, lock=True)
    if _snapshot(entries, week)["version"] != version:
        raise HTTPException(409, "The week changed. Reload it before deleting.")
    portal = [e for e in entries if e.portal_entered]
    if not portal:
        raise HTTPException(409, "The employee entered no time in the portal this week")
    _refuse_locked(portal)
    if any(e.status not in EDITABLE for e in portal):
        raise HTTPException(
            409,
            "Only a draft or returned week can be deleted. Return this week "
            "first, then delete it.",
        )
    from app.services.union_options import resplit

    worked = {(e.date, e.union_classification_id) for e in portal}
    for e in portal:
        db.delete(e)
    db.flush()
    # Drafts counted toward the union week's overtime; what is left does not
    # share it with them any more.
    for day, classification_id in worked:
        resplit(db, emp, day, classification_id)
    db.commit()
    return len(portal)


def _split_for_review(db, emp, entries, portal, week):
    """Reuse existing overtime engine. Never reinterpret staff-entered time.

    Split chronological daily totals, including other native time; refuse
    mixed weeks if the existing manual categorization cannot be preserved.
    Union employees use existing sheet rules, not a second union engine.
    """
    from app.services.union_pay import union_on
    from app.services.union_options import resplit, _window, _week_entries
    from app.services.overtime import classify_week

    if emp.union_local_id and union_on(db):
        # Union rules may define a different workweek. Never let a portal
        # approval rewrite entries outside this submitted batch.
        portal_ids = {e.id for e in portal}
        for e in portal:
            start, end = _window(db, emp, e.date, e.union_classification_id)
            if any(
                other.id not in portal_ids
                for other in _week_entries(db, emp, start, end)
            ):
                raise HTTPException(
                    422,
                    "Union workweek includes other time. Review it with payroll before approving.",
                )
        for e in portal:
            resplit(db, emp, e.date, e.union_classification_id)
        return
    if any(
        not e.portal_entered
        and e.source is None
        and e.status not in (Status.APPROVED, Status.REJECTED)
        for e in entries
    ):
        raise HTTPException(
            422,
            "Resolve other staff-entered time in this week before approving portal time",
        )
    daily = []
    previous = {k: ZERO for k in ("regular", "overtime", "doubletime")}
    cols = ("hours_regular", "hours_overtime", "hours_doubletime")
    for day in days(week):
        day_entries = [
            e
            for e in entries
            if e.date == day and e.source is None and e.status != Status.REJECTED
        ]
        # classify_week takes one value per worked day. An empty Monday
        # must not turn a Sunday shift into a seventh consecutive shift.
        day_hours = sum((total(e) for e in day_entries), ZERO)
        if not day_hours:
            continue
        daily.append(day_hours)
        split = classify_week(daily, emp.work_state or "WA")
        available = [split[k] - previous[k] for k in previous]
        previous = split
        for e in day_entries:
            if not e.portal_entered:
                for i, col in enumerate(cols):
                    available[i] -= Decimal(str(getattr(e, col) or 0))
        if any(h < 0 for h in available):
            raise HTTPException(
                422,
                "Existing time has a different overtime split. Review the staff-entered time before approving this week.",
            )
        for e in [e for e in portal if e.date == day]:
            left = total(e)
            for i, col in enumerate(cols):
                h = min(left, available[i])
                setattr(e, col, h)
                left -= h
                available[i] -= h
            if left:
                raise HTTPException(
                    422, "The overtime split could not preserve all entered hours"
                )


def hours_report(db, start, end, status=None):
    if end < start:
        raise HTTPException(422, "End date must not precede start date")
    q = db.query(TimeEntry).filter(TimeEntry.date.between(start, end))
    if status is not None:
        q = q.filter(TimeEntry.status == status)
    groups = defaultdict(lambda: [ZERO, ZERO, ZERO])
    for e in q.all():
        key = (
            e.employee_id,
            e.employee.full_name,
            _customer(e).id if _customer(e) else e.customer_id,
            _customer(e).full_name if _customer(e) else e.customer_job,
            e.work_type_id,
            e.work_type.name if e.work_type else e.service,
            e.status.value,
            bool(e.source),
        )
        group = groups[key]
        group[0] += total(e)
        # Imported labels are preserved; historical billing is not native.
        group[1 if e.billable or e.billing in ("billed", "unbilled") else 2] += total(e)
    return [
        dict(
            zip(
                (
                    "employee_id",
                    "employee_name",
                    "customer_id",
                    "customer_name",
                    "work_type_id",
                    "work_type_name",
                    "status",
                    "historical",
                    "hours",
                    "billable_hours",
                    "nonbillable_hours",
                ),
                (*key, *(str(x) for x in sums)),
            )
        )
        for key, sums in groups.items()
    ]
