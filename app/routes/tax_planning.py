"""Tax planning endpoints. No database dependency on the calculator/report."""

from datetime import date
from io import StringIO
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.csv import _csv_response
from app.routes.reports.financial import profit_loss
from app.schemas.tax_planning import TaxPlan
from app.services.csv_export import _SafeWriter
from app.services.tax_planning import calculate, rule_info, PlanningError

router = APIRouter(prefix="/api/tax/planning", tags=["tax planning"])


@router.get("/rules")
def planning_rules():
    return rule_info()


@router.get("/book-baseline")
def book_baseline(
    year: int,
    basis: Literal["cash", "accrual"] = "cash",
    db: Session = Depends(get_db),
):
    """Read the existing P&L; never imply book totals are tax deductions."""
    if year not in (2026, 2027):
        raise HTTPException(status_code=422, detail="Only 2026 and 2027 are supported.")
    start, end = date(year, 1, 1), date(year, 12, 31)
    pl = profit_loss(start, end, db, basis=basis)
    return {
        "year": year,
        "basis": basis,
        "start": start,
        "end": end,
        "gross_receipts": pl["total_income"],
        "deductible_expenses": round(pl["total_expenses"] + pl["total_cogs"], 2),
        "book_net_income": pl["net_income"],
        "note": "Book totals only. Review non-deductible amounts, depreciation, "
        "personal/share-of-income adjustments and forecast the rest of the year.",
    }


def _calculate(plan):
    try:
        return calculate(plan)
    except PlanningError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err


@router.post("/calculate")
def calculate_plan(plan: TaxPlan, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return _calculate(plan)


@router.post("/report")
def review_report(plan: TaxPlan):
    """CSV review packet: assumptions, annual calculations, warnings, sources.

    Same validated calculation as the UI. No records or tax elections saved.
    """
    report = _calculate(plan)
    out = StringIO()
    writer = _SafeWriter(out)
    writer.writerow(["SlowBooks Pro - CPA review (planning estimates only)"])
    writer.writerow(["Rules", *report["rule_versions"].values()])
    writer.writerow(["Section", "Scenario", "Year", "Field", "Value"])

    def flatten(prefix, value):
        if isinstance(value, dict):
            for key, item in value.items():
                yield from flatten(f"{prefix}.{key}" if prefix else key, item)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                yield from flatten(f"{prefix}[{index}]", item)
        else:
            yield prefix, value

    for key, value in flatten("", report["assumptions"]):
        writer.writerow(["Input", "", "", key, value])
    for scenario in report["scenarios"]:
        name = scenario["name"]
        for field, val in scenario.items():
            if field not in ("name", "years", "timing"):
                writer.writerow(["Scenario", name, "", field, val])
        for field, val in scenario["timing"].items():
            writer.writerow(["Timing", name, "", field, val])
        for result in scenario["years"]:
            for field, value in flatten("", result):
                writer.writerow(["Projection", name, result["year"], field, value])
    for note in report["limitations"]:
        writer.writerow(["Limitation", "", "", "", note])
    for label, url in report["sources"].items():
        writer.writerow(["Source", "", "", label, url])
    response = _csv_response(out.getvalue(), "tax_planning_cpa_review.csv")
    response.headers["Cache-Control"] = "no-store"
    return response
