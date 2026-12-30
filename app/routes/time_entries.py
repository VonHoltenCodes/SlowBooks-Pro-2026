# ============================================================================
# Time entries — daily time tracking with a submit / approve workflow
# Tier 1.4: approved entries feed pay runs (see routes/payroll.py).
# ============================================================================

from datetime import datetime, timezone, date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from app.services.terminology import said, terms_from_db
from app.schemas.common import BIGINT_MAX, BIGINT_MIN, StrictModel
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.routes._helpers import reject_null_updates
from app.routes._roles import require_admin
from app.models.payroll import Employee
from app.models.time_entries import TimeEntry, TimeEntryStatus
from app.schemas.time_entries import (
    TimeEntryCreate,
    TimeEntryUpdate,
    TimeEntryResponse,
    TimeEntryApprove,
)
from app.services.overtime import classify_period
from app.services.safe_errors import safe_message
from app.services.csv_export import _csv_safe
from app.services.audit import _actor
from app.services import request_keys
from app.services import weekly_timesheets as weekly
from app.schemas.weekly_timesheets import WeeklyReview
from fastapi import Response
import csv
import io

router = APIRouter(prefix="/api/time-entries", tags=["time-entries"])


def _acting_user(db: Session) -> str:
    """Who is approving, as the audit log names them.

    get_db stamps the signed-in principal on the Session's info dict — the
    same name every audit row for this request carries. In desktop
    single-user mode a session may have no username, so get_db falls back
    to "operator"; we fall back the same way here so the approver on the
    entry and the audit trail never disagree."""
    return db.info.get("acting_username") or "operator"


def _resp(entry: TimeEntry) -> TimeEntryResponse:
    r = TimeEntryResponse.model_validate(entry)
    if entry.customer:
        r.customer_name = entry.customer.full_name
    if entry.work_type:
        r.work_type_name = entry.work_type.name
    if entry.employee:
        r.employee_name = entry.employee.full_name
    if entry.job_id and entry.job:
        r.job_name = entry.job.full_name
    if entry.cost_code_id and entry.cost_code:
        r.cost_code_label = entry.cost_code.label
    if entry.union_classification_id and entry.union_classification:
        c = entry.union_classification
        r.union_classification_name = (
            f"{c.name} ({c.local.name})" if c.local else c.name
        )
    if entry.union_extras_json:
        from app.services.union_options import entry_extra_ids

        r.union_extra_ids = entry_extra_ids(entry)
    return r


def _check_union_options(db: Session, emp: Employee, entry_like: dict) -> None:
    """The entry's sheet options (#1654): its premiums and allowances are
    the work sheet's that day, and "no employer contributions" needs the
    home sheet's option on."""
    from app.services.union_options import check_entry_options

    why = check_entry_options(
        db,
        emp,
        entry_like["date"],
        entry_like.get("union_classification_id"),
        entry_like.get("extra_ids") or [],
        bool(entry_like.get("union_no_contribution")),
    )
    if why:
        raise HTTPException(status_code=422, detail=why)


def _resplit(
    db: Session, emp, day, classification_id, approved_portal: bool = False
) -> None:
    """A sheet's overtime rule splits the pay week's entries again (#1654);
    nothing happens without one."""
    from app.services.union_options import resplit

    resplit(db, emp, day, classification_id, approved_portal)


def _check_union(db: Session, emp: Employee, classification_id, job_id=None) -> None:
    """A time entry's union classification (#1654): on file, and only for
    an employee with a home local; a wage determination's (piece 5) only
    for an employee with none, on a job that determination governs."""
    from app.services.prevailing import entry_classification
    from app.services.union_pay import check_entry_classification

    decided, why = entry_classification(db, emp, classification_id, job_id)
    if not decided:
        why = check_entry_classification(db, emp, classification_id)
    if why:
        raise HTTPException(status_code=422, detail=why)


class PostToJobRequest(StrictModel):
    ids: list[int]


@router.post("/post-to-job")
def post_entries_to_job(data: PostToJobRequest, db: Session = Depends(get_db)):
    """Post several approved time entries to their jobs as labor cost (one
    Job Cost Entry each). Returns per-entry results; nothing is rolled
    back for a single failure, so the caller sees exactly what posted."""
    from app.services.job_costing import post_time_entry_to_job

    results = []
    for entry_id in data.ids:
        entry = db.get(TimeEntry, entry_id)
        if not entry:
            results.append({"id": entry_id, "ok": False, "error": "not found"})
            continue
        try:
            jc = post_time_entry_to_job(db, entry)
            db.commit()
            results.append(
                {
                    "id": entry_id,
                    "ok": True,
                    "job_cost_id": jc.id,
                    "number": jc.number,
                    "total": float(jc.total),
                }
            )
        except ValueError as exc:
            db.rollback()
            # what the grant's Time tab toasts: in the company's words, as
            # the one-entry route's refusal reads (app/main.py's boundary)
            results.append(
                {
                    "id": entry_id,
                    "ok": False,
                    "error": terms_from_db(db).worded(
                        safe_message(exc, "post time entry to job")
                    ),
                }
            )
    return {"results": results, "posted": sum(1 for r in results if r["ok"])}


@router.get("", response_model=list[TimeEntryResponse])
def list_time_entries(
    employee_id: int = Query(default=None),
    start: date = Query(default=None),
    end: date = Query(default=None),
    status: str = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(TimeEntry).options(joinedload(TimeEntry.employee))
    if employee_id:
        q = q.filter(TimeEntry.employee_id == employee_id)
    if start:
        q = q.filter(TimeEntry.date >= start)
    if end:
        q = q.filter(TimeEntry.date <= end)
    if status:
        try:
            q = q.filter(TimeEntry.status == TimeEntryStatus(status))
        except ValueError:
            raise HTTPException(
                status_code=400, detail=said("Invalid status: {}", status)
            )
    return [_resp(e) for e in q.order_by(TimeEntry.date.desc()).all()]


def _keyed_body(data: TimeEntryCreate) -> dict:
    """The body an Idempotency-Key is compared by: its values, so 8 and 8.0
    hours are the same request (the hours are floats, whose default is
    written 0 and whose sent value 0.0; as Decimals they read alike)."""
    body = data.model_dump()
    for name in ("hours_regular", "hours_overtime", "hours_doubletime"):
        body[name] = Decimal(str(body[name]))
    return body


@router.post("", response_model=TimeEntryResponse, status_code=201)
def create_time_entry(
    data: TimeEntryCreate,
    db: Session = Depends(get_db),
    request: Request = None,
    response: Response = None,
):
    """Record hours for an employee on a day. An `Idempotency-Key` header
    makes the request safe to send again, as it does a payment: the same key
    with the same body answers with the first entry (`X-Replayed: true`) and
    records nothing more, and the same key with another body is refused."""
    # A program in the field that sends again after a dropped connection
    # must not record the same hours twice: the key names the intended
    # entry, reserved before anything is written and answered from then on.
    replay = request_keys.reserve(
        db,
        request,
        "POST /api/time-entries",
        _keyed_body(data),
        _actor(db),
        what="time entry",
    )
    if replay is not None and not isinstance(replay, request_keys.Reservation):
        return replay
    emp = db.query(Employee).filter(Employee.id == data.employee_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    fields = data.model_dump()
    if data.customer_id is not None or data.work_type_id is not None or data.billable:
        fields["customer_id"] = weekly.customer_of(db, data.customer_id, data.job_id)
        weekly.validate_dimensions(
            db, fields["customer_id"], data.job_id, data.work_type_id, data.billable
        )
    extra_ids = fields.pop("union_extra_ids", None) or []
    _check_union(db, emp, fields.get("union_classification_id"), fields.get("job_id"))
    if fields.get("union_classification_id") is None and emp.union_local_id:
        # with Union Payroll on, a new entry for a union employee is worked
        # in the employee's own classification unless it says another
        from app.services.union_pay import union_on

        if union_on(db):
            fields["union_classification_id"] = emp.union_classification_id
    if extra_ids or fields.get("union_no_contribution"):
        from app.services.union_options import extras_json

        _check_union_options(db, emp, {**fields, "extra_ids": extra_ids})
        fields["union_extras_json"] = extras_json(extra_ids)
    entry = TimeEntry(**fields)
    db.add(entry)
    db.flush()
    _resplit(db, emp, entry.date, entry.union_classification_id)
    db.flush()
    db.refresh(entry)
    resp = _resp(entry)
    request_keys.finish(db, replay, 201, resp.model_dump(mode="json"), response)
    db.commit()
    return resp


@router.get("/weekly")
def get_weekly_timesheet(
    week: date,
    employee_id: int = Query(ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
):
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(404, "Employee not found")
    return {
        **weekly.snapshot(db, employee_id, week),
        "employee_name": employee.full_name,
    }


@router.post("/weekly/review")
def review_weekly_timesheet(data: WeeklyReview, db: Session = Depends(get_db)):
    return weekly.review_week(db, data)


@router.delete("/weekly")
def delete_weekly_timesheet(
    week: date,
    version: str,
    employee_id: int = Query(ge=BIGINT_MIN, le=BIGINT_MAX),
    db: Session = Depends(get_db),
):
    """Delete the draft or returned time an employee entered for a week. The
    version is the one the week was read with."""
    count = weekly.delete_week(db, employee_id, week, version)
    return {"status": "deleted", "count": count}


@router.get("/hours-report")
def time_hours_report(
    start: date,
    end: date,
    status: TimeEntryStatus | None = None,
    csv_export: bool = False,
    db: Session = Depends(get_db),
):
    rows = weekly.hours_report(db, start, end, status)
    if not csv_export:
        return rows

    stream = io.StringIO()
    keys = (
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
    )
    writer = csv.writer(stream)
    writer.writerow(keys)
    for row in rows:
        writer.writerow(
            [_csv_safe(str(row[k])) if row[k] is not None else "" for k in keys]
        )
    return Response(
        stream.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="time-hours.csv"'},
    )


@router.put("/{entry_id}", response_model=TimeEntryResponse)
def update_time_entry(
    entry_id: int,
    data: TimeEntryUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    entry = db.query(TimeEntry).filter(TimeEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Time entry not found")
    if entry.pay_run_id is not None:
        raise HTTPException(
            status_code=400,
            detail="Time entry is locked to a pay run and cannot be edited",
        )
    # Already posted to its job as labor cost: editing the hours or
    # the job here would leave the job's posted cost out of step with the
    # entry behind it. Reject the edit, mirroring the pay-run lock above.
    if entry.job_cost_id is not None:
        raise HTTPException(
            status_code=400,
            detail="Time entry is costed to a job and cannot be edited",
        )
    fields = reject_null_updates(TimeEntry, data.model_dump(exclude_unset=True))
    if entry.portal_entered:
        # Portal time is an administrator's to review, and so is its coding.
        require_admin(request)
        weekly.check_office_change(entry, fields)
        fields = {k: v for k, v in fields.items() if k in weekly.OFFICE_FIELDS}
    elif entry.status == TimeEntryStatus.APPROVED:
        # An approval covers the entry as it stood: a change after it would
        # be paid under the approver's name without their having seen it.
        weekly.check_approved_change(entry, fields)
    if {"customer_id", "work_type_id", "job_id", "billable"} & fields.keys():
        if (
            entry.customer_id is not None
            or entry.work_type_id is not None
            or fields.get("customer_id") is not None
            or fields.get("work_type_id") is not None
            or fields.get("billable")
        ):
            job_id = fields.get("job_id", entry.job_id)
            fields["customer_id"] = weekly.customer_of(
                db, fields.get("customer_id", entry.customer_id), job_id
            )
            weekly.validate_dimensions(
                db,
                fields["customer_id"],
                job_id,
                fields.get("work_type_id", entry.work_type_id),
                fields.get("billable", entry.billable),
            )
    # Status is not a plain field to overwrite: a straight PUT to
    # "approved" sidestepped /submit and /approve (and the approver the
    # approve route records). The field is still accepted so a client can
    # round-trip the whole entry, but only to resend the current status —
    # any real change must go through /submit, /approve or /reject.
    if "status" in fields:
        requested = fields.pop("status")
        if requested != entry.status.value:
            raise HTTPException(
                status_code=400,
                detail=(
                    "Status cannot be changed here. Use submit, approve or "
                    "reject to move a time entry through its workflow."
                ),
            )
    if fields.get("union_classification_id") is not None:
        _check_union(
            db,
            entry.employee,
            fields["union_classification_id"],
            fields.get("job_id", entry.job_id),
        )
    extra_ids = fields.pop("union_extra_ids", None)
    if extra_ids is not None or fields.get("union_no_contribution"):
        from app.services.union_options import entry_extra_ids, extras_json

        ids = extra_ids if extra_ids is not None else entry_extra_ids(entry)
        _check_union_options(
            db,
            entry.employee,
            {
                "date": fields.get("date", entry.date),
                "union_classification_id": fields.get(
                    "union_classification_id", entry.union_classification_id
                ),
                "union_no_contribution": fields.get(
                    "union_no_contribution", entry.union_no_contribution
                ),
                "extra_ids": ids,
            },
        )
        if extra_ids is not None:
            fields["union_extras_json"] = extras_json(extra_ids)
    old_day, old_class = entry.date, entry.union_classification_id
    # A portal week's approved split stands until the classification behind
    # it changes: the new one's sheet may split overtime another way.
    recoded = (
        entry.portal_entered
        and fields.get("union_classification_id", old_class) != old_class
    )
    for key, val in fields.items():
        setattr(entry, key, val)
    db.flush()
    _resplit(db, entry.employee, entry.date, entry.union_classification_id, recoded)
    if old_day != entry.date:
        _resplit(db, entry.employee, old_day, old_class)
    db.commit()
    db.refresh(entry)
    return _resp(entry)


@router.delete("/{entry_id}")
def delete_time_entry(entry_id: int, db: Session = Depends(get_db)):
    entry = db.query(TimeEntry).filter(TimeEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Time entry not found")
    if entry.pay_run_id is not None:
        raise HTTPException(
            status_code=400,
            detail="Time entry is locked to a pay run and cannot be deleted",
        )
    # Posted to its job as labor cost: deleting it would orphan the
    # job's posted cost. Reject or reverse by rejecting the entry first
    # (which voids the job cost), the same as the pay-run lock above.
    if entry.job_cost_id is not None:
        raise HTTPException(
            status_code=400,
            detail="Time entry is costed to a job and cannot be deleted",
        )
    if entry.portal_entered:
        raise HTTPException(409, weekly.USE_REVIEW_DELETE)
    emp, day, cls_id = entry.employee, entry.date, entry.union_classification_id
    db.delete(entry)
    db.flush()
    _resplit(db, emp, day, cls_id)
    db.commit()
    return {"status": "deleted", "id": entry_id}


@router.post("/{entry_id}/submit", response_model=TimeEntryResponse)
def submit_time_entry(entry_id: int, db: Session = Depends(get_db)):
    entry = db.query(TimeEntry).filter(TimeEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Time entry not found")
    if entry.portal_entered:
        raise HTTPException(409, weekly.USE_REVIEW)
    # Paid or costed time stays as it is, and an approval is taken back by
    # a reject, never by a second submit (which would quietly take the
    # hours out of what a pay run pays).
    if entry.pay_run_id is not None:
        raise HTTPException(
            status_code=400,
            detail="Time entry is locked to a pay run and cannot be submitted again",
        )
    if entry.job_cost_id is not None:
        raise HTTPException(
            status_code=400,
            detail="Time entry is costed to a job and cannot be submitted again",
        )
    if entry.status == TimeEntryStatus.APPROVED:
        raise HTTPException(
            status_code=409,
            detail=("Time entry is already approved. Reject it first to send it back."),
        )
    entry.status = TimeEntryStatus.SUBMITTED
    entry.approved_by = entry.approved_at = None
    db.commit()
    db.refresh(entry)
    return _resp(entry)


@router.post("/{entry_id}/approve", response_model=TimeEntryResponse)
def approve_time_entry(
    entry_id: int, data: TimeEntryApprove, db: Session = Depends(get_db)
):
    entry = db.query(TimeEntry).filter(TimeEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Time entry not found")
    if entry.portal_entered:
        raise HTTPException(409, weekly.USE_REVIEW)
    entry.status = TimeEntryStatus.APPROVED
    # The approver is the signed-in principal, not whatever the body claimed
    # . data.approved_by is still accepted for backward compatibility
    # but ignored, so a caller cannot stamp an approval in someone else's name.
    entry.approved_by = _acting_user(db)
    entry.approved_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(entry)
    return _resp(entry)


@router.post("/{entry_id}/post-to-job")
def post_entry_to_job(entry_id: int, db: Session = Depends(get_db)):
    """Post one approved time entry to its job as labor cost at the
    employee's loaded rate, with burden as its own line."""
    from app.services.job_costing import post_time_entry_to_job

    entry = db.get(TimeEntry, entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Time entry not found")
    try:
        jc = post_time_entry_to_job(db, entry)
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail=safe_message(exc, "post time entry to job")
        )
    db.commit()
    return {
        "id": entry.id,
        "job_cost_id": jc.id,
        "number": jc.number,
        "total": float(jc.total),
    }


@router.post("/{entry_id}/reject", response_model=TimeEntryResponse)
def reject_time_entry(entry_id: int, db: Session = Depends(get_db)):
    entry = db.query(TimeEntry).filter(TimeEntry.id == entry_id).first()
    if not entry:
        raise HTTPException(status_code=404, detail="Time entry not found")
    if entry.portal_entered:
        raise HTTPException(409, weekly.USE_REVIEW)
    # Hours a pay run holds are paid (or about to be): rejecting them would
    # leave paid time marked rejected.
    if entry.pay_run_id is not None:
        raise HTTPException(
            status_code=400,
            detail=(
                "Time entry is locked to a pay run and cannot be rejected. "
                "Void the pay run first (or discard it, if it is still a draft)."
            ),
        )
    # A submitted entry may already be posted to its job; rejecting it has
    # to take that labor cost back off the job, not leave it behind.
    if entry.job_cost_id:
        from app.models.job_costing import JobCost
        from app.services.closing_date import check_closing_date
        from app.services.job_costing import void_job_cost

        jc = db.get(JobCost, entry.job_cost_id)
        if jc is not None and jc.status != "void":
            check_closing_date(db, jc.date)  # the reversal posts on that date
            try:
                void_job_cost(db, jc)
            except ValueError as exc:
                raise HTTPException(
                    status_code=400, detail=safe_message(exc, "void job cost")
                )
        entry.job_cost_id = None
    entry.status = TimeEntryStatus.REJECTED
    # a rejected entry carries no approver; the next approval names its own
    entry.approved_by = entry.approved_at = None
    db.commit()
    db.refresh(entry)
    return _resp(entry)


class ClassifyRequest(StrictModel):
    weeks: list[list[float]]  # each inner list = daily hours for one workweek
    state: str = "WA"


@router.post("/classify")
def classify_hours(data: ClassifyRequest):
    """Run the overtime engine over raw daily hours (FLSA + state overrides)."""
    weeks = [[Decimal(str(h)) for h in week] for week in data.weeks]
    result = classify_period(weeks, data.state)
    return {k: float(v) for k, v in result.items()}


@router.get("/summary")
def pay_period_summary(
    period_start: date = Query(...),
    period_end: date = Query(...),
    db: Session = Depends(get_db),
):
    """Hours-by-employee summary for an upcoming pay period.

    The hours are approved entries that haven't been swept into a pay run
    yet (pay_run_id IS NULL) and were entered here — same filter the
    pay-run create flow applies when `use_time_entries=true`; time imported
    from QuickBooks (source set) is history it never pays, so the form
    never shows it (2.23.4 gate, W-11 / NEW-131). `pending_count` / `pending_hours` are the
    entries in the period still waiting for approval (draft or submitted),
    which that flow will not pay. The SPA uses this to pre-fill / preview
    the "Calculate Payroll" form and to warn before a run leaves time unpaid.
    """
    if period_end < period_start:
        raise HTTPException(status_code=400, detail="period_end before period_start")

    rows = (
        db.query(TimeEntry)
        .options(joinedload(TimeEntry.employee))
        .filter(
            TimeEntry.status.in_(
                [
                    TimeEntryStatus.APPROVED,
                    TimeEntryStatus.DRAFT,
                    TimeEntryStatus.SUBMITTED,
                ]
            ),
            TimeEntry.pay_run_id.is_(None),
            TimeEntry.source.is_(None),
            TimeEntry.date >= period_start,
            TimeEntry.date <= period_end,
        )
        .all()
    )

    by_emp: dict[int, dict] = {}
    for te in rows:
        bucket = by_emp.setdefault(
            te.employee_id,
            {
                "employee_id": te.employee_id,
                "employee_name": te.employee.full_name if te.employee else None,
                "regular": Decimal("0"),
                "overtime": Decimal("0"),
                "doubletime": Decimal("0"),
                "entry_count": 0,
                "pending_count": 0,
                "pending_hours": Decimal("0"),
            },
        )
        reg = Decimal(str(te.hours_regular or 0))
        ot = Decimal(str(te.hours_overtime or 0))
        dt = Decimal(str(te.hours_doubletime or 0))
        if te.status != TimeEntryStatus.APPROVED:
            bucket["pending_count"] += 1
            bucket["pending_hours"] += reg + ot + dt
            continue
        bucket["regular"] += reg
        bucket["overtime"] += ot
        bucket["doubletime"] += dt
        bucket["entry_count"] += 1

    return [
        {
            **b,
            "regular": float(b["regular"]),
            "overtime": float(b["overtime"]),
            "doubletime": float(b["doubletime"]),
            "total": float(b["regular"] + b["overtime"] + b["doubletime"]),
            "pending_hours": float(b["pending_hours"]),
        }
        for b in by_emp.values()
    ]
