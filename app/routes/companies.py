# ============================================================================
# Multi-Company Routes — create and list company databases
# Feature 16: Company switching from UI
# ============================================================================

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import Field
from sqlalchemy.orm import Session
from app.schemas.common import StrictModel
from typing import Optional

from app.database import get_db
from app.routes._roles import require_admin
from app.services import company_bulk, company_template
from app.services.company_service import (
    create_sample_company,
    list_companies,
)
from app.services.sandbox_company import create_sandbox_company, reset_sandbox_company

router = APIRouter(prefix="/api/companies", tags=["companies"])


class CompanyCreate(StrictModel):
    name: str
    # The form's "File name" (#1705): the database's name on a Postgres
    # server, where it is required; elsewhere the company file's name,
    # made from the company's name when left out.
    database_name: Optional[str] = None
    description: Optional[str] = None
    # business (the default) | nonprofit | construction
    company_type: Optional[str] = None
    # Start from (#1961): the `file` of a company of this install that the
    # person is an administrator of (GET /api/companies/templates lists
    # them). Its chart of accounts, items, classes, terms, document choices
    # and feature switches are copied; nothing entered in it is, and no
    # secret. The new company is of the template's type.
    template: Optional[str] = Field(None, max_length=80)
    # With a template, by choice (each off unless sent true): the
    # template's bank rules, without their vendors, customers and jobs (a
    # rule that would then do nothing is left out), and its memorized
    # journal entries, which arrive paused and set to remind (memorized
    # bills name a vendor and are left out). The answer's `summary` says
    # what came and what was left out. Either one without `template` is
    # refused.
    copy_bank_rules: bool = False
    copy_memorized_transactions: bool = False
    # The first month of the fiscal year, 1 to 12 (left out: January, or
    # the template's), and the legal entity, as Settings, Company names it.
    fiscal_year_start_month: Optional[int] = None
    entity_type: Optional[str] = Field(None, max_length=40)


@router.get("")
def get_companies(request: Request, db: Session = Depends(get_db)):
    companies = list_companies(db)
    if getattr(request.state, "token_principal", None):
        # A token was made in one company and works only there: it is told
        # of that company alone, never the names of the others this install
        # keeps.
        return [c for c in companies if c.get("is_current")]
    from app.routes import firm

    if firm.on():
        # a firm's install (#1961): the companies this person's rows grant,
        # never the firm's whole client list
        companies = firm.companies_for(request, companies)
    _add_logos(companies, db)
    return companies


def _add_logos(companies: list[dict], db: Session) -> None:
    """Each company's own logo on Company Files (2.32.0), as ``logo_url``,
    for a company that turned "Show the company logo in SlowBooks Pro" on;
    the key is absent for every other company, so the list reads as it did.
    The company in hand, and on a server serving several, each other company
    whose file is already open. Listing companies never opens, unlocks or
    upgrades a company file (as on origin/main, it reads only the list): a
    served company not open now shows no logo here, as the sign-in route
    would refuse it too; a desktop's other company files are not opened
    either (the company picker shows theirs)."""
    import app.database as db_module
    from app.database import use_company
    from app.services import company_logo, served_companies

    served = served_companies.enabled()
    for c in companies:
        filename = c.get("file") if served else None
        try:
            if c.get("is_current"):
                row = company_logo.shown_logo(db)
            elif (
                filename
                and served_companies.is_served(filename)
                and db_module.company_engine_is_open(filename)
            ):
                with use_company(filename):
                    other = db_module.SessionLocal()
                    try:
                        row = company_logo.shown_logo(other)
                    finally:
                        other.close()
            else:
                row = None
        except Exception:  # a company that cannot be opened now: no logo
            row = None
        if row is not None:
            c["logo_url"] = company_logo.public_url(row, filename)


def _firm_admin_on_a_firms_install(request: Request) -> None:
    """On an install with a firm profile (#1961) a company is added by a
    firm administrator: it starts with the firm's staff in it. Nothing is
    asked on any other install."""
    from app.routes import firm

    if firm.on():
        firm.require_firm_admin_here(request)


def _signed_in_name(request: Request) -> str | None:
    try:
        return request.session.get("username") or None
    except AssertionError:  # no SessionMiddleware (bare TestClient)
        return None


def _is_a_program(request: Request) -> bool:
    return getattr(request.state, "token_principal", None) is not None


def _firm_admin_there(session, filename: str) -> bool:
    """On an install with a firm profile, whether this session is a firm
    person's who is an administrator of that company now: the firm sign-in
    is still good in the directory, the company belongs to the firm, and
    their row there is active with the administrator's role. A firm person
    has no password in a company for the check below to go by."""
    import app.database as db_module
    from app.database import use_company
    from app.models.users import ROLE_ADMIN
    from app.routes import firm
    from app.services import firm_users, served_companies
    from app.services.auth import restore_under_way

    if not firm.on() or session.get(firm_users.SESSION_MUST_CHANGE_KEY):
        return False
    username = firm_users.identity(session)
    if username is None:
        return False
    if not served_companies.enabled() or not served_companies.is_served(filename):
        return False
    try:
        with use_company(filename):
            if restore_under_way():
                return False
            other = db_module.SessionLocal()
            try:
                user = firm_users.firm_row(other, username)
                return user is not None and user.role == ROLE_ADMIN
            finally:
                other.close()
    except Exception:  # a company that cannot be opened now is not offered
        return False


def _admin_there(request: Request, filename: str) -> bool:
    """Whether the person signed in is, right now, an administrator of
    another company this server serves (#1961).

    A user lives in a company file, so who someone is in another company is
    known one way only: this sign-in's password was found to open it (the
    same username and password are an active sign-in there, checked when
    they signed in), and nothing about that sign-in has changed there since
    (the fingerprint a switch checks, #358). Then the role that company
    gives them is read from its own user row. Anything less is no."""
    import app.database as db_module
    from app.database import use_company
    from app.models.users import ROLE_ADMIN
    from app.routes.auth import _fingerprint, _user_who_may_open
    from app.services import served_companies
    from app.services.auth import restore_mark, restore_under_way

    try:
        session = request.session
    except AssertionError:
        return False
    if session.get("authenticated") is not True:
        return False
    if session.get("must_change_password"):
        return False
    if _firm_admin_there(session, filename):
        return True
    username = session.get("username") or ""
    opens = session.get(served_companies.SESSION_OPENS_KEY) or []
    fingerprints = session.get(served_companies.SESSION_OPENS_FP_KEY) or {}
    if not username or filename not in opens or not fingerprints.get(filename):
        return False
    if not served_companies.enabled() or not served_companies.is_served(filename):
        return False
    try:
        with use_company(filename):
            if restore_under_way():
                return False
            other = db_module.SessionLocal()
            try:
                user = _user_who_may_open(other, username)
                return bool(
                    user is not None
                    and not getattr(user, "must_change_password", False)
                    and user.role == ROLE_ADMIN
                    and _fingerprint(user.password_hash, restore_mark(other))
                    == fingerprints[filename]
                )
            finally:
                other.close()
    except Exception:  # a company that cannot be opened now is not offered
        return False


def _read_from(request: Request, db: Session, company: dict, **chosen):
    """The template's setup, read from the company in hand or from another
    one this server serves. ``chosen`` are the person's choices of what
    comes besides (read_template's bank_rules and memorized)."""
    import app.database as db_module
    from app.database import use_company

    if company["current"]:
        return company_template.read_template(
            db, name=company["name"], file=company["file"], **chosen
        )
    with use_company(company["file"]):
        other = db_module.SessionLocal()
        try:
            return company_template.read_template(
                other, name=company["name"], file=company["file"], **chosen
            )
        finally:
            other.close()


def _usable_templates(request: Request, db: Session) -> list[dict]:
    """The companies this person may start a new company from: the one in
    hand (the request is an administrator's there), and on a server serving
    several, each other company they are an administrator of. Company files
    only; an API token gets none."""
    from app.services import company_service

    if not company_service._is_sqlite() or _is_a_program(request):
        return []
    current = company_service._current_company_file()
    out = []
    for company in company_service.manifest_list_companies():
        filename = company.get("file") or ""
        if not filename or company.get("missing") or company.get("note"):
            continue
        here = filename == current
        if here or _admin_there(request, filename):
            out.append({"file": filename, "name": company["name"], "current": here})
    return out


def _template_for(request: Request, db: Session, wanted: str, **chosen):
    """The snapshot of the template named by its file, or a refusal."""
    from app.services import company_service

    if not company_service._is_sqlite():
        raise HTTPException(status_code=400, detail=company_template.NOT_ON_DATABASES)
    require_admin(request)
    if _is_a_program(request):
        raise HTTPException(status_code=403, detail="Admin role required")
    listed = company_service.manifest_list_companies()
    if not any(c.get("file") == wanted for c in listed):
        raise HTTPException(status_code=400, detail=company_template.TEMPLATE_UNKNOWN)
    usable = {c["file"]: c for c in _usable_templates(request, db)}
    if wanted not in usable:
        raise HTTPException(status_code=403, detail=company_template.TEMPLATE_NOT_YOURS)
    try:
        return _read_from(request, db, usable[wanted], **chosen)
    except Exception:
        import logging

        logging.getLogger(__name__).exception("could not read template %s", wanted)
        raise HTTPException(
            status_code=400, detail=company_template.TEMPLATE_UNREADABLE
        ) from None


@router.post("", status_code=201)
def new_company(data: CompanyCreate, request: Request, db: Session = Depends(get_db)):
    _firm_admin_on_a_firms_install(request)
    template = None
    if data.template:
        template = _template_for(
            request,
            db,
            data.template,
            bank_rules=data.copy_bank_rules,
            memorized=data.copy_memorized_transactions,
        )
    elif data.copy_bank_rules or data.copy_memorized_transactions:
        raise HTTPException(
            status_code=400, detail=company_template.EXTRAS_NEED_A_TEMPLATE
        )
    result = company_template.make_company(
        db,
        data.name,
        data.database_name,
        data.description,
        company_type=data.company_type,
        template=template,
        fiscal_year_start_month=data.fiscal_year_start_month,
        entity_type=data.entity_type,
        username=_signed_in_name(request),
    )
    if not result.get("success"):
        raise HTTPException(
            status_code=400, detail=result.get("error", "Failed to create company")
        )
    return result


@router.post("/sample", status_code=201)
def new_sample_company(request: Request, db: Session = Depends(get_db)):
    """Try a sample company (#684): Henry Brown's Auto Body Shop from IRS
    Publication 583, in a company file of its own. An administrator's, like
    + New Company; the company this request works in is not touched."""
    require_admin(request)
    _firm_admin_on_a_firms_install(request)
    result = create_sample_company(db)
    if not result.get("success"):
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to create the sample company"),
        )
    return result


class SandboxCreate(StrictModel):
    # which sandbox (#1897): left out, the first one; "construction" is a
    # Construction company's, with jobs, pay applications and certified
    # payroll
    kind: Optional[str] = None


@router.post("/sandbox", status_code=201)
def new_sandbox_company(
    request: Request,
    data: Optional[SandboxCreate] = None,
    db: Session = Depends(get_db),
):
    """Make a developer sandbox (#1792): a made-up company with a closed 2026,
    in a company file of its own, for building a program against. An
    administrator's, like + New Company; the company this request works in is
    not touched. docs/sandbox.md has its cases and expected answers.

    `kind` chooses the sandbox (#1897): left out, the one above;
    "construction" makes a Construction company with two jobs. Each is a
    company of its own, and both can be kept at once."""
    require_admin(request)
    _firm_admin_on_a_firms_install(request)
    result = create_sandbox_company(db, data.kind if data else None)
    if not result.get("success"):
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to create the sandbox"),
        )
    return result


class SandboxReset(StrictModel):
    # `file` in GET /api/companies, or `database_name` on a PostgreSQL server
    company: str
    # The sandbox is reset as the kind it is, which its own books say. Named
    # here, the kind must be that one: a sandbox of another kind is refused.
    kind: Optional[str] = None


@router.post("/sandbox/reset")
def reset_sandbox(data: SandboxReset, request: Request, db: Session = Depends(get_db)):
    """Put a developer sandbox back to its starting state (#1792). Everything
    entered in it is gone, its sign-ins and API tokens included. A company
    that is not a sandbox is refused, and so is the one that is open."""
    require_admin(request)
    _firm_admin_on_a_firms_install(request)
    result = reset_sandbox_company(db, data.company, data.kind)
    if not result.get("success"):
        raise HTTPException(
            status_code=400,
            detail=result.get("error", "Failed to reset the sandbox"),
        )
    return result


# ---------------------------------------------------------------------------
# Companies from a template, and many from a spreadsheet (#1961, stage 3)
# ---------------------------------------------------------------------------


def _templates_with_setup(request: Request, db: Session) -> list[dict]:
    """The usable templates, each with its company type and calendar (read
    from the company itself). One that cannot be read now is left out."""
    out = []
    for company in _usable_templates(request, db):
        try:
            snap = _read_settings_of(request, db, company)
        except Exception:
            continue
        out.append({**company, **snap})
    return out


def _read_settings_of(request: Request, db: Session, company: dict) -> dict:
    import app.database as db_module
    from app.database import use_company
    from app.services.company_type import DEFAULT_COMPANY_TYPE, STORED_AS
    from app.services.settings_service import get_setting_raw

    def read(session):
        stored = (get_setting_raw(session, "company_type") or "").strip()
        return {
            "company_type": STORED_AS.get(stored, stored) or DEFAULT_COMPANY_TYPE,
            "fiscal_calendar": get_setting_raw(session, "fiscal_calendar") or "months",
        }

    if company["current"]:
        return read(db)
    with use_company(company["file"]):
        other = db_module.SessionLocal()
        try:
            return read(other)
        finally:
            other.close()


@router.get("/templates")
def list_templates(request: Request, db: Session = Depends(get_db)):
    """The companies the person signed in may start a new company from
    (#1961): `file` is what POST /api/companies takes as `template`. An
    administrator's, like + New Company. Empty where companies are kept as
    PostgreSQL databases, and for an API token."""
    require_admin(request)
    return _templates_with_setup(request, db)


def _bulk_allowed(request: Request) -> None:
    from app.services import company_service

    require_admin(request)
    if _is_a_program(request):
        raise HTTPException(status_code=403, detail="Admin role required")
    if not company_service._is_sqlite():
        raise HTTPException(status_code=400, detail=company_template.NOT_ON_DATABASES)
    # on a firm's install a company is added by a firm administrator
    _firm_admin_on_a_firms_install(request)


@router.get("/bulk/blank.csv")
def bulk_blank_csv(request: Request):
    """The blank sheet for New companies from a spreadsheet (#1961): the
    exact column headings and one made-up example row."""
    from app.routes.csv import _csv_response

    return _csv_response(
        company_bulk.blank_sheet_csv(), "new-companies-blank.csv", request
    )


@router.get("/bulk/blank.xlsx")
def bulk_blank_xlsx(request: Request):
    """The same blank sheet as an Excel workbook."""
    from app.routes.csv import _DESKTOP_HEADER, _XLSX_MEDIA_TYPE
    from app.services.request_utils import content_disposition

    disposition = "inline" if request.headers.get(_DESKTOP_HEADER) else "attachment"
    return Response(
        content=company_bulk.blank_sheet_xlsx(),
        media_type=_XLSX_MEDIA_TYPE,
        headers={
            "Content-Disposition": content_disposition(
                "new-companies-blank.xlsx", disposition
            )
        },
    )


@router.post("/bulk/preview")
async def bulk_preview(
    request: Request, file: UploadFile = File(...), db: Session = Depends(get_db)
):
    """Read a sheet of companies to make (#1961) and answer what each row
    was understood to say and every problem with it. Nothing is made: each
    row that is in order is then made with POST /api/companies, one at a
    time, after the person confirms. At most 500 companies a sheet."""
    from app.routes.csv import _read_tabular_upload
    from app.services import company_service
    from app.services.upload_limits import read_in_worker, read_limited

    _bulk_allowed(request)
    raw = await read_limited(file, label="Sheet")
    content = await read_in_worker(_read_tabular_upload, raw, file.filename)
    try:
        return company_bulk.read_sheet(
            content,
            usable=_templates_with_setup(request, db),
            listed=company_service.manifest_list_companies(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


class BulkReportRow(StrictModel):
    row: Optional[int] = None
    name: str = Field("", max_length=300)
    result: str = Field("", max_length=20)  # made | refused | skipped
    file: str = Field("", max_length=80)
    details: str = Field("", max_length=2000)


class BulkReport(StrictModel):
    rows: list[BulkReportRow] = Field(..., max_length=company_bulk.MAX_ROWS)


@router.post("/bulk/report")
def bulk_report(data: BulkReport, request: Request):
    """The report of a run of New companies from a spreadsheet, as a CSV
    file: what was made, what was refused and why. It writes what it is
    sent and reads nothing from the books."""
    from app.routes.csv import _csv_response

    _bulk_allowed(request)
    return _csv_response(
        company_bulk.report_csv([r.model_dump() for r in data.rows]),
        "new-companies-report.csv",
        request,
    )
