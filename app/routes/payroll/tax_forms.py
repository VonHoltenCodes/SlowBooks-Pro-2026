from decimal import Decimal

from typing import Annotated

from fastapi import Depends, HTTPException, Path, Query
from fastapi.responses import Response, JSONResponse
from pydantic import AfterValidator
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.payroll._router import router
from app.models.payroll import Employee
from app.schemas.common import check_quarter
from app.services.document_audit import (
    audit_footer_context,
    form_content_hash,
    record_doc_audit,
)
from app.services.payroll_documents import employer_block
from app.services.request_utils import content_disposition, file_name
from app.services.tax_forms.form_940 import compute_940, generate_940_pdf
from app.services.tax_forms.form_941 import compute_941, generate_941_pdf
from app.services.w2_box12 import box12_opening_notes, box12_overtime_notes
from app.services.tax_forms.w2_w3 import (
    compute_w2,
    local_opening_notes,
    missing_work_state,
    w2_state_lines,
    compute_w3,
    generate_w2_pdf,
    generate_w3_pdf,
)

# --- Tier 3: Tax Form Generation -----------------------------------------------

# A tax year the forms can be dated in, as /api/tax-forms bounds it (#762):
# 99999 reached date() and answered a 500 here too (2.31.12 gate, W-137).
TaxYearQuery = Annotated[int, Query(ge=1900, le=9999)]
TaxYearPath = Annotated[int, Path(ge=1900, le=9999)]
# A quarter, 1 to 4, refused as the year is: a 422 naming the four (#810).
QuarterPath = Annotated[int, Path(), AfterValidator(check_quarter)]


@router.post("/forms/w2/{emp_id}", response_class=Response)
def generate_w2_form(
    emp_id: int,
    year: TaxYearQuery,
    db: Session = Depends(get_db),
):
    """Generate W-2 form PDF for an employee for the given year.

    Returns a PDF file with the employee's W-2 data: gross, federal, state,
    SS, Medicare, and other withholdings for the calendar year.
    """
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    # Thin wrapper over the authoritative compute_w2 service (same one the
    # /pdf endpoint uses). The service applies the Social Security wage-base
    # cap to box 3 and reports box 4/box 6 as the actual taxes withheld; the
    # JSON shape below maps its keys onto the legacy box_N field names.
    data = compute_w2(db, year, emp_id)
    company = employer_block(db)
    w2_data = {
        "box_1": str(data["box1_federal_wages"]),
        "box_2": str(data["box2_federal_tax_withheld"]),
        "box_3": str(data["box3_ss_wages"]),
        "box_4": str(data["box4_ss_tax_withheld"]),
        "box_5": str(data["box5_medicare_wages"]),
        "box_6": str(data["box6_medicare_tax_withheld"]),
        "box_16": str(data["box16_state_wages"]),
        "box_17": str(data["box17_state_income_tax"]),
        "employee_ssn": (
            f"XXX-XX-{emp.ssn_last_four}" if emp.ssn_last_four else "XXX-XX-XXXX"
        ),
        "employee_name": f"{emp.first_name} {emp.last_name}",
        "employer_ein": company["ein"] or "XX-XXXXXXX",
        "employer_name": company["name"],
        "tax_year": str(year),
    }
    # boxes 15-17 one line per state (box_16/box_17 above are the totals)
    w2_data["states"] = [
        {
            "box_15": line["state"],
            "box_16": str(line["box16_state_wages"]),
            "box_17": str(line["box17_state_income_tax"]),
        }
        for line in w2_state_lines(db, year, emp_id)
    ]
    # boxes 12 and 13 (#1728); neither key is here for an employee with none.
    # Box 12 has the amount entered under code TT too (#1924).
    if data.get("box12"):
        w2_data["box_12"] = [
            {"code": line["code"], "amount": str(line["amount"])}
            for line in data["box12"]
        ]
    if data.get("box13_retirement_plan"):
        w2_data["box_13_retirement_plan"] = True
    # earnings types with a box 14 label (#1690)
    if data.get("box14"):
        w2_data["box_14"] = [
            {"label": line["label"], "amount": str(line["amount"])}
            for line in data["box14"]
        ]
    # boxes 18-20 one line per locality, and the Local Services Tax in box
    # 14 (#1691); neither key is here for an employee with none
    if data.get("localities"):
        w2_data["localities"] = [
            {
                "box_18": str(line["box18_local_wages"]),
                "box_19": str(line["box19_local_income_tax"]),
                "box_20": line["box20_locality"],
            }
            for line in data["localities"]
        ]
    if data.get("box14_local_services_tax"):
        w2_data.setdefault("box_14", []).extend(
            [{"label": "LST", "amount": str(data["box14_local_services_tax"])}]
        )
    # paychecks figured with no work state are in no state's boxes (#818)
    warnings = missing_work_state(db, year, employee_id=emp_id)
    warnings += local_opening_notes(db, year, emp_id)
    warnings += box12_opening_notes(db, year, emp_id)
    # overtime hours and no amount for box 12 code TT (#1924)
    warnings += box12_overtime_notes(db, year, emp_id)
    if warnings:
        w2_data["warnings"] = warnings

    return JSONResponse(content=w2_data, status_code=200)


@router.post("/forms/w3/{year}", response_class=Response)
def generate_w3_form(
    year: TaxYearPath,
    db: Session = Depends(get_db),
):
    """Generate W-3 form (summary of all W-2s) for the given year.

    Returns a PDF file with aggregate W-2 data for all employees.
    """
    # Thin wrapper over compute_w3 — the same service the /pdf endpoint uses.
    # It aggregates every W-2 for the year (each built with the SS wage-base
    # cap applied) in a single pass.
    data = compute_w3(db, year)
    company = employer_block(db)
    w3_data = {
        "box_1": str(data["box1_federal_wages"]),
        "box_2": str(data["box2_federal_tax_withheld"]),
        "box_3": str(data["box3_ss_wages"]),
        "box_4": str(data["box4_ss_tax_withheld"]),
        "box_5": str(data["box5_medicare_wages"]),
        "box_6": str(data["box6_medicare_tax_withheld"]),
        "box_16": str(data["box16_state_wages"]),
        "box_17": str(data["box17_state_income_tax"]),
        "number_of_w2s": str(data["num_w2"]),
        "employer_ein": company["ein"] or "XX-XXXXXXX",
        "employer_name": company["name"],
        "employer_address": company["address"],
        "tax_year": str(year),
    }
    if "box18_local_wages" in data:  # local tax jurisdictions (#1691)
        w3_data["box_18"] = str(data["box18_local_wages"])
        w3_data["box_19"] = str(data["box19_local_income_tax"])
    if "box12a_deferred_compensation" in data:  # (#1728)
        w3_data["box_12a"] = str(data["box12a_deferred_compensation"])

    return JSONResponse(content=w3_data, status_code=200)


@router.post("/forms/940/{year}", response_class=Response)
def generate_form_940(
    year: TaxYearPath,
    db: Session = Depends(get_db),
):
    """Form 940 (FUTA) for the given year, as JSON.

    The figures are GET /api/tax-forms/940's, from the same computation and
    the same Schedule A table: `credit_reduction` is line 11, the FUTA
    taxable wages times the company's state's credit reduction rate for the
    year, with `credit_reduction_state` and `credit_reduction_rate` beside
    it (null, "0.00" and "0" when the state has none that year, #810), and
    `total_futa_tax_after_adjustments` is line 12.

    `box_2` is line 8: line 7 (`box_1`) times 0.006, rounded once (#1925).
    `futa_tax_accrued` is what the year's paychecks and opening balances
    accrued, each paycheck's tax rounded to the cent, which is the sum the
    books' FUTA payable account has; it can be a few cents from line 8.

    `line_4_exempt_payments`, `line_5_over_wage_base` and `line_6_subtotal`
    are lines 4, 5 and 6; `exempt_payments` is lines 4 and 5 together.
    `line_4_boxes` lists the boxes to check, 4a to 4e, each with its amount
    and the payments it is for. `opening_payments_undivided` is the part of
    line 5 from opening balances already at the wage base, entered as totals:
    exempt pay in it cannot be told apart."""
    # Thin wrapper over compute_940 — the same service the /pdf endpoint uses.
    # It applies the $7,000 per-employee FUTA wage base across the year's pay
    # stubs in a single pass; line 8 is line 7 times 0.006 (#1925).
    data = compute_940(db, year)
    company = employer_block(db)
    form_940_data = {
        "box_1": str(data["futa_taxable_wages"]),  # Wages subject to FUTA
        "box_2": str(data["total_futa_tax"]),  # FUTA tax for the year
        "futa_tax_accrued": str(data["futa_tax_accrued"]),
        "total_payments": str(data["total_payments"]),
        "exempt_payments": str(data["exempt_payments"]),
        "line_4_exempt_payments": str(data["line_4_exempt_payments"]),
        "line_4_boxes": [
            {
                **box,
                "amount": str(box["amount"]),
                "payments": [
                    {**p, "amount": str(p["amount"])} for p in box["payments"]
                ],
            }
            for box in data["line_4_boxes"]
        ],
        "line_5_over_wage_base": str(data["line_5_over_wage_base"]),
        "line_6_subtotal": str(data["line_6_subtotal"]),
        "opening_payments_undivided": str(data["opening_payments_undivided"]),
        # Line 11 / 12, as GET /api/tax-forms/940 carries them for a
        # credit-reduction state employer; always here, at zero otherwise
        # (#810: it read "0" with no state or rate beside it).
        "credit_reduction_state": data.get("credit_reduction_state"),
        "credit_reduction_rate": str(data.get("credit_reduction_rate", Decimal("0"))),
        "credit_reduction": str(data.get("credit_reduction", Decimal("0.00"))),
        "total_futa_tax_after_adjustments": str(
            data.get("total_futa_tax_after_adjustments", data["total_futa_tax"])
        ),
        "employer_ein": company["ein"] or "XX-XXXXXXX",
        "employer_name": company["name"],
        "tax_year": str(year),
        "payment_status": "Not yet filed",
    }

    return JSONResponse(content=form_940_data, status_code=200)


@router.post("/forms/941/{year}/{quarter}", response_class=Response)
def generate_form_941(
    year: TaxYearPath,
    quarter: QuarterPath,
    db: Session = Depends(get_db),
):
    """Generate Form 941 (quarterly FICA) for the given year and quarter.

    Returns a PDF file with quarterly federal payroll tax information.
    """

    # Thin wrapper over compute_941 — the same service the /pdf endpoint uses.
    # It aggregates the quarter's PROCESSED pay stubs (single pass) into wage,
    # withholding and combined-FICA-tax totals.
    data = compute_941(db, year, quarter)
    company = employer_block(db)
    form_941_data = {
        "quarter": str(quarter),
        "year": str(year),
        "box_1": str(data["total_wages"]),  # Total wages, tips, other comp
        "box_2": str(data["federal_income_tax_withheld"]),  # Federal income tax
        "box_3": str(data["social_security_wages"]),  # Social security wages
        "box_4": str(data["social_security_tax"]),  # Social security tax
        "box_5": str(data["medicare_wages"]),  # Medicare wages and tips
        "box_6": str(data["medicare_tax"]),  # Medicare tax
        "box_12": str(data["total_tax_liability"]),  # Total tax after adjustments
        "number_of_employees": str(data["num_employees"]),  # paid in the quarter
        "line_1": str(data["line_1_employees"]),  # on the payroll on the 12th
        "employer_ein": company["ein"] or "XX-XXXXXXX",
        "employer_name": company["name"],
        "payment_status": "Not yet filed",
    }

    return JSONResponse(content=form_941_data, status_code=200)


# --- Tier 3: Tax Form PDFs --------------------------------------------------
#
# The /forms/* endpoints above return JSON — useful for future e-file
# integration and machine-readable consumers. These /pdf variants render
# the same data through WeasyPrint templates so the admin UI's "Generate"
# buttons produce printable forms instead of raw JSON.
#
# Each answers GET as well as POST. The Tax Forms page opens them the way
# invoices open (window.open on the URL), which the desktop shim turns into
# a fetch + native PDF viewer; the page used to POST, wrap the reply in a
# blob: URL and window.open that, which WKWebView silently ignores — the
# Mac app produced nothing for W-2, W-3, 940 or 941 (2.17.3, macbase1 F23).
# POST stays for callers that already use it.
#
# The PDFs are not pixel-exact replicas of the IRS-published forms — they
# show all the right data in a readable layout with a clear disclaimer.
# Match against the official form before filing.


def _company_for_pdf(db: Session) -> dict:
    """The company in Settings, as the tax-form templates expect it."""
    return employer_block(db)


def _pdf_response(pdf_bytes: bytes, *name) -> Response:
    """The form's PDF, named for the form and the person it is for:
    "W-2_2026_Lena-Ortiz.pdf", not "w2_1_2026.pdf" (2.18.0 gate, NEW-6)."""
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": content_disposition(file_name(*name) + ".pdf")},
    )


def _hash_and_audit(
    db: Session, doc_type: str, doc_key: str, company: dict, data: dict
) -> dict:
    """Hash the (company, data) pair, write the audit row, return the
    footer-context dict the templates expect."""
    content_hash = form_content_hash(company, data)
    audit = record_doc_audit(db, doc_type, doc_key, content_hash)
    return audit_footer_context(audit)


@router.get("/forms/w2/{emp_id}/pdf", response_class=Response)
@router.post("/forms/w2/{emp_id}/pdf", response_class=Response)
def generate_w2_form_pdf(
    emp_id: int,
    year: TaxYearQuery,
    db: Session = Depends(get_db),
):
    """W-2 PDF for one employee for the given calendar year."""
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    company = _company_for_pdf(db)
    audit = _hash_and_audit(
        db, "w2", f"emp{emp_id}-yr{year}", company, compute_w2(db, year, emp_id)
    )
    pdf = generate_w2_pdf(db, year, emp_id, company, audit=audit)
    return _pdf_response(pdf, "W-2", year, emp.full_name)


@router.get("/forms/w3/{year}/pdf", response_class=Response)
@router.post("/forms/w3/{year}/pdf", response_class=Response)
def generate_w3_form_pdf(year: TaxYearPath, db: Session = Depends(get_db)):
    """W-3 transmittal PDF — aggregate across every W-2 for the year."""
    company = _company_for_pdf(db)
    audit = _hash_and_audit(db, "w3", f"yr{year}", company, compute_w3(db, year))
    pdf = generate_w3_pdf(db, year, company, audit=audit)
    return _pdf_response(pdf, "W-3", year)


@router.get("/forms/940/{year}/pdf", response_class=Response)
@router.post("/forms/940/{year}/pdf", response_class=Response)
def generate_form_940_pdf(year: TaxYearPath, db: Session = Depends(get_db)):
    """Form 940 (FUTA) PDF for the given calendar year."""
    company = _company_for_pdf(db)
    audit = _hash_and_audit(db, "940", f"yr{year}", company, compute_940(db, year))
    pdf = generate_940_pdf(db, year, company, audit=audit)
    return _pdf_response(pdf, "940", year)


@router.get("/forms/941/{year}/{quarter}/pdf", response_class=Response)
@router.post("/forms/941/{year}/{quarter}/pdf", response_class=Response)
def generate_form_941_pdf(
    year: TaxYearPath, quarter: QuarterPath, db: Session = Depends(get_db)
):
    """Form 941 (quarterly FICA) PDF for year + quarter."""
    company = _company_for_pdf(db)
    audit = _hash_and_audit(
        db,
        "941",
        f"yr{year}-q{quarter}",
        company,
        compute_941(db, year, quarter),
    )
    pdf = generate_941_pdf(db, year, quarter, company, audit=audit)
    return _pdf_response(pdf, "941", year, f"Q{quarter}")
