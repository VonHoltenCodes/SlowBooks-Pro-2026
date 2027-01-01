# ============================================================================
# Combined Profit and Loss and Combined Balance Sheet (#1983): the routes.
# What they answer is app/services/combined_reports.py's.
#
# For a signed-in person only. The reports read several company files, and
# an API token (so the AI assistant too) works in the one company it was
# made in: the gate in app/main.py refuses a token before it gets here, and
# each route refuses one again.
# ============================================================================

from datetime import date
from typing import Annotated, Optional

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.reports._router import router
from app.services import combined_reports

_COMPANIES = Query(
    description=(
        "The company files to put side by side, as GET "
        "/api/reports/combined-companies lists them (`file`); left out, "
        "every company the signed-in person may open"
    ),
)
_BASIS = Query(
    default=None,
    description="accrual or cash, for every column; omitted, the default "
    "report basis of the company in hand",
)
Companies = Annotated[Optional[list[str]], _COMPANIES]


def _person(request: Request) -> dict:
    """The signed-in person's session; an API token is refused."""
    if getattr(request.state, "token_principal", None) is not None:
        raise HTTPException(status_code=403, detail=combined_reports.NO_TOKENS)
    return request.session


def _run(build, *args):
    try:
        return build(*args)
    except combined_reports.Refused as exc:
        raise HTTPException(status_code=exc.status, detail=exc.sentence) from None


@router.get("/combined-companies")
def combined_companies(request: Request, db: Session = Depends(get_db)):
    """Whether this install has combined reports, and the companies the
    signed-in person may put in one: those they can open with the sign-in
    they used. A server that serves one company answers `available: false`
    with the sentence saying so."""
    return combined_reports.offered(_person(request), db)


def _profit_loss(request, db, companies, start_date, end_date, basis) -> dict:
    return _run(
        combined_reports.profit_loss,
        _person(request),
        db,
        companies,
        start_date,
        end_date,
        basis,
    )


def _balance_sheet(request, db, companies, as_of_date, basis) -> dict:
    return _run(
        combined_reports.balance_sheet,
        _person(request),
        db,
        companies,
        as_of_date,
        basis,
    )


@router.get("/combined-profit-loss")
def combined_profit_loss(
    request: Request,
    companies: Companies = None,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    basis: Optional[str] = _BASIS,
    db: Session = Depends(get_db),
):
    """The Combined Profit and Loss: a column for each company, each one
    that company's own Profit and Loss for the same dates and basis, and a
    Total column. Accounts line up by number and name. Amounts between the
    companies are not eliminated. Nothing is written to any company file.
    A company the signed-in person may not open refuses the request (403);
    a server that serves one company answers 409."""
    return _profit_loss(request, db, companies, start_date, end_date, basis)


@router.get("/combined-profit-loss/pdf")
def combined_profit_loss_pdf(
    request: Request,
    companies: Companies = None,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    basis: Optional[str] = _BASIS,
    db: Session = Depends(get_db),
):
    return _pdf(_profit_loss(request, db, companies, start_date, end_date, basis), db)


@router.get("/combined-profit-loss/csv")
def combined_profit_loss_csv(
    request: Request,
    companies: Companies = None,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    basis: Optional[str] = _BASIS,
    db: Session = Depends(get_db),
):
    return _csv(
        _profit_loss(request, db, companies, start_date, end_date, basis), request
    )


@router.get("/combined-balance-sheet")
def combined_balance_sheet(
    request: Request,
    companies: Companies = None,
    as_of_date: date = Query(default=None),
    basis: Optional[str] = _BASIS,
    db: Session = Depends(get_db),
):
    """The Combined Balance Sheet: a column for each company, each one that
    company's own Balance Sheet on the same date and basis, and a Total
    column. Accounts line up by number and name. Amounts between the
    companies are not eliminated. Nothing is written to any company file.
    A company the signed-in person may not open refuses the request (403);
    a server that serves one company answers 409."""
    return _balance_sheet(request, db, companies, as_of_date, basis)


@router.get("/combined-balance-sheet/pdf")
def combined_balance_sheet_pdf(
    request: Request,
    companies: Companies = None,
    as_of_date: date = Query(default=None),
    basis: Optional[str] = _BASIS,
    db: Session = Depends(get_db),
):
    return _pdf(_balance_sheet(request, db, companies, as_of_date, basis), db)


@router.get("/combined-balance-sheet/csv")
def combined_balance_sheet_csv(
    request: Request,
    companies: Companies = None,
    as_of_date: date = Query(default=None),
    basis: Optional[str] = _BASIS,
    db: Session = Depends(get_db),
):
    return _csv(_balance_sheet(request, db, companies, as_of_date, basis), request)


def _pdf(data: dict, db: Session):
    """The shared report PDF, landscape, a column a company. The page is
    headed with the companies in it, not the one company in hand."""
    from fastapi.responses import Response

    from app.services.pdf_service import generate_report_pdf
    from app.services.settings_service import get_all_settings

    settings = dict(get_all_settings(db))
    settings["company_name"] = ", ".join(c["name"] for c in data["companies"])
    settings["company_logo_path"] = ""  # no one company's logo on it
    pdf_bytes = generate_report_pdf(
        combined_reports.sections(data), settings, landscape=True
    )
    name = combined_reports.file_name(data, "pdf")
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{name}"'},
    )


def _csv(data: dict, request: Request):
    from app.routes.csv import _csv_response

    return _csv_response(
        combined_reports.csv_text(data),
        combined_reports.file_name(data, "csv"),
        request,
    )
