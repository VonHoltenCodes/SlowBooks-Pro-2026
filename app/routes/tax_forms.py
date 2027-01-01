# ============================================================================
# Payroll tax forms — 941, 940, W-2 / W-3, state SUI, 1099-NEC / 1096
# ============================================================================

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import AfterValidator
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.contacts import Vendor
from app.models.payroll import Employee
from app.schemas.common import check_quarter
from app.services.tax_forms import form_941, form_940, w2_w3, state_sui, tax_liability
from app.services import form_1099
from app.services.payroll_documents import employer_block
from app.schemas.payroll import W2Box12AmountInput
from app.services import w2_box12
from app.services.w2_box12 import box12_opening_notes
from app.services.request_utils import content_disposition, file_name

router = APIRouter(prefix="/api/tax-forms", tags=["tax-forms"])

# A tax year the forms can be dated in: 99999 reached date() and answered a
# 500 (#755 review; a payroll token can reach these routes now).
TaxYear = Annotated[int, Query(ge=1900, le=9999)]
# A quarter, 1 to 4: refused as the year is, a 422 with a sentence naming
# the four (#810; it was a 400, "quarter must be 1-4").
TaxQuarter = Annotated[int, Query(), AfterValidator(check_quarter)]


def _employee_or_404(db: Session, employee_id: int) -> None:
    """A W-2 for an employee who isn't on file is a 404, not a $0 form."""
    if db.get(Employee, employee_id) is None:
        raise HTTPException(status_code=404, detail="Employee not found")


def _company(db: Session) -> dict:
    """The company in Settings (not the "My Company" config default)."""
    return employer_block(db)


# The employer a form asks for: its name, its address and its EIN.
_FORM_EMPLOYER_FIELDS = ("name", "address", "city", "state", "zip", "ein")


def _pdf(content: bytes, *name) -> Response:
    """A form's PDF, named for the form and the person it is for
    ("W-2_2026_Lena-Ortiz.pdf", "941_2026_Q3.pdf"). The names used to
    carry internal ids ("w2_2026_emp1.pdf", "1099nec_2026_vendor3.pdf"),
    which told the owner nothing in the Reports folder (2.18.0 gate,
    NEW-6)."""
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": content_disposition(file_name(*name) + ".pdf")},
    )


# --- Form 941 — quarterly federal -----------------------------------------
@router.get("/941")
def get_941(year: TaxYear, quarter: TaxQuarter, db: Session = Depends(get_db)):
    """The quarter's figures, and the employer the form is for: what the PDF
    prints at the top (#1753). Added here, not in compute_941, whose figures
    are hashed beside the employer block (document_audit.form_content_hash)."""
    company = _company(db)
    return {
        **form_941.compute_941(db, year, quarter),
        "company": {field: company[field] for field in _FORM_EMPLOYER_FIELDS},
    }


@router.get("/941/pdf")
def get_941_pdf(year: TaxYear, quarter: TaxQuarter, db: Session = Depends(get_db)):
    pdf = form_941.generate_941_pdf(db, year, quarter, _company(db))
    return _pdf(pdf, "941", year, f"Q{quarter}")


# --- Form 940 — annual FUTA ------------------------------------------------
@router.get("/940")
def get_940(year: TaxYear, db: Session = Depends(get_db)):
    """Form 940 (FUTA) for the year. `total_payments` is line 3;
    `line_4_exempt_payments`, `line_5_over_wage_base` and `line_6_subtotal`
    are lines 4, 5 and 6, and `exempt_payments` is lines 4 and 5 together;
    `futa_taxable_wages` is line 7, and `total_futa_tax` is line 8: line 7
    times 0.006, rounded once (#1925). `futa_tax_accrued` is what the year's
    paychecks and opening balances accrued, each paycheck's tax rounded to
    the cent, which is the sum the books' FUTA payable account has; it can
    be a few cents from line 8. `line_4_boxes` lists the boxes to check,
    4a to 4e, each with its amount and the payments it is for.
    `opening_payments_undivided` is the part of line 5 from opening balances
    already at the wage base, entered as totals: exempt pay in it cannot be
    told apart."""
    return form_940.compute_940(db, year)


@router.get("/940/pdf")
def get_940_pdf(year: TaxYear, db: Session = Depends(get_db)):
    pdf = form_940.generate_940_pdf(db, year, _company(db))
    return _pdf(pdf, "940", year)


# --- W-2 / W-3 -------------------------------------------------------------
@router.get("/w2")
def get_all_w2(year: TaxYear, db: Session = Depends(get_db)):
    return {
        "year": year,
        "w3": w2_w3.compute_w3(db, year),
        "w2": w2_w3.compute_all_w2(db, year),
    }


@router.get("/w2/{employee_id}")
def get_w2(employee_id: int, year: TaxYear, db: Session = Depends(get_db)):
    _employee_or_404(db, employee_id)
    return w2_w3.compute_w2(db, year, employee_id)


@router.get("/w2/{employee_id}/pdf")
def get_w2_pdf(employee_id: int, year: TaxYear, db: Session = Depends(get_db)):
    _employee_or_404(db, employee_id)
    pdf = w2_w3.generate_w2_pdf(db, year, employee_id, _company(db))
    emp = db.query(Employee).filter(Employee.id == employee_id).first()
    return _pdf(pdf, "W-2", year, emp.full_name if emp else None)


# --- W-2 box 12 amounts entered by hand: code TT (#1924) -------------------
def _entered_amounts(db: Session, year: int, employee_id: int | None = None) -> dict:
    """What GET /w2-box12 answers, for the year or for one employee of it."""
    entered = w2_box12.entered_by_employee(db, year, employee_id)
    hours = w2_box12.overtime_hours(db, year, employee_id)
    people = (
        db.query(Employee).filter(Employee.id.in_(set(entered) | set(hours))).all()
        if entered or hours
        else []
    )
    return {
        "year": year,
        "codes": [
            {
                "code": code,
                "label": text,
                "from_year": w2_box12.ENTERED_FROM_YEAR[code],
            }
            for code, text in w2_box12.ENTERED_CODES.items()
        ],
        "employees": [
            {
                "employee_id": emp.id,
                "name": emp.full_name,
                "overtime_hours": str(hours.get(emp.id, 0)),
                "amounts": {
                    code: str(amount)
                    for code, amount in sorted(entered.get(emp.id, {}).items())
                },
            }
            for emp in sorted(people, key=lambda e: (e.full_name, e.id))
        ],
        "notes": w2_box12.box12_overtime_notes(db, year, employee_id),
    }


@router.get("/w2-box12")
def get_w2_box12_amounts(year: TaxYear, db: Session = Depends(get_db)):
    """The W-2 box 12 amounts entered by hand for the year (#1924). `codes`
    lists the codes an amount is entered for: TT, the year's qualified
    overtime, on the W-2 from 2026. `employees` has each employee with
    overtime hours on the year's processed paychecks or an amount entered:
    `overtime_hours` (overtime and double-time together) and `amounts`, code
    to amount; an amount of "0.00" says there is none to report. `notes` has
    a sentence for each employee with overtime hours and no TT amount.

    Code TT is only the premium part of the overtime the Fair Labor Standards
    Act requires (the "half" of time-and-a-half), so SlowBooks Pro does not
    work it out from the hours. Set one with
    PUT /api/tax-forms/w2/{employee_id}/box12."""
    return _entered_amounts(db, year)


@router.put("/w2/{employee_id}/box12")
def put_w2_box12_amount(
    employee_id: int, data: W2Box12AmountInput, db: Session = Depends(get_db)
):
    """Enter, change or take away the employee's W-2 box 12 amount for
    `year` under `code` (TT, qualified overtime; #1924). The W-2 prints it
    in box 12 and GET /api/tax-forms/w2 carries it in `box12`; boxes 1, 3
    and 5 and the W-3 stay as they are. `amount` 0 says none of the overtime
    qualifies, and null takes the entry away. The audit log keeps the amount
    before and after. Answers the employee's entry as GET /w2-box12 lists
    it (`employees` is empty once there is no entry and no overtime)."""
    _employee_or_404(db, employee_id)
    try:
        w2_box12.set_entered(db, employee_id, data.year, data.code, data.amount)
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(e))
    db.commit()
    return _entered_amounts(db, data.year, employee_id)


# --- Paychecks with no work state (#818) -----------------------------------
@router.get("/work-state-missing")
def get_work_state_missing(year: TaxYear, db: Session = Depends(get_db)):
    """The employees paid in the year with no work state: their wages are
    on no state's SUI report and the W-2 leaves the state boxes empty; and
    the employees whose opening balance the W-2's local boxes (#1691) or
    box 12 (#1728) can't include. The Tax Forms page shows these sentences.
    The notes about box 12 code TT (#1924) are GET /api/tax-forms/w2-box12's
    `notes`, which the page shows for the W-2 year chosen."""
    return {
        "year": year,
        "warnings": w2_w3.missing_work_state(db, year)
        + w2_w3.local_opening_notes(db, year)
        + box12_opening_notes(db, year),
    }


# --- State unemployment ----------------------------------------------------
@router.get("/sui")
def get_sui(
    year: TaxYear,
    quarter: TaxQuarter,
    state: str = Query(default=None),
    db: Session = Depends(get_db),
):
    return state_sui.compute_sui(db, year, quarter, state)


# --- Quarterly tax liability schedule --------------------------------------
@router.get("/liability")
def get_tax_liability(
    year: TaxYear, quarter: TaxQuarter, db: Session = Depends(get_db)
):
    """What payroll tax is owed for the quarter, and when it is due. The
    year is 1900 to 9999 and the quarter 1 to 4; any other is a 422 naming
    the bounds (#810). A state item given a liability account of its own
    under Settings → Payroll Accounts (#1731) has a line of its own, with
    `accounts`: each account the quarter's runs posted it to, the `amount`
    they put there and the account's `balance` now. "State Other" then has
    `accounts` too, for what is still in the account they all shared."""
    return tax_liability.compute_tax_liability(db, year, quarter)


# --- 1099-NEC / 1096 -------------------------------------------------------
@router.get("/1099")
def get_1099(year: TaxYear, db: Session = Depends(get_db)):
    """The year's 1099-NEC vendors and the 1096. A 1099 vendor paid nothing
    in the year, or paid only by card (#1756), has no form to file and is left off the list and the Tax
    Forms picker; `unpaid` counts them, so the picker can say why it is
    empty (2.31.3 gate, #813). `counted_together` is there when several
    vendor records are one payee: a sentence for each, saying which were
    counted together toward the threshold."""
    every = form_1099.compute_1099_data(db, year)
    paid = [v for v in every if v["total_paid"] > 0]
    together = form_1099.counted_together_notes(db, year, "NEC")
    return {
        "year": year,
        "threshold": float(form_1099.nec_threshold(year)),
        "transmittal": form_1099.compute_1096(db, year),
        "vendors": paid,
        "unpaid": len(every) - len(paid),
        **({"counted_together": together} if together else {}),
    }


@router.get("/1099/{vendor_id}/pdf")
def get_1099_pdf(vendor_id: int, year: TaxYear, db: Session = Depends(get_db)):
    try:
        pdf = form_1099.generate_1099_nec_pdf(db, year, vendor_id, _company(db))
    except ValueError as e:
        # form_1099 raises ValueError for missing or non-1099 vendors; surface
        # as 404 instead of leaking a 500 stack trace to the operator running
        # year-end forms.
        raise HTTPException(status_code=404, detail=str(e))
    vendor = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    return _pdf(pdf, "1099-NEC", year, vendor.name if vendor else None)


@router.get("/1096/pdf")
def get_1096_pdf(year: TaxYear, db: Session = Depends(get_db)):
    pdf = form_1099.generate_1096_pdf(db, year, _company(db))
    return _pdf(pdf, "1096", year)


# --- 1099-MISC / 1096 (1099-MISC) ------------------------------------------
@router.get("/1099-misc")
def get_1099_misc(year: TaxYear, db: Session = Depends(get_db)):
    """The year's 1099-MISC vendors and the 1096 transmittal for them, as
    /1099 does for the NEC: vendors paid nothing in the year are left off
    the list and counted in `unpaid`, and `counted_together` is as there."""
    every = form_1099.compute_1099_misc_data(db, year)
    paid = [v for v in every if v["total_paid"] > 0]
    together = form_1099.counted_together_notes(db, year, "MISC")
    return {
        "year": year,
        "transmittal": form_1099.compute_1096_misc(db, year),
        "vendors": paid,
        "unpaid": len(every) - len(paid),
        **({"counted_together": together} if together else {}),
    }


@router.get("/1099-misc/{vendor_id}/pdf")
def get_1099_misc_pdf(vendor_id: int, year: TaxYear, db: Session = Depends(get_db)):
    try:
        pdf = form_1099.generate_1099_misc_pdf(db, year, vendor_id, _company(db))
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    vendor = db.query(Vendor).filter(Vendor.id == vendor_id).first()
    return _pdf(pdf, "1099-MISC", year, vendor.name if vendor else None)


@router.get("/1096-misc/pdf")
def get_1096_misc_pdf(year: TaxYear, db: Session = Depends(get_db)):
    pdf = form_1099.generate_1096_misc_pdf(db, year, _company(db))
    return _pdf(pdf, "1096-MISC", year)
