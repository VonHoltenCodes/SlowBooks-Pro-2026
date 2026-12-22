# ============================================================================
# Union payroll, piece 4 (#1654): the labor rate sheet for change orders.
# The loaded hourly rate a general contractor asks a subcontractor for, by
# classification, at straight time, time and a half and double time, from a
# local's rate sheet and one of the company's burden setups. Shown, printed
# and saved as CSV; the setups saved, edited and one made the default.
# Payroll data, under /api/union: an administrator's, or a token granted
# payroll (app.main's role gate). No employee data is read.
# See app/services/union_labor_rate.py for how each line is figured.
# ============================================================================

from datetime import date as dt_date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models.union_payroll import (
    UnionLaborRateSetup,
    UnionLocal,
    UnionRateSheet,
)
from app.schemas.union_labor_rate import LaborRateSetupIn, LaborRateSetupUpdate
from app.services import union_labor_rate as ulr
from app.services import union_sheets
from app.services.terminology import said

router = APIRouter(prefix="/api/union/labor-rate", tags=["union payroll"])


def _problem(exc: Exception, status: int = 422):
    raise HTTPException(status_code=status, detail=str(exc)) from None


def _get_setup(db: Session, setup_id: int) -> UnionLaborRateSetup:
    s = db.get(UnionLaborRateSetup, setup_id)
    if not s:
        raise HTTPException(status_code=404, detail="Labor rate setup not found")
    return s


def _check_name_free(db: Session, name: str, ignore_id: Optional[int] = None):
    q = db.query(UnionLaborRateSetup).filter(UnionLaborRateSetup.name == name)
    if ignore_id is not None:
        q = q.filter(UnionLaborRateSetup.id != ignore_id)
    if q.first():
        raise HTTPException(
            status_code=409,
            detail=said("A labor rate setup named {} is already on file.", name),
        )


# --- the starting figures --------------------------------------------------
@router.get("/starting-figures")
def starting_figures(db: Session = Depends(get_db)):
    """The payroll tax percents a pay run uses (Social Security, Medicare,
    federal unemployment after the state credit, the state unemployment
    rate pay runs use) and the wage bases they stop at, offered as a new
    setup's starting figures."""
    return ulr.starting_figures(db)


# --- setups ----------------------------------------------------------------
@router.get("/setups")
def list_setups(db: Session = Depends(get_db)):
    """The saved setups, the default first."""
    rows = (
        db.query(UnionLaborRateSetup)
        .order_by(UnionLaborRateSetup.is_default.desc(), UnionLaborRateSetup.name)
        .all()
    )
    return [ulr.setup_json(s) for s in rows]


@router.post("/setups", status_code=201)
def create_setup(data: LaborRateSetupIn, db: Session = Depends(get_db)):
    """A new setup. The first one is the default; a tax percent left out
    starts from the starting figures."""
    _check_name_free(db, data.name)
    s = UnionLaborRateSetup(name=data.name)
    try:
        ulr.apply_setup(db, s, data.model_dump(), creating=True)
    except ulr.LaborRateProblem as exc:
        _problem(exc)
    db.add(s)
    db.flush()
    if (
        data.is_default
        or not db.query(UnionLaborRateSetup)
        .filter(UnionLaborRateSetup.id != s.id)
        .count()
    ):
        ulr.make_default(db, s)
    db.commit()
    db.refresh(s)
    return ulr.setup_json(s)


@router.get("/setups/{setup_id}")
def get_setup(setup_id: int, db: Session = Depends(get_db)):
    return ulr.setup_json(_get_setup(db, setup_id))


@router.put("/setups/{setup_id}")
def update_setup(
    setup_id: int, data: LaborRateSetupUpdate, db: Session = Depends(get_db)
):
    """Only what is sent changes. is_default=true makes it the default (the
    one default is moved, never cleared: make another the default instead)."""
    s = _get_setup(db, setup_id)
    raw = data.model_dump(exclude_unset=True)
    if raw.get("name") is not None:
        _check_name_free(db, raw["name"], s.id)
    make_it_default = raw.pop("is_default", None)
    try:
        ulr.apply_setup(db, s, raw)
    except ulr.LaborRateProblem as exc:
        db.rollback()
        _problem(exc)
    if make_it_default:
        ulr.make_default(db, s)
    db.commit()
    db.refresh(s)
    return ulr.setup_json(s)


@router.delete("/setups/{setup_id}")
def delete_setup(setup_id: int, db: Session = Depends(get_db)):
    """A setup removed; when it was the default, the first left by name
    becomes the default."""
    s = _get_setup(db, setup_id)
    db.delete(s)
    db.flush()
    ulr.after_delete(db)
    db.commit()
    return {"status": "deleted", "id": setup_id}


# --- the sheet -------------------------------------------------------------
def _sheet(db: Session, local_id: Optional[int], sheet_id: Optional[int]):
    if sheet_id is not None:
        s = (
            db.query(UnionRateSheet)
            .options(
                selectinload(UnionRateSheet.wages),
                selectinload(UnionRateSheet.fund_rates),
            )
            .filter(UnionRateSheet.id == sheet_id)
            .first()
        )
        if not s:
            raise HTTPException(status_code=404, detail="Rate sheet not found")
        if local_id is not None and s.local_id != local_id:
            raise HTTPException(
                status_code=422, detail="That rate sheet is another local's."
            )
        return s
    if local_id is None:
        raise HTTPException(
            status_code=422, detail="Choose a local, or one of its rate sheets."
        )
    local = db.get(UnionLocal, local_id)
    if not local:
        raise HTTPException(status_code=404, detail="Local not found")
    s = union_sheets.sheet_in_force(db, local_id, dt_date.today())
    if s is None:
        raise HTTPException(
            status_code=422,
            detail=said(
                "{} has no rate sheet in force today. Choose one of its sheets.",
                local.name,
            ),
        )
    return s


def _setup_for(db: Session, setup_id: Optional[int]) -> UnionLaborRateSetup:
    """The setup asked for, else the default; with none saved, the
    starting figures and nothing else (not saved)."""
    if setup_id is not None:
        return _get_setup(db, setup_id)
    s = ulr.default_setup(db)
    if s is not None:
        return s
    start = ulr.starting_figures(db)
    return UnionLaborRateSetup(
        name="Starting figures",
        ss_percent=ulr._d(start["ss_percent"]),
        medicare_percent=ulr._d(start["medicare_percent"]),
        futa_percent=ulr._d(start["futa_percent"]),
        suta_percent=ulr._d(start["suta_percent"]),
        wc_percent=0,
        wc_include_overtime_premium=False,
        gl_percent=0,
        gl_base="wages",
        overhead_percent=0,
        profit_percent=0,
        profit_base="subtotal",
    )


def _build(
    db: Session,
    local_id,
    sheet_id,
    setup_id,
    class_ids,
    prepared_for,
    project,
    local_words,
    trade_words,
):
    sheet = _sheet(db, local_id, sheet_id)
    setup = _setup_for(db, setup_id)
    try:
        report = ulr.build(
            db,
            sheet,
            setup,
            class_ids=class_ids,
            prepared_for=prepared_for,
            project=project,
            local_words=local_words,
            trade_words=trade_words,
        )
    except ulr.LaborRateProblem as exc:
        _problem(exc)
    return report, setup


def _remember(db: Session, setup: UnionLaborRateSetup, report: dict) -> None:
    if setup.id is not None:
        ulr.remember(setup, report)
        db.commit()


@router.get("")
def labor_rate_sheet(
    local_id: Optional[int] = None,
    sheet_id: Optional[int] = None,
    setup_id: Optional[int] = None,
    class_ids: list[int] = Query(default=[]),
    prepared_for: Optional[str] = Query(default=None, max_length=200),
    project: Optional[str] = Query(default=None, max_length=200),
    local_words: Optional[str] = Query(default=None, max_length=200),
    trade_words: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
):
    """The labor rate sheet: a block per classification with each line's
    three amounts and the total, and the monthly funds' notes. local_id
    (its sheet in force today) or sheet_id; setup_id (the default setup
    when left out; with none saved, the starting tax figures alone);
    class_ids, repeated (every active classification with a wage on the
    sheet when left out); prepared_for (the setup's when left out),
    project, local_words and trade_words (how the local and the trade
    print; the local's own when left out)."""
    report, _setup = _build(
        db,
        local_id,
        sheet_id,
        setup_id,
        class_ids,
        prepared_for,
        project,
        local_words,
        trade_words,
    )
    return ulr.as_json(report)


@router.get("/pdf")
def labor_rate_pdf(
    local_id: Optional[int] = None,
    sheet_id: Optional[int] = None,
    setup_id: Optional[int] = None,
    class_ids: list[int] = Query(default=[]),
    prepared_for: Optional[str] = Query(default=None, max_length=200),
    project: Optional[str] = Query(default=None, max_length=200),
    local_words: Optional[str] = Query(default=None, max_length=200),
    trade_words: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
):
    """The printed labor rate sheet; the setup remembers the rate sheet."""
    from app.services.pdf_service import render_pdf
    from app.services.request_utils import content_disposition, file_name

    report, setup = _build(
        db,
        local_id,
        sheet_id,
        setup_id,
        class_ids,
        prepared_for,
        project,
        local_words,
        trade_words,
    )
    pdf = render_pdf(ulr.render_html(db, report))
    _remember(db, setup, report)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": content_disposition(
                file_name(*ulr.file_stem(report)) + ".pdf"
            )
        },
    )


@router.get("/print", response_class=HTMLResponse)
def labor_rate_print(
    local_id: Optional[int] = None,
    sheet_id: Optional[int] = None,
    setup_id: Optional[int] = None,
    class_ids: list[int] = Query(default=[]),
    prepared_for: Optional[str] = Query(default=None, max_length=200),
    project: Optional[str] = Query(default=None, max_length=200),
    local_words: Optional[str] = Query(default=None, max_length=200),
    trade_words: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
):
    """The printed labor rate sheet as a page that opens the print dialog."""
    from app.routes._print import print_page

    return print_page(labor_rate_pdf)(
        local_id=local_id,
        sheet_id=sheet_id,
        setup_id=setup_id,
        class_ids=class_ids,
        prepared_for=prepared_for,
        project=project,
        local_words=local_words,
        trade_words=trade_words,
        db=db,
    )


@router.get("/csv")
def labor_rate_csv(
    request: Request,
    local_id: Optional[int] = None,
    sheet_id: Optional[int] = None,
    setup_id: Optional[int] = None,
    class_ids: list[int] = Query(default=[]),
    prepared_for: Optional[str] = Query(default=None, max_length=200),
    project: Optional[str] = Query(default=None, max_length=200),
    local_words: Optional[str] = Query(default=None, max_length=200),
    trade_words: Optional[str] = Query(default=None, max_length=200),
    db: Session = Depends(get_db),
):
    """A row per classification and line with the three amounts as plain
    numbers; the monthly funds after, with no hourly amounts."""
    from app.routes.csv import _csv_response
    from app.services.request_utils import file_name

    report, setup = _build(
        db,
        local_id,
        sheet_id,
        setup_id,
        class_ids,
        prepared_for,
        project,
        local_words,
        trade_words,
    )
    text = ulr.csv_text(report)
    _remember(db, setup, report)
    return _csv_response(text, file_name(*ulr.file_stem(report)) + ".csv", request)
