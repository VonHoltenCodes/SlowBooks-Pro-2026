# ============================================================================
# Union payroll, piece 1 (#1654): locals, classifications, funds, and the
# dated rate sheets with their wages, fund rates, extras and options; piece
# 3: the monthly fund reports to each fund office, printed, exported and
# billed.
# Payroll data: an administrator's, or a token granted payroll (app.main's
# role gate lists /api/union with /api/payroll and /api/benefits).
# See app/services/union_sheets.py for the rules.
# ============================================================================

from datetime import date as dt_date
from datetime import time as dt_time
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from pydantic import Field
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models.accounts import Account
from app.models.contacts import Vendor
from app.models.payroll import Employee
from app.models.union_payroll import (
    UnionClassification,
    UnionFund,
    UnionLocal,
    UnionRateSheet,
)
from app.routes._helpers import reject_null_updates
from app.routes._roles import require_admin
from app.schemas.common import StrictModel
from app.schemas.union_payroll import (
    CopyForwardIn,
    FundCellResponse,
    ResolvedWage,
    SheetExtraIn,
    SheetExtraResponse,
    SheetGridIn,
    UnionClassificationCreate,
    UnionClassificationResponse,
    UnionClassificationUpdate,
    UnionFundCreate,
    UnionFundResponse,
    UnionFundUpdate,
    UnionLocalCreate,
    UnionLocalDetail,
    UnionLocalResponse,
    UnionLocalUpdate,
    UnionSheetCreate,
    UnionSheetResponse,
    UnionSheetSummary,
    UnionSheetUpdate,
    WageRowResponse,
)
from app.services import union_sheets as sheets
from app.services.union_pay import sync_fund_code
from app.services.terminology import said

router = APIRouter(prefix="/api/union", tags=["union payroll"])


def _problem(exc: Exception, status: int = 422):
    raise HTTPException(status_code=status, detail=str(exc)) from None


# --- lookups ---------------------------------------------------------------
def _get_local(db: Session, local_id: int) -> UnionLocal:
    local = db.get(UnionLocal, local_id)
    if not local:
        raise HTTPException(status_code=404, detail="Local not found")
    return local


def _get_class(db: Session, class_id: int) -> UnionClassification:
    c = db.get(UnionClassification, class_id)
    if not c:
        raise HTTPException(status_code=404, detail="Classification not found")
    return c


def _get_fund(db: Session, fund_id: int) -> UnionFund:
    f = db.get(UnionFund, fund_id)
    if not f:
        raise HTTPException(status_code=404, detail="Fund not found")
    return f


def _get_sheet(db: Session, sheet_id: int) -> UnionRateSheet:
    s = (
        db.query(UnionRateSheet)
        .options(
            selectinload(UnionRateSheet.wages),
            selectinload(UnionRateSheet.fund_rates),
            selectinload(UnionRateSheet.extras),
        )
        .filter(UnionRateSheet.id == sheet_id)
        .first()
    )
    if not s:
        raise HTTPException(status_code=404, detail="Rate sheet not found")
    return s


def _local_response(db: Session, local: UnionLocal, model=UnionLocalResponse):
    resp = model.model_validate(local)
    resp.member_count = (
        db.query(Employee).filter(Employee.union_local_id == local.id).count()
    )
    resp.sheet_count = len(local.sheets)
    return resp


def _fund_response(f: UnionFund) -> UnionFundResponse:
    resp = UnionFundResponse.model_validate(f)
    resp.vendor_name = f.vendor.name if f.vendor else None
    return resp


def _check_name_free(db, model, local_id, name, ignore_id=None, what="name"):
    q = db.query(model).filter(model.local_id == local_id, model.name == name)
    if ignore_id is not None:
        q = q.filter(model.id != ignore_id)
    if q.first():
        raise HTTPException(
            status_code=409,
            detail=said("This local already has a " + what + " named {}.", name),
        )


def _check_fund_links(db: Session, data: dict) -> None:
    if data.get("vendor_id") is not None and not db.get(Vendor, data["vendor_id"]):
        raise HTTPException(
            status_code=422, detail="The fund office chosen is not a vendor on file."
        )
    for key, label in (
        ("expense_account_id", "expense account"),
        ("liability_account_id", "liability account"),
    ):
        if data.get(key) is not None and not db.get(Account, data[key]):
            raise HTTPException(
                status_code=422,
                detail=f"The {label} chosen is not an account on file.",
            )


# --- the options registry --------------------------------------------------
@router.get("/options")
def list_options():
    """The per-union options a sheet can turn on, each off by default."""
    return {"options": sheets.options_registry()}


# --- locals ----------------------------------------------------------------
@router.get("/locals", response_model=list[UnionLocalResponse])
def list_locals(
    include_inactive: bool = Query(default=True), db: Session = Depends(get_db)
):
    q = db.query(UnionLocal).options(selectinload(UnionLocal.sheets))
    if not include_inactive:
        q = q.filter(UnionLocal.is_active)
    return [_local_response(db, loc) for loc in q.order_by(UnionLocal.name)]


@router.post("/locals", response_model=UnionLocalDetail, status_code=201)
def create_local(data: UnionLocalCreate, db: Session = Depends(get_db)):
    if db.query(UnionLocal).filter(UnionLocal.name == data.name).first():
        raise HTTPException(
            status_code=409,
            detail=said("A local named {} is already on file.", data.name),
        )
    local = UnionLocal(**data.model_dump())
    db.add(local)
    db.commit()
    return get_local(local.id, db)


@router.get("/locals/{local_id}", response_model=UnionLocalDetail)
def get_local(local_id: int, db: Session = Depends(get_db)):
    local = _get_local(db, local_id)
    resp = _local_response(db, local, UnionLocalDetail)
    resp.classifications = [
        UnionClassificationResponse.model_validate(c) for c in local.classifications
    ]
    resp.funds = [_fund_response(f) for f in local.funds]
    resp.sheets = [UnionSheetSummary.model_validate(s) for s in local.sheets]
    return resp


@router.put("/locals/{local_id}", response_model=UnionLocalDetail)
def update_local(local_id: int, data: UnionLocalUpdate, db: Session = Depends(get_db)):
    local = _get_local(db, local_id)
    changes = reject_null_updates(UnionLocal, data.model_dump(exclude_unset=True))
    if "name" in changes:
        dup = (
            db.query(UnionLocal)
            .filter(UnionLocal.name == changes["name"], UnionLocal.id != local.id)
            .first()
        )
        if dup:
            raise HTTPException(
                status_code=409,
                detail=said("A local named {} is already on file.", changes["name"]),
            )
    if changes.get("kind") == "prevailing_wage" and local.kind != "prevailing_wage":
        # piece 5: a determination is no one's home local
        if db.query(Employee.id).filter(Employee.union_local_id == local.id).first():
            raise HTTPException(
                status_code=409,
                detail=said(
                    "{} is an employee's home local, so it can't be a wage "
                    "determination. Add the determination as its own local.",
                    local.name,
                ),
            )
    for k, v in changes.items():
        setattr(local, k, v)
    db.commit()
    return get_local(local.id, db)


@router.delete("/locals/{local_id}")
def delete_local(local_id: int, db: Session = Depends(get_db)):
    local = _get_local(db, local_id)
    why = sheets.local_in_use(db, local)
    if why:
        raise HTTPException(status_code=409, detail=why)
    db.delete(local)
    db.commit()
    return {"status": "deleted", "id": local_id}


@router.get("/locals/{local_id}/in-force", response_model=Optional[UnionSheetSummary])
def in_force(
    local_id: int,
    on: dt_date = Query(default=None),
    at: dt_time = Query(default=None),
    db: Session = Depends(get_db),
):
    """The local's sheet in force on a day (today when none is given), or
    null when no sheet covers it."""
    _get_local(db, local_id)
    s = sheets.sheet_in_force(db, local_id, on or dt_date.today(), at)
    return UnionSheetSummary.model_validate(s) if s else None


# --- classifications -------------------------------------------------------
@router.post(
    "/locals/{local_id}/classifications",
    response_model=UnionClassificationResponse,
    status_code=201,
)
def create_classification(
    local_id: int, data: UnionClassificationCreate, db: Session = Depends(get_db)
):
    _get_local(db, local_id)
    _check_name_free(
        db, UnionClassification, local_id, data.name, what="classification"
    )
    c = UnionClassification(local_id=local_id, **data.model_dump())
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


@router.put("/classifications/{class_id}", response_model=UnionClassificationResponse)
def update_classification(
    class_id: int, data: UnionClassificationUpdate, db: Session = Depends(get_db)
):
    c = _get_class(db, class_id)
    changes = reject_null_updates(
        UnionClassification, data.model_dump(exclude_unset=True)
    )
    if "name" in changes:
        _check_name_free(
            db, UnionClassification, c.local_id, changes["name"], c.id, "classification"
        )
    for k, v in changes.items():
        setattr(c, k, v)
    db.commit()
    db.refresh(c)
    return c


@router.delete("/classifications/{class_id}")
def delete_classification(class_id: int, db: Session = Depends(get_db)):
    c = _get_class(db, class_id)
    why = sheets.classification_in_use(db, c)
    if why:
        raise HTTPException(status_code=409, detail=why)
    db.delete(c)
    db.commit()
    return {"status": "deleted", "id": class_id}


# --- funds -----------------------------------------------------------------
def _check_member_chooses(paid_by, chooses) -> None:
    """Only a fund the member pays by deduction can be the member's choice:
    an employer's contribution or a taxed-then-deducted fund is owed under
    the agreement."""
    if chooses and paid_by != "member":
        raise HTTPException(
            status_code=422,
            detail=(
                "Only a fund the member pays by deduction can be left to the "
                "member's choice. Make the fund member-paid, or clear "
                '"the member chooses".'
            ),
        )


@router.post(
    "/locals/{local_id}/funds", response_model=UnionFundResponse, status_code=201
)
def create_fund(local_id: int, data: UnionFundCreate, db: Session = Depends(get_db)):
    _get_local(db, local_id)
    _check_name_free(db, UnionFund, local_id, data.name, what="fund")
    payload = data.model_dump()
    _check_fund_links(db, payload)
    _check_member_chooses(payload.get("paid_by"), payload.get("member_chooses"))
    f = UnionFund(local_id=local_id, **payload)
    db.add(f)
    db.flush()
    # the benefit code the pay run posts the fund through (piece 2)
    sync_fund_code(db, f)
    db.commit()
    db.refresh(f)
    return _fund_response(f)


@router.put("/funds/{fund_id}", response_model=UnionFundResponse)
def update_fund(fund_id: int, data: UnionFundUpdate, db: Session = Depends(get_db)):
    f = _get_fund(db, fund_id)
    changes = reject_null_updates(UnionFund, data.model_dump(exclude_unset=True))
    if "name" in changes:
        _check_name_free(db, UnionFund, f.local_id, changes["name"], f.id, "fund")
    _check_fund_links(db, changes)
    _check_member_chooses(
        changes.get("paid_by", f.paid_by),
        changes.get("member_chooses", f.member_chooses),
    )
    for k, v in changes.items():
        setattr(f, k, v)
    sync_fund_code(db, f)
    db.commit()
    db.refresh(f)
    return _fund_response(f)


@router.delete("/funds/{fund_id}")
def delete_fund(fund_id: int, db: Session = Depends(get_db)):
    f = _get_fund(db, fund_id)
    why = sheets.fund_in_use(db, f)
    if why:
        raise HTTPException(status_code=409, detail=why)
    if f.benefit_code_id:
        # the code stays for the stubs that snapshot it, retired
        from app.models.benefits import BenefitCode

        code = db.get(BenefitCode, f.benefit_code_id)
        if code is not None:
            code.is_active = False
    db.delete(f)
    db.commit()
    return {"status": "deleted", "id": fund_id}


# --- sheets ----------------------------------------------------------------
def _sheet_response(db: Session, s: UnionRateSheet) -> UnionSheetResponse:
    resp = UnionSheetResponse.model_validate(s)
    resp.options = sheets.sheet_options(s)
    resp.wages = [WageRowResponse.model_validate(w) for w in s.wages]
    resp.cells = [FundCellResponse.model_validate(c) for c in s.fund_rates]
    resp.extras = [SheetExtraResponse.model_validate(x) for x in s.extras]
    resp.resolved, resp.resolve_problem = _resolved(db, s)
    return resp


def _resolved(db: Session, s: UnionRateSheet):
    try:
        got = sheets.resolve_wages(db, s)
    except sheets.SheetProblem as exc:
        return [], str(exc)
    return [
        ResolvedWage(
            classification_id=cid,
            wage=float(v["wage"]),
            second_wage=(
                float(v["second_wage"]) if v["second_wage"] is not None else None
            ),
        )
        for cid, v in got.items()
    ], None


@router.post(
    "/locals/{local_id}/sheets", response_model=UnionSheetResponse, status_code=201
)
def create_sheet(local_id: int, data: UnionSheetCreate, db: Session = Depends(get_db)):
    _get_local(db, local_id)
    try:
        sheets.check_dates(
            db,
            local_id,
            data.effective_from,
            data.effective_from_time,
            data.effective_to,
        )
        s = UnionRateSheet(local_id=local_id, **data.model_dump(exclude={"options"}))
        sheets.store_options(s, data.options)
    except sheets.SheetProblem as exc:
        _problem(exc)
    db.add(s)
    db.commit()
    return _sheet_response(db, _get_sheet(db, s.id))


@router.get("/sheets/{sheet_id}", response_model=UnionSheetResponse)
def get_sheet(sheet_id: int, db: Session = Depends(get_db)):
    return _sheet_response(db, _get_sheet(db, sheet_id))


@router.put("/sheets/{sheet_id}", response_model=UnionSheetResponse)
def update_sheet(sheet_id: int, data: UnionSheetUpdate, db: Session = Depends(get_db)):
    """The sheet's header and its options. The grid has its own save."""
    s = _get_sheet(db, sheet_id)
    raw = data.model_dump(exclude_unset=True)
    options_sent = "options" in raw
    options = raw.pop("options", None)
    changes = reject_null_updates(UnionRateSheet, raw)
    try:
        sheets.check_dates(
            db,
            s.local_id,
            changes.get("effective_from", s.effective_from),
            changes.get("effective_from_time", s.effective_from_time),
            changes.get("effective_to", s.effective_to),
            ignore_id=s.id,
        )
        if options_sent:
            sheets.store_options(s, options)
    except sheets.SheetProblem as exc:
        _problem(exc)
    for k, v in changes.items():
        setattr(s, k, v)
    db.commit()
    return _sheet_response(db, _get_sheet(db, s.id))


@router.delete("/sheets/{sheet_id}")
def delete_sheet(sheet_id: int, db: Session = Depends(get_db)):
    """A sheet removed; the sheet it took over from runs on through its
    dates again."""
    s = _get_sheet(db, sheet_id)
    why = sheets.sheet_in_use(db, s)
    if why:
        raise HTTPException(status_code=409, detail=why)
    sheets.reopen_before(db, s)
    db.delete(s)
    db.commit()
    return {"status": "deleted", "id": sheet_id}


@router.put("/sheets/{sheet_id}/grid", response_model=UnionSheetResponse)
def save_grid(sheet_id: int, data: SheetGridIn, db: Session = Depends(get_db)):
    """Replace the sheet's wage rows and fund rates with these."""
    s = _get_sheet(db, sheet_id)
    try:
        sheets.replace_grid(
            db,
            s,
            [w.model_dump() for w in data.wages],
            [c.model_dump() for c in data.cells],
        )
    except sheets.SheetProblem as exc:
        db.rollback()
        _problem(exc)
    db.commit()
    return _sheet_response(db, _get_sheet(db, s.id))


@router.put("/sheets/{sheet_id}/extras", response_model=UnionSheetResponse)
def save_extras(
    sheet_id: int, extras: list[SheetExtraIn], db: Session = Depends(get_db)
):
    """Replace the sheet's premiums and allowances with these."""
    s = _get_sheet(db, sheet_id)
    sheets.replace_extras(db, s, [x.model_dump() for x in extras])
    db.commit()
    return _sheet_response(db, _get_sheet(db, s.id))


@router.post(
    "/sheets/{sheet_id}/copy-forward",
    response_model=UnionSheetResponse,
    status_code=201,
)
def copy_forward(sheet_id: int, data: CopyForwardIn, db: Session = Depends(get_db)):
    """A new sheet for the same local from this one, from a new date: every
    wage, fund rate, extra and option copied. This one ends the day before
    unless it already ends earlier."""
    s = _get_sheet(db, sheet_id)
    try:
        new = sheets.copy_forward(
            db, s, data.effective_from, data.effective_from_time, data.label
        )
    except sheets.SheetProblem as exc:
        db.rollback()
        _problem(exc)
    db.commit()
    return _sheet_response(db, _get_sheet(db, new.id))


@router.get("/sheets/{sheet_id}/resolve", response_model=list[ResolvedWage])
def resolve(sheet_id: int, db: Session = Depends(get_db)):
    """Every classification's wage on the sheet in dollars."""
    s = _get_sheet(db, sheet_id)
    got, problem = _resolved(db, s)
    if problem:
        raise HTTPException(status_code=422, detail=problem)
    return got


# --- fund reports (piece 3) ------------------------------------------------
# One local, one fund office, one month, from the frozen stub lines
# (app/services/union_fund_report.py). The screen's answer shows the last
# four of each Social Security number. The printed report (/pdf, /print)
# and the CSV carry the full number only when an administrator signed in
# asks (full_ssn=true): each number read writes an audit row (purpose print
# or export). An API token is refused the full number, grant or not, as
# POST /api/employees/{id}/ssn refuses it.
class FundOfficeAccountIn(StrictModel):
    account_number: Optional[str] = Field(default=None, max_length=60)


class FundReportBillIn(StrictModel):
    local_id: int
    vendor_id: int
    month: str = Field(max_length=7)
    basis: str = Field(default="period_end", max_length=12)
    bill_date: Optional[dt_date] = None


_TOKEN_FULL_SSN_REFUSAL = (
    "An API token cannot print or export full Social Security numbers: a fund "
    "report carries them only for an administrator signed in to SlowBooks "
    "Pro. Leave full_ssn off for the last four."
)


def _full_ssn_allowed(request: Request, full_ssn: bool) -> bool:
    """Whether this request may have the full numbers: only when asked, and
    only for an administrator signed in (never an API token)."""
    if not full_ssn:
        return False
    if getattr(getattr(request, "state", None), "token_principal", None):
        raise HTTPException(status_code=403, detail=_TOKEN_FULL_SSN_REFUSAL)
    require_admin(request)
    return True


def _report(db: Session, local_id: int, vendor_id, month: str, basis: str):
    from app.services import union_fund_report as ufr

    _get_local(db, local_id)
    try:
        return ufr.build(db, local_id, vendor_id, month, basis)
    except ufr.ReportProblem as exc:
        _problem(exc)


def _ssn_reader(db: Session, purpose: str):
    """The door to each member's full number for one document: an audit
    row per employee (employee_ssn.full_ssn_for_document), read once per
    employee however many rows the member has."""
    from app.services import employee_ssn

    actor = db.info.get("acting_username")

    def read(emp):
        try:
            return employee_ssn.full_ssn_for_document(db, emp, purpose, actor)
        except employee_ssn.SsnUnreadable:
            raise HTTPException(
                status_code=409,
                detail=said(
                    "{}'s full Social Security number can't be read: it was "
                    "saved under a payroll key this install no longer has. "
                    "Enter it again on the employee, or print the report with "
                    "the last four.",
                    emp.full_name,
                ),
            ) from None

    return read


@router.get("/locals/{local_id}/fund-offices")
def list_fund_offices(local_id: int, db: Session = Depends(get_db)):
    """The fund offices the local's funds are paid to, each with its funds
    and the company's account number with it; funds with no office are one
    entry with vendor_id null."""
    from app.services import union_fund_report as ufr

    return {"offices": ufr.offices(db, _get_local(db, local_id))}


@router.put("/locals/{local_id}/fund-offices/{vendor_id}")
def set_fund_office_account(
    local_id: int,
    vendor_id: int,
    data: FundOfficeAccountIn,
    db: Session = Depends(get_db),
):
    """The company's account number with a fund office for this local,
    printed on its fund reports (blank: the vendor's own Account number)."""
    from app.services import union_fund_report as ufr

    local = _get_local(db, local_id)
    if not any(f.vendor_id == vendor_id for f in local.funds):
        raise HTTPException(
            status_code=422,
            detail=said("No fund of {} is paid to that fund office.", local.name),
        )
    number = ufr.set_account_number(db, local.id, vendor_id, data.account_number)
    db.commit()
    return {"local_id": local.id, "vendor_id": vendor_id, "account_number": number}


@router.get("/fund-reports")
def fund_report(
    local_id: int,
    month: str = Query(..., max_length=7),
    vendor_id: Optional[int] = None,
    basis: str = Query("period_end", max_length=12),
    db: Session = Depends(get_db),
):
    """The fund report for one local, one fund office (vendor_id; left out
    for the funds with no office) and one month (YYYY-MM), by pay periods
    ending in the month (basis=period_end) or pay dates in it (pay_date).
    Social Security numbers are the last four."""
    from app.services import union_fund_report as ufr

    return ufr.as_json(_report(db, local_id, vendor_id, month, basis))


@router.get("/fund-reports/pdf")
def fund_report_pdf(
    request: Request,
    local_id: int,
    month: str = Query(..., max_length=7),
    vendor_id: Optional[int] = None,
    basis: str = Query("period_end", max_length=12),
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """The printed fund report. full_ssn=true prints each member's full
    Social Security number (an administrator signed in; each read is
    audited with purpose print); otherwise the last four."""
    from app.services import union_fund_report as ufr
    from app.services.pdf_service import render_pdf
    from app.services.request_utils import content_disposition, file_name

    full = _full_ssn_allowed(request, full_ssn)
    report = _report(db, local_id, vendor_id, month, basis)
    html = ufr.render_html(
        db, report, _ssn_reader(db, "print") if full else None, full_asked=full
    )
    pdf = render_pdf(html)
    db.commit()  # the audit rows of the numbers read
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition(
                file_name(*ufr.file_stem(report)) + ".pdf"
            )
        },
    )


@router.get("/fund-reports/print", response_class=HTMLResponse)
def fund_report_print(
    request: Request,
    local_id: int,
    month: str = Query(..., max_length=7),
    vendor_id: Optional[int] = None,
    basis: str = Query("period_end", max_length=12),
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """The printed fund report as a page that opens the print dialog."""
    from app.routes._print import print_page

    return print_page(fund_report_pdf)(
        request=request,
        local_id=local_id,
        month=month,
        vendor_id=vendor_id,
        basis=basis,
        full_ssn=full_ssn,
        db=db,
    )


@router.get("/fund-reports/csv")
def fund_report_csv(
    request: Request,
    local_id: int,
    month: str = Query(..., max_length=7),
    vendor_id: Optional[int] = None,
    basis: str = Query("period_end", max_length=12),
    full_ssn: bool = False,
    db: Session = Depends(get_db),
):
    """The fund report as CSV: a row per member line, a column per fund,
    plain numbers. full_ssn=true as for the PDF, audited with purpose
    export."""
    from app.routes.csv import _csv_response
    from app.services import union_fund_report as ufr
    from app.services.request_utils import file_name

    full = _full_ssn_allowed(request, full_ssn)
    report = _report(db, local_id, vendor_id, month, basis)
    text = ufr.csv_text(report, _ssn_reader(db, "export") if full else None)
    db.commit()  # the audit rows of the numbers read
    return _csv_response(text, file_name(*ufr.file_stem(report)) + ".csv", request)


@router.post("/fund-reports/bill", status_code=201)
def fund_report_bill(data: FundReportBillIn, db: Session = Depends(get_db)):
    """A vendor bill to the fund office for what of the report no bill
    holds yet, through the benefits remittance path: the liability accounts
    clear as a benefits remittance clears them, and the lines billed are
    marked so neither this report nor Benefits → Remittance bills them
    again. 409 with the bill's number when it is all billed already."""
    from app.services import benefits_engine
    from app.services import union_fund_report as ufr

    report = _report(db, data.local_id, data.vendor_id, data.month, data.basis)
    try:
        bill = ufr.make_bill(db, report, data.bill_date)
    except benefits_engine.AlreadyBilled as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except ValueError as exc:
        _problem(exc)
    return {
        "bill_id": bill.id,
        "bill_number": bill.bill_number,
        "total": float(bill.total),
    }


# --- the sheet's options at work (#1654) -----------------------------------
@router.get("/entry-context")
def entry_context(
    employee_id: int,
    date: dt_date,
    classification_id: Optional[int] = None,
    hours: Optional[float] = Query(default=None, ge=0, le=24),
    entry_id: Optional[int] = None,
    db: Session = Depends(get_db),
):
    """What a time entry's form shows for a union employee on a day: the
    work sheet and the home sheet in force, the overtime rule in words and
    the split it gives `hours`, the daily minimum, whether the "no employer
    contributions" box applies, and the premiums and allowances that can be
    chosen. Each is empty when the sheet does not have its option on."""
    from decimal import Decimal

    from app.services import union_options

    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    return union_options.entry_context(
        db,
        emp,
        date,
        classification_id,
        Decimal(str(hours)) if hours is not None else None,
        entry_id,
    )


class EmployeeUnionIn(StrictModel):
    """An employee's union section beyond the home local: the hours toward
    the next apprentice step, and the member-chosen funds turned on."""

    step_hours: Optional[float] = Field(default=None, ge=0, le=99999)
    opt_in_fund_ids: list[int] = []


@router.get("/employees/{employee_id}")
def get_employee_union(employee_id: int, db: Session = Depends(get_db)):
    """The employee's hours toward the next apprentice step (and the step
    the home sheet in force today leads to), and the home local's funds the
    member chooses, each on or off."""
    from app.services import union_options

    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    return union_options.employee_union(db, emp)


@router.put("/employees/{employee_id}")
def set_employee_union(
    employee_id: int, data: EmployeeUnionIn, db: Session = Depends(get_db)
):
    from decimal import Decimal

    from app.services import union_options
    from app.services.accounting import _q

    emp = db.get(Employee, employee_id)
    if emp is None:
        raise HTTPException(status_code=404, detail="Employee not found")
    if data.step_hours is not None and data.step_hours != round(data.step_hours, 2):
        raise HTTPException(
            status_code=422,
            detail="Hours toward the next step take at most two decimal places.",
        )
    emp.union_step_hours = (
        _q(Decimal(str(data.step_hours))) if data.step_hours is not None else None
    )
    try:
        union_options.set_choices(db, emp, data.opt_in_fund_ids)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db.commit()
    return union_options.employee_union(db, emp)
