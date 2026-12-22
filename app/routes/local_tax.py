# ============================================================================
# Local payroll taxes (#1691): the jurisdictions a company withholds for,
# their dated rates, and the quarterly report with Make Bill.
# Payroll data: an administrator's, or a token granted payroll (app.main's
# role gate covers everything under /api/payroll).
# See app/services/local_tax.py for the rules and their sources.
# ============================================================================

from datetime import date as dt_date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy import func
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models.accounts import Account
from app.models.contacts import Vendor
from app.models.local_tax import LocalTaxJurisdiction, LocalTaxRate
from app.routes._helpers import reject_null_updates
from app.routes.union_payroll import _full_ssn_allowed, _ssn_reader
from app.schemas.local_tax import (
    LocalTaxBillIn,
    LocalTaxJurisdictionCreate,
    LocalTaxJurisdictionResponse,
    LocalTaxJurisdictionUpdate,
    LocalTaxRateIn,
    LocalTaxRateUpdate,
    psd_problem,
)
from app.services import local_tax, local_tax_register
from app.services import local_tax_report as ltr
from app.services.state_tax import is_supported as state_is_supported

router = APIRouter(prefix="/api/payroll/local-tax", tags=["local taxes"])


def _refuse(message: str, status: int = 422):
    raise HTTPException(status_code=status, detail=message)


def _get(db: Session, jurisdiction_id: int) -> LocalTaxJurisdiction:
    j = db.get(LocalTaxJurisdiction, jurisdiction_id)
    if j is None:
        _refuse("Local tax jurisdiction not found", 404)
    return j


def _why_not_delete(db: Session, j: LocalTaxJurisdiction) -> tuple[int, str]:
    used = local_tax.usage(db, j)
    count = len(used["employees"])
    if used["on_stub"]:
        return count, (
            f"{j.name} is on pay stubs, so it can't be deleted. Make it "
            "inactive instead."
        )
    if count:
        return count, (
            f"{j.name} is set on {count} employee{'' if count == 1 else 's'}, so "
            "it can't be deleted. Change them first."
        )
    return 0, ""


def _response(db: Session, j: LocalTaxJurisdiction) -> dict:
    count, why = _why_not_delete(db, j)
    return {
        **{c.name: getattr(j, c.name) for c in j.__table__.columns},
        "collector_name": j.collector.name if j.collector else None,
        "lst_collector_name": j.lst_collector.name if j.lst_collector else None,
        "current": local_tax.rate_in_force(j, dt_date.today()),
        "rates": j.rates,
        "employee_count": count,
        "can_delete": not why,
        "cannot_delete_reason": why,
    }


def _check(db: Session, fields: dict, j: Optional[LocalTaxJurisdiction] = None):
    """The jurisdiction as it will be after the save holds together."""

    def after(key):
        return fields.get(key, getattr(j, key) if j is not None else None)

    state, code = after("state"), after("code")
    if not state_is_supported(state):
        _refuse(
            f'The state must be a two-letter state code, like PA. "{state}" isn\'t.'
        )
    problem = psd_problem(state, code)
    if problem:
        _refuse(problem)
    if j is not None and state != j.state and local_tax.usage(db, j)["on_stub"]:
        _refuse(f"{j.name} is on pay stubs, so its state can't be changed.", 409)
    others = db.query(LocalTaxJurisdiction).filter(
        LocalTaxJurisdiction.id != (j.id if j is not None else 0)
    )
    name = after("name")
    if others.filter(func.lower(LocalTaxJurisdiction.name) == name.lower()).first():
        _refuse(f"There is already a jurisdiction named {name}.", 409)
    same = code and others.filter_by(state=state, code=code).first()
    if same:
        _refuse(f"{state} code {code} is already on {same.name}.", 409)
    for key, words in (
        ("collector_vendor_id", "tax collector"),
        ("lst_collector_vendor_id", "Local Services Tax collector"),
    ):
        if fields.get(key) is not None and db.get(Vendor, fields[key]) is None:
            _refuse(f"The {words} chosen is not on file.")
    if fields.get("liability_account_id") is not None:
        problem = local_tax.account_problem(
            db, db.get(Account, fields["liability_account_id"])
        )
        if problem:
            _refuse(problem)
    if fields.get("is_active") is False and j is not None and j.is_active:
        active = [e for e in local_tax.usage(db, j)["employees"] if e.is_active]
        if active:
            names = ", ".join(e.full_name for e in active[:5])
            more = f" and {len(active) - 5} more" if len(active) > 5 else ""
            _refuse(
                f"{j.name} is set on {names}{more}. Change their local tax "
                "jurisdictions before making it inactive.",
                409,
            )


# --- jurisdictions ---------------------------------------------------------
@router.get("/jurisdictions", response_model=list[LocalTaxJurisdictionResponse])
def list_jurisdictions(active_only: bool = False, db: Session = Depends(get_db)):
    q = db.query(LocalTaxJurisdiction).options(
        selectinload(LocalTaxJurisdiction.rates),
        selectinload(LocalTaxJurisdiction.collector),
        selectinload(LocalTaxJurisdiction.lst_collector),
    )
    if active_only:
        q = q.filter(LocalTaxJurisdiction.is_active.is_(True))
    rows = q.order_by(func.lower(LocalTaxJurisdiction.name)).all()
    return [_response(db, j) for j in rows]


@router.get("/accounts")
def list_accounts(db: Session = Depends(get_db)):
    """The liability accounts a jurisdiction can be owed from, and the name
    of the one used when none is chosen."""
    from app.services.payroll_accounts import eligible_accounts

    default = local_tax.default_account(db)
    return {
        "default_name": default.name if default else local_tax.DEFAULT_ACCOUNT_NAME,
        "accounts": [
            {"id": a.id, "account_number": a.account_number, "name": a.name}
            for a in eligible_accounts(db, "liability")
        ],
    }


@router.post(
    "/jurisdictions", response_model=LocalTaxJurisdictionResponse, status_code=201
)
def create_jurisdiction(
    data: LocalTaxJurisdictionCreate, db: Session = Depends(get_db)
):
    """A jurisdiction with its first rates: typed in, or filled from the
    state's register where SlowBooks Pro carries it (the register routes
    below) and changed as the company needs."""
    fields = data.model_dump(exclude={"rate"})
    _check(db, fields)
    j = LocalTaxJurisdiction(**fields)
    j.rates.append(LocalTaxRate(**data.rate.model_dump()))
    db.add(j)
    db.commit()
    db.refresh(j)
    return _response(db, j)


@router.get(
    "/jurisdictions/{jurisdiction_id}", response_model=LocalTaxJurisdictionResponse
)
def get_jurisdiction(jurisdiction_id: int, db: Session = Depends(get_db)):
    return _response(db, _get(db, jurisdiction_id))


@router.put(
    "/jurisdictions/{jurisdiction_id}", response_model=LocalTaxJurisdictionResponse
)
def update_jurisdiction(
    jurisdiction_id: int,
    data: LocalTaxJurisdictionUpdate,
    db: Session = Depends(get_db),
):
    """Change it. Pay stubs already made keep the name and codes they had;
    a new collector applies to everything not billed yet."""
    j = _get(db, jurisdiction_id)
    fields = reject_null_updates(
        LocalTaxJurisdiction, data.model_dump(exclude_unset=True)
    )
    _check(db, fields, j)
    for key, value in fields.items():
        setattr(j, key, value)
    db.commit()
    db.refresh(j)
    return _response(db, j)


@router.delete("/jurisdictions/{jurisdiction_id}")
def delete_jurisdiction(jurisdiction_id: int, db: Session = Depends(get_db)):
    """Only one no employee and no pay stub has used; make any other
    inactive."""
    j = _get(db, jurisdiction_id)
    _count, why = _why_not_delete(db, j)
    if why:
        _refuse(why, 409)
    db.delete(j)
    db.commit()
    return {"status": "deleted"}


# --- dated rates -----------------------------------------------------------
def _date_free(j: LocalTaxJurisdiction, on: dt_date, rate_id: int = 0) -> None:
    if any(r.effective_date == on and r.id != rate_id for r in j.rates):
        _refuse(f"{j.name} already has rates from {on:%Y-%m-%d}. Change those.", 409)


@router.post(
    "/jurisdictions/{jurisdiction_id}/rates",
    response_model=LocalTaxJurisdictionResponse,
    status_code=201,
)
def add_rate(jurisdiction_id: int, data: LocalTaxRateIn, db: Session = Depends(get_db)):
    """New rates from a date. A pay run uses the latest dated on or before
    its pay date; stubs already made keep what they were figured with."""
    j = _get(db, jurisdiction_id)
    _date_free(j, data.effective_date)
    j.rates.append(LocalTaxRate(**data.model_dump()))
    db.commit()
    db.refresh(j)
    return _response(db, j)


def _get_rate(db: Session, rate_id: int) -> LocalTaxRate:
    rate = db.get(LocalTaxRate, rate_id)
    if rate is None:
        _refuse("Local tax rates not found", 404)
    return rate


@router.put("/rates/{rate_id}", response_model=LocalTaxJurisdictionResponse)
def update_rate(rate_id: int, data: LocalTaxRateUpdate, db: Session = Depends(get_db)):
    rate = _get_rate(db, rate_id)
    j = rate.jurisdiction
    fields = reject_null_updates(LocalTaxRate, data.model_dump(exclude_unset=True))
    if "effective_date" in fields:
        _date_free(j, fields["effective_date"], rate.id)
    for key, value in fields.items():
        setattr(rate, key, value)
    db.commit()
    db.refresh(j)
    return _response(db, j)


@router.delete("/rates/{rate_id}", response_model=LocalTaxJurisdictionResponse)
def delete_rate(rate_id: int, db: Session = Depends(get_db)):
    rate = _get_rate(db, rate_id)
    j = rate.jurisdiction
    if len(j.rates) == 1:
        _refuse(f"These are {j.name}'s only rates. Change them instead.", 409)
    db.delete(rate)
    db.commit()
    db.refresh(j)
    return _response(db, j)


# --- the state's register ---------------------------------------------------
@router.get("/registers")
def list_registers():
    """The state registers SlowBooks Pro carries, each with its title, who
    publishes it, the year, the date its rates take effect and the date it
    was read."""
    return local_tax_register.registers()


@router.get("/register/search")
def search_register(
    state: str = Query(min_length=2, max_length=2),
    q: str = Query(default="", max_length=80),
    limit: int = Query(default=25, ge=1, le=50),
):
    """Municipalities in a state's register by name, county, school district
    or code. Nothing for a state with no register here: its jurisdictions are
    typed in."""
    return local_tax_register.search(state, q, limit=limit)


@router.get("/register/{state}/{code}")
def lookup_register(state: str, code: str):
    """One municipality's line in the state's register, by its code."""
    found = local_tax_register.lookup(state, code)
    if found is None:
        _refuse(f"{code} is not in the register SlowBooks Pro has for {state}.", 404)
    return found


# --- the quarterly report --------------------------------------------------
def _report(db: Session, year, quarter, start, end, collector_id) -> dict:
    try:
        return ltr.build(db, ltr.Period(year, quarter, start, end), collector_id)
    except local_tax.LocalTaxProblem as exc:
        _refuse(str(exc))


@router.get("/report")
def local_tax_report(
    year: Optional[int] = Query(default=None, ge=1900, le=9999),
    quarter: Optional[int] = Query(default=None, ge=1, le=4),
    start: Optional[dt_date] = None,
    end: Optional[dt_date] = None,
    collector_id: Optional[int] = Query(
        default=None, description="One collector (a vendor's id); 0: none set"
    ),
    db: Session = Depends(get_db),
):
    """What was withheld for each collector, by pay date in the quarter (or
    from `start` to `end`): the earned income tax by employee and by
    resident code, the Local Services Tax by jurisdiction, and what is
    billed. Social Security numbers are the last four."""
    return ltr.as_json(_report(db, year, quarter, start, end, collector_id))


@router.get("/report/pdf")
def local_tax_report_pdf(
    request: Request,
    year: Optional[int] = Query(default=None, ge=1900, le=9999),
    quarter: Optional[int] = Query(default=None, ge=1, le=4),
    start: Optional[dt_date] = None,
    end: Optional[dt_date] = None,
    collector_id: Optional[int] = None,
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """The printed report. full_ssn=true prints full Social Security numbers
    (an administrator signed in; each read is audited)."""
    from app.services.pdf_service import render_pdf
    from app.services.request_utils import content_disposition, file_name

    full = _full_ssn_allowed(request, full_ssn)
    report = _report(db, year, quarter, start, end, collector_id)
    html = ltr.render_html(
        db, report, _ssn_reader(db, "print") if full else None, full_asked=full
    )
    pdf = render_pdf(html)
    db.commit()  # the audit rows of the numbers read
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition(
                file_name(*ltr.file_stem(report)) + ".pdf"
            )
        },
    )


@router.get("/report/print", response_class=HTMLResponse)
def local_tax_report_print(
    request: Request,
    year: Optional[int] = Query(default=None, ge=1900, le=9999),
    quarter: Optional[int] = Query(default=None, ge=1, le=4),
    start: Optional[dt_date] = None,
    end: Optional[dt_date] = None,
    collector_id: Optional[int] = None,
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """The printed report as a page that opens the print dialog."""
    from app.routes._print import print_page

    return print_page(local_tax_report_pdf)(
        request=request,
        year=year,
        quarter=quarter,
        start=start,
        end=end,
        collector_id=collector_id,
        full_ssn=full_ssn,
        db=db,
    )


@router.get("/report/csv")
def local_tax_report_csv(
    request: Request,
    year: Optional[int] = Query(default=None, ge=1900, le=9999),
    quarter: Optional[int] = Query(default=None, ge=1, le=4),
    start: Optional[dt_date] = None,
    end: Optional[dt_date] = None,
    collector_id: Optional[int] = None,
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """A row per employee line, plain numbers. full_ssn=true as for the PDF,
    audited with purpose export."""
    from app.routes.csv import _csv_response
    from app.services.request_utils import file_name

    full = _full_ssn_allowed(request, full_ssn)
    report = _report(db, year, quarter, start, end, collector_id)
    text = ltr.csv_text(report, _ssn_reader(db, "export") if full else None)
    db.commit()  # the audit rows of the numbers read
    return _csv_response(text, file_name(*ltr.file_stem(report)) + ".csv", request)


@router.post("/report/bill", status_code=201)
def local_tax_report_bill(data: LocalTaxBillIn, db: Session = Depends(get_db)):
    """A vendor bill to the collector for what of the period no bill holds
    yet, clearing the liability accounts the pay runs credited. 409 with the
    bill's number when it is all billed already."""
    from app.services.benefits_engine import AlreadyBilled

    try:
        period = ltr.Period(data.year, data.quarter, data.start, data.end)
        bill = ltr.make_bill(db, period, data.vendor_id, data.bill_date)
    except AlreadyBilled as exc:
        _refuse(str(exc), 409)
    except local_tax.LocalTaxProblem as exc:
        _refuse(str(exc))
    return {
        "bill_id": bill.id,
        "bill_number": bill.bill_number,
        "total": float(bill.total),
    }
