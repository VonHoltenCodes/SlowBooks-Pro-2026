# ============================================================================
# Multi-Company Routes — create and list company databases
# Feature 16: Company switching from UI
# ============================================================================

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session
from app.schemas.common import StrictModel
from typing import Optional

from app.database import get_db
from app.routes._roles import require_admin
from app.services.company_service import (
    create_company,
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


@router.post("", status_code=201)
def new_company(data: CompanyCreate, request: Request, db: Session = Depends(get_db)):
    _firm_admin_on_a_firms_install(request)
    result = create_company(
        db,
        data.name,
        data.database_name,
        data.description,
        company_type=data.company_type,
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
