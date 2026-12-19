# ============================================================================
# Tax Report Routes — Schedule C generation, the entity returns (Form 1065 /
# 1120 / 1120-S, #488), the company's own tax lines (#1574) and the mappings
# from before them
# Feature 19: Generate Schedule C from P&L data
# ============================================================================

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.tax import TaxCategoryMapping
from app.models.accounts import Account
from app.schemas.tax import (
    TaxAccountPlacements,
    TaxLineCreate,
    TaxLineOrder,
    TaxLineUpdate,
    TaxMappingCreate,
    TaxMappingResponse,
    TaxReportWorksheet,
    TaxStartOver,
)
from app.services import tax_lines
from app.services.settings_service import entity_info, get_all_settings
from app.services.tax_export import (
    TAX_FORMS,
    export_schedule_c_csv,
    get_schedule_c_data,
    get_worksheet_data,
)

router = APIRouter(prefix="/api/tax", tags=["tax"])


def _require_schedule_c(db: Session) -> None:
    """Schedule C is a sole-proprietor form (#488). A company that files
    something else (a partnership, a corporation, or a nonprofit on Form 990)
    is refused with 409 and the one sentence the page shows, so it never
    exports a form it does not file. An unset entity type is left exactly as
    before: an empty return_form is the signal to pass through."""
    info = entity_info(get_all_settings(db))
    if info["return_form"] and not info["schedule_c"]:
        # A nonprofit's return follows the company type, not the entity type,
        # so point it at the right control.
        where = "company type" if info["nonprofit"] else "entity type"
        raise HTTPException(
            status_code=409,
            detail={
                "code": "not_schedule_c",
                "message": (
                    f"This company is {info['label']}; it files "
                    f"{info['return_form']}, not Schedule C. Change the "
                    f"{where} under Settings → Company if that is wrong."
                ),
            },
        )


@router.get("/schedule-c")
def schedule_c_report(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    _require_schedule_c(db)
    if not start_date:
        start_date = date(date.today().year, 1, 1)
    if not end_date:
        end_date = date(date.today().year, 12, 31)
    return get_schedule_c_data(db, start_date, end_date)


@router.get("/schedule-c/csv")
def schedule_c_csv(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    _require_schedule_c(db)
    if not start_date:
        start_date = date(date.today().year, 1, 1)
    if not end_date:
        end_date = date(date.today().year, 12, 31)
    data = get_schedule_c_data(db, start_date, end_date)
    csv_text = export_schedule_c_csv(data)
    from app.routes.csv import _csv_response

    return _csv_response(csv_text, f"schedule_c_{start_date}_{end_date}.csv")


def _entity_return(db: Session) -> str:
    """The worksheet the report draws: the one the company chose on the Tax
    Lines page (#1574), else the return its entity type files, when this
    report can draw it (#488 step 2): Form 1065, 1120 or 1120-S, or
    Schedule C. With no worksheet chosen, an unset entity type and a
    nonprofit (Form 990) are refused with 409 and the sentence the page
    shows."""
    chosen = tax_lines.chosen_worksheet(db)
    if chosen:
        return chosen
    info = entity_info(get_all_settings(db))
    form = info["return_form"]
    if form in TAX_FORMS:
        return tax_lines.FORM_WORKSHEET[form]
    if not form:
        message = (
            "Choose the company's entity type under Settings → Company "
            "first; the tax report follows the return it files."
        )
    else:
        message = (
            f"This company is {info['label']}; it files {form}, which this "
            "report does not draw. Set up tax lines of your own on the Tax "
            "Lines page to total the books by them."
        )
    raise HTTPException(
        status_code=409, detail={"code": "no_entity_return", "message": message}
    )


def _period(start_date, end_date):
    if not start_date:
        start_date = date(date.today().year, 1, 1)
    if not end_date:
        end_date = date(date.today().year, 12, 31)
    return start_date, end_date


@router.get("/return")
def entity_return_report(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    """The worksheet the company chose on the Tax Lines page (#1574), else
    page 1 of the return the entity type files (Form 1065, 1120 or 1120-S;
    Schedule C for the entities that file it), totalled by the company's
    tax lines the way the Schedule C report is."""
    worksheet = _entity_return(db)
    start_date, end_date = _period(start_date, end_date)
    return get_worksheet_data(db, worksheet, start_date, end_date)


@router.get("/return/csv")
def entity_return_csv(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    worksheet = _entity_return(db)
    start_date, end_date = _period(start_date, end_date)
    data = get_worksheet_data(db, worksheet, start_date, end_date)
    csv_text = export_schedule_c_csv(data)
    from app.routes.csv import _csv_response

    stem = data["form"].lower().replace(" ", "_").replace("-", "_")
    return _csv_response(csv_text, f"{stem}_{start_date}_{end_date}.csv")


@router.get("/mappings", response_model=list[TaxMappingResponse])
def list_mappings(db: Session = Depends(get_db)):
    mappings = db.query(TaxCategoryMapping).all()
    results = []
    for m in mappings:
        resp = TaxMappingResponse.model_validate(m)
        if m.account:
            resp.account_name = m.account.name
            resp.account_number = m.account.account_number
        results.append(resp)
    return results


@router.post("/mappings", response_model=TaxMappingResponse, status_code=201)
def create_mapping(data: TaxMappingCreate, db: Session = Depends(get_db)):
    existing = (
        db.query(TaxCategoryMapping)
        .filter(TaxCategoryMapping.account_id == data.account_id)
        .first()
    )
    if existing:
        existing.tax_line = data.tax_line
    else:
        existing = TaxCategoryMapping(
            account_id=data.account_id, tax_line=data.tax_line
        )
        db.add(existing)
    db.flush()
    # a worksheet the company has changed reads its own placements now; the
    # mapping reaches it the way a worksheet not yet changed reads it (#1574)
    tax_lines.place_from_mapping(db, data.account_id, data.tax_line)
    db.commit()
    db.refresh(existing)
    resp = TaxMappingResponse.model_validate(existing)
    acct = db.query(Account).filter(Account.id == existing.account_id).first()
    if acct:
        resp.account_name = acct.name
        resp.account_number = acct.account_number
    return resp


# ---------------------------------------------------------------------------
# The company's own tax lines (#1574). Reads answer the worksheet as saved,
# or as shipped when the company has not changed it, and write nothing; the
# first change saves it. Who can edit accounts can change these.
# ---------------------------------------------------------------------------


def _refused(err: tax_lines.TaxLineError) -> HTTPException:
    return HTTPException(status_code=err.status, detail=err.message)


@router.get("/worksheets")
def list_worksheets(db: Session = Depends(get_db)):
    """Every tax worksheet, and the one the Tax Reports page draws: the
    one chosen, else the entity type's return."""
    info = entity_info(get_all_settings(db))
    return tax_lines.overview(db, info["return_form"], info["label"])


@router.put("/report-worksheet")
def choose_report_worksheet(data: TaxReportWorksheet, db: Session = Depends(get_db)):
    """Choose the worksheet the Tax Reports page draws, or null to follow
    the entity type. Every worksheet keeps its lines and accounts."""
    try:
        tax_lines.choose_report(db, data.worksheet or None)
    except tax_lines.TaxLineError as err:
        raise _refused(err)
    db.commit()
    info = entity_info(get_all_settings(db))
    return tax_lines.overview(db, info["return_form"], info["label"])


@router.get("/worksheets/{worksheet}")
def get_worksheet(worksheet: str, db: Session = Depends(get_db)):
    """One worksheet: its lines with how many accounts are on each, and
    every income, cost of goods sold and expense account with its line,
    its default line and whether it was placed by hand."""
    try:
        return tax_lines.describe(db, worksheet)
    except tax_lines.TaxLineError as err:
        raise _refused(err)


@router.post("/worksheets/{worksheet}/lines", status_code=201)
def add_tax_line(worksheet: str, data: TaxLineCreate, db: Session = Depends(get_db)):
    """Add a line at the end of the worksheet."""
    try:
        key = tax_lines.add_line(db, worksheet, data.code, data.label, data.kind)
    except tax_lines.TaxLineError as err:
        raise _refused(err)
    db.commit()
    out = tax_lines.describe(db, worksheet)
    out["added"] = key
    return out


@router.put("/worksheets/{worksheet}/lines/{key}")
def update_tax_line(
    worksheet: str, key: str, data: TaxLineUpdate, db: Session = Depends(get_db)
):
    """Rename or renumber a line, or change the total it adds to. The
    accounts on it stay on it."""
    try:
        tax_lines.update_line(
            db, worksheet, key, code=data.code, label=data.label, kind=data.kind
        )
    except tax_lines.TaxLineError as err:
        raise _refused(err)
    db.commit()
    return tax_lines.describe(db, worksheet)


@router.delete("/worksheets/{worksheet}/lines/{key}")
def remove_tax_line(worksheet: str, key: str, db: Session = Depends(get_db)):
    """Remove a line no account is on; 409 naming the accounts otherwise."""
    try:
        tax_lines.remove_line(db, worksheet, key)
    except tax_lines.TaxLineError as err:
        raise _refused(err)
    db.commit()
    return tax_lines.describe(db, worksheet)


@router.put("/worksheets/{worksheet}/order")
def reorder_tax_lines(
    worksheet: str, data: TaxLineOrder, db: Session = Depends(get_db)
):
    """Put the lines in a new order: every key once."""
    try:
        tax_lines.reorder(db, worksheet, data.keys)
    except tax_lines.TaxLineError as err:
        raise _refused(err)
    db.commit()
    return tax_lines.describe(db, worksheet)


@router.put("/worksheets/{worksheet}/accounts")
def place_tax_accounts(
    worksheet: str, data: TaxAccountPlacements, db: Session = Depends(get_db)
):
    """Put accounts on lines: a line's key, null for no tax line, or
    use_default to go back to the default line. All or nothing."""
    try:
        tax_lines.place_accounts(db, worksheet, [a.model_dump() for a in data.accounts])
    except tax_lines.TaxLineError as err:
        raise _refused(err)
    db.commit()
    return tax_lines.describe(db, worksheet)


@router.post("/worksheets/{worksheet}/start-over")
def start_worksheet_over(
    worksheet: str, data: TaxStartOver, db: Session = Depends(get_db)
):
    """Replace the worksheet's lines with a starting set's. Without
    confirm, answers what would happen and changes nothing; with it, the
    lines are replaced and the accounts placed by hand go back to their
    default line. Other worksheets are never touched."""
    try:
        plan = tax_lines.start_over_plan(db, worksheet, data.starting_set)
        if not data.confirm:
            return {**plan, "done": False}
        tax_lines.start_over(db, worksheet, data.starting_set)
    except tax_lines.TaxLineError as err:
        raise _refused(err)
    db.commit()
    return {**plan, "done": True, "sheet": tax_lines.describe(db, worksheet)}
