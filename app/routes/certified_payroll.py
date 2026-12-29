# ============================================================================
# Union payroll, piece 5 (#1654): certified payroll for covered jobs, and
# prevailing-wage plan credits. Under /api/union, so payroll's: an
# administrator, or a token granted payroll (app.main's role gate lists
# /api/union with /api/payroll and /api/benefits). Full Social Security
# numbers only for an administrator signed in, audited, never a token
# (the fund reports' rules, app/routes/union_payroll.py).
# See app/services/certified_payroll.py and app/services/prevailing.py.
# ============================================================================

from datetime import date as dt_date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import Field, field_validator

from sqlalchemy.orm import Session

from app.database import get_db
from app.models.certified_payroll import (
    CERTIFIED_ROLES,
    CertifiedPayrollJob,
    PrevailingPlanCredit,
)
from app.models.jobs import Job
from app.models.payroll import Employee
from app.models.union_payroll import UnionClassification, UnionLocal
from app.routes.union_payroll import _full_ssn_allowed, _ssn_reader
from app.schemas.common import StrictModel
from app.services import certified_payroll as cp

router = APIRouter(prefix="/api/union/certified", tags=["union payroll"])


def _problem(exc: Exception, status: int = 422):
    raise HTTPException(status_code=status, detail=str(exc)) from None


def _job(db: Session, job_id: int) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


class CertifiedJobIn(StrictModel):
    required: bool = True
    project_name: Optional[str] = Field(default=None, max_length=200)
    project_location: Optional[str] = Field(default=None, max_length=2000)
    project_number: Optional[str] = Field(default=None, max_length=100)
    awarding_party: Optional[str] = Field(default=None, max_length=200)
    role: str = "prime"
    first_week_ending: dt_date
    determination_local_id: Optional[int] = None
    signer_name: Optional[str] = Field(default=None, max_length=120)
    signer_title: Optional[str] = Field(default=None, max_length=120)

    @field_validator("role")
    @classmethod
    def _role(cls, v):
        if v not in CERTIFIED_ROLES:
            raise ValueError(
                "Say whether the company is the prime contractor (prime) or a "
                "subcontractor (sub)."
            )
        return v


class ExceptionIn(StrictModel):
    classification: Optional[str] = Field(default=None, max_length=120)
    explanation: Optional[str] = Field(default=None, max_length=1000)


class WeekIn(StrictModel):
    job_id: int
    week_ending: dt_date
    payroll_number: Optional[int] = Field(default=None, ge=1, le=100000)
    signer_name: Optional[str] = Field(default=None, max_length=120)
    signer_title: Optional[str] = Field(default=None, max_length=120)
    fringe_choice: Optional[str] = Field(default=None, max_length=12)
    exceptions: Optional[list[ExceptionIn]] = None
    remarks: Optional[str] = Field(default=None, max_length=2000)


class ClassIn(StrictModel):
    employee_id: int
    job_id: int
    classification: Optional[str] = Field(default=None, max_length=120)
    determination_classification_id: Optional[int] = None


class PlanCreditIn(StrictModel):
    hourly_credit: Decimal = Field(ge=0, le=1000, decimal_places=4)
    note: Optional[str] = Field(default=None, max_length=1000)


# --- jobs ------------------------------------------------------------------
@router.get("/jobs")
def list_jobs(db: Session = Depends(get_db)):
    """The jobs marked for certified payroll, with their settings."""
    out = []
    rows = db.query(CertifiedPayrollJob).all()
    for cj in rows:
        job = db.get(Job, cj.job_id)
        if job is not None:
            out.append(cp.settings_json(db, job))
    out.sort(key=lambda x: (not x["required"], x["job_full_name"].lower()))
    return {"jobs": out}


@router.get("/determinations")
def list_determinations(db: Session = Depends(get_db)):
    """The wage determinations on file (locals of the kind prevailing_wage),
    each with its classifications, for the job's and the time entry's
    choices."""
    out = []
    for loc in (
        db.query(UnionLocal)
        .filter(UnionLocal.kind == "prevailing_wage")
        .order_by(UnionLocal.name)
    ):
        out.append(
            {
                "id": loc.id,
                "name": loc.name,
                "is_active": bool(loc.is_active),
                "classifications": [
                    {"id": c.id, "name": c.name, "is_active": bool(c.is_active)}
                    for c in loc.classifications
                ],
            }
        )
    return {"determinations": out}


@router.get("/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db)):
    """A job's certified payroll settings (defaults from the job when it is
    not marked yet) and the weeks to choose from."""
    job = _job(db, job_id)
    return {**cp.settings_json(db, job), "weeks": cp.weeks(db, job)}


@router.put("/jobs/{job_id}")
def save_job(job_id: int, data: CertifiedJobIn, db: Session = Depends(get_db)):
    """Mark a job "certified payroll required" (or not, required=false) with
    what the report carries and the determination that governs it."""
    job = _job(db, job_id)
    try:
        cp.save_settings(db, job, data.model_dump())
    except cp.ReportProblem as exc:
        db.rollback()
        _problem(exc)
    db.commit()
    return get_job(job_id, db)


# --- the weekly report -------------------------------------------------------
def _build(db: Session, job_id: int, week_ending):
    _job(db, job_id)
    try:
        return cp.build(db, job_id, week_ending)
    except cp.ReportProblem as exc:
        _problem(exc)


@router.get("/report")
def get_report(
    job_id: int,
    week_ending: str = Query(..., max_length=10),
    db: Session = Depends(get_db),
):
    """One job's report for one week (the week-ending date). Social Security
    numbers are the last four; the figures are read from the processed pay
    runs every time."""
    return cp.as_json(_build(db, job_id, week_ending))


@router.put("/report")
def save_report(data: WeekIn, db: Session = Depends(get_db)):
    """Save the week's payroll number and Statement of Compliance (signer,
    fringe choice, exceptions, remarks). The signer is remembered on the
    job."""
    _job(db, data.job_id)
    body = data.model_dump(exclude_unset=True)
    if "exceptions" in body and body["exceptions"] is not None:
        body["exceptions"] = [dict(x) for x in body["exceptions"]]
    try:
        report = cp.save_week(db, data.job_id, data.week_ending, body)
    except cp.ReportProblem as exc:
        db.rollback()
        _problem(exc)
    db.commit()
    return cp.as_json(report)


@router.put("/classifications")
def remember_classification(data: ClassIn, db: Session = Depends(get_db)):
    """For one employee on one job: the classification the report prints
    when no time entry names one, and the determination classification a
    union employee's pay is compared with (and an employee with no home
    local is paid at when the entry names none)."""
    _job(db, data.job_id)
    if db.get(Employee, data.employee_id) is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    body = data.model_dump(exclude_unset=True)
    cid = body.get("determination_classification_id")
    if cid is not None:
        c = db.get(UnionClassification, cid)
        local = db.get(UnionLocal, c.local_id) if c else None
        if local is None or local.kind != "prevailing_wage":
            raise HTTPException(
                status_code=422,
                detail="Choose a classification of a wage determination.",
            )
    row = cp.remember_class(db, data.employee_id, data.job_id, body)
    db.commit()
    return {
        "employee_id": row.employee_id,
        "job_id": row.job_id,
        "classification": row.classification,
        "determination_classification_id": row.determination_classification_id,
    }


def _by_token(request: Request) -> bool:
    """The download is a program's, with an API token. A GET by a program
    changes nothing in the books: it is given the same document a person
    is, and the week is not saved, its statement is not frozen and it is
    not marked printed. (A token is never given the full numbers, so its
    download has no audit row to keep either.)"""
    return bool(getattr(getattr(request, "state", None), "token_principal", None))


@router.get("/report/pdf")
def report_pdf(
    request: Request,
    job_id: int,
    week_ending: str = Query(..., max_length=10),
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """The printed report. full_ssn=true prints each employee's full Social
    Security number (an administrator signed in; each read audited with
    purpose print); otherwise the last four. Printing keeps what was
    printed, so a later change to the week is said; a download with an
    API token keeps nothing."""
    from app.services.pdf_service import render_pdf
    from app.services.request_utils import content_disposition, file_name

    full = _full_ssn_allowed(request, full_ssn)
    report = _build(db, job_id, week_ending)
    html = cp.render_html(db, report, _ssn_reader(db, "print") if full else None)
    pdf = render_pdf(html)
    if not _by_token(request):
        cp.mark_printed(db, report)
        db.commit()  # the audit rows of the numbers read, and what was printed
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition(
                file_name(*cp.file_stem(report)) + ".pdf"
            )
        },
    )


@router.get("/report/print", response_class=HTMLResponse)
def report_print(
    request: Request,
    job_id: int,
    week_ending: str = Query(..., max_length=10),
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """The printed report as a page that opens the print dialog."""
    from app.routes._print import print_page

    return print_page(report_pdf)(
        request=request,
        job_id=job_id,
        week_ending=week_ending,
        full_ssn=full_ssn,
        db=db,
    )


@router.get("/report/csv")
def report_csv(
    request: Request,
    job_id: int,
    week_ending: str = Query(..., max_length=10),
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """The report as CSV, one row per employee line; full_ssn=true as for
    the PDF, audited with purpose export. Kept as printed like the PDF,
    and like it not for an API token."""
    from app.routes.csv import _csv_response
    from app.services.request_utils import file_name

    full = _full_ssn_allowed(request, full_ssn)
    report = _build(db, job_id, week_ending)
    text = cp.csv_text(report, _ssn_reader(db, "export") if full else None)
    if not _by_token(request):
        cp.mark_printed(db, report)
        db.commit()
    return _csv_response(text, file_name(*cp.file_stem(report)) + ".csv", request)


# --- prevailing wage: plan credits ------------------------------------------
@router.get("/plan-credits")
def list_plan_credits(db: Session = Depends(get_db)):
    """Each employee's plan credit: what the company already pays per hour
    toward bona fide plans, which reduces the cash in lieu of a
    determination's fringes."""
    out = []
    for row in db.query(PrevailingPlanCredit).all():
        emp = db.get(Employee, row.employee_id)
        out.append(
            {
                "employee_id": row.employee_id,
                "employee_name": emp.full_name if emp else "",
                "hourly_credit": float(row.hourly_credit or 0),
                "note": row.note or "",
            }
        )
    out.sort(key=lambda x: x["employee_name"].lower())
    return {"credits": out}


@router.put("/plan-credits/{employee_id}")
def set_plan_credit(
    employee_id: int, data: PlanCreditIn, db: Session = Depends(get_db)
):
    """Set an employee's plan credit per hour (0 removes it)."""
    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    row = db.query(PrevailingPlanCredit).filter_by(employee_id=employee_id).first()
    if not data.hourly_credit:
        if row is not None:
            db.delete(row)
        db.commit()
        return {"employee_id": employee_id, "hourly_credit": 0.0, "note": ""}
    if row is None:
        row = PrevailingPlanCredit(employee_id=employee_id)
        db.add(row)
    row.hourly_credit = data.hourly_credit
    row.note = (data.note or "").strip() or None
    db.commit()
    return {
        "employee_id": employee_id,
        "hourly_credit": float(row.hourly_credit),
        "note": row.note or "",
    }
