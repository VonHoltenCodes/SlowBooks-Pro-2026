# ============================================================================
# Employees — CRUD, direct-deposit bank accounts, year-to-date totals,
# self-service portal access, and the per-employee HR document vault.
# ============================================================================

import re
import secrets
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    UploadFile,
    File,
    Form,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from typing import Literal

from app.schemas.common import StrictModel

from app.services.terminology import said
from app.database import get_db
from app.routes._helpers import reject_null_updates
from app.models.attachments import Attachment
from app.models.bank_accounts import (
    EmployeeBankAccount,
    BankAccountKind,
    DepositType,
)
from app.models.payroll import Employee
from app.routes._roles import is_admin, may_run_payroll, require_admin
from app.routes.attachments import (
    _sanitize_filename,
    ALLOWED_EXTENSIONS,
    ALLOWED_MIME_TYPES,
)
from app.routes.payroll import employee_ytd
from app.schemas.hr import EmployeeDocumentResponse
from app.schemas.payroll import (
    EmployeeCreate,
    EmployeeUpdate,
    EmployeeResponse,
    BankAccountCreate,
    BankAccountUpdate,
    BankAccountResponse,
    YTDResponse,
)
from app.services import employee_number, employee_ssn, file_store, stub_password
from app.services.encryption import encrypt
from app.services.nacha_export import (
    next_split_priority,
    validate_deposit_split,
    validate_routing_number,
)
from app.services.local_tax import LocalTaxProblem
from app.services.local_tax import check_employee as check_local_tax_fields
from app.services.onboarding import seed_onboarding_tasks
from app.services.state_tax import is_supported as state_is_supported
from app.services.upload_limits import read_limited

# Portal tokens get a 1-year hard expiry on top of the 90-day idle window
# enforced in app/routes/portal.py. Hard expiry forces periodic re-issuance
# even for an employee who logs in regularly.
_PORTAL_TOKEN_LIFETIME = timedelta(days=365)


def _mint_portal_token(emp: Employee) -> None:
    """Assign a fresh portal token plus its idle and hard expiry timestamps.
    The token is kept as a digest and an encrypted copy, never as issued
    (see Employee.portal_token)."""
    now = datetime.now(timezone.utc)
    emp.portal_token = secrets.token_urlsafe(24)
    emp.portal_token_last_used = now
    emp.portal_token_expires_at = now + _PORTAL_TOKEN_LIFETIME


def _iso_utc(dt: datetime | None) -> str | None:
    """Serialize a (possibly naive) timestamp as an ISO-8601 UTC string. SQLite
    drops tzinfo on round-trip; we restore it so API consumers don't have to
    guess what timezone the stored datetime is in."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


router = APIRouter(prefix="/api/employees", tags=["employees"])


# What a non-admin sees of a staff record: the directory entry. Time
# entries and job costing need names, activity and the work state; pay,
# tax elections, home address and the SSN tail are HR's (GHSA-pwj7-6qq3-h4fj).
_EMPLOYEE_PRIVATE_DEFAULTS = {
    "ssn_last_four": None,
    "has_full_ssn": False,
    "stub_password_mode": "default",
    "has_stub_password": False,
    "pay_rate": 0,
    "cost_rate": None,
    "burden_pct": None,
    "filing_status": "",
    "multiple_jobs": False,
    "dependents_amount": 0,
    "other_income_annual": 0,
    "deductions_annual": 0,
    "extra_withholding": 0,
    "address1": None,
    "address2": None,
    "city": None,
    "state": None,
    "zip": None,
    "residence_state": None,
    "wc_class_code": None,
    "state_allowances": 0,
    "state_extra_withholding": 0,
    "state_rate_override": None,
    "local_tax_rate": None,
    "resident_tax_jurisdiction_id": None,
    "work_tax_jurisdiction_id": None,
    "lst_exempt": False,
    "lst_exempt_reason": None,
    "scorp_shareholder": False,
    # the union classification says the wage (#1654)
    "union_local_id": None,
    "union_classification_id": None,
    "union_member_number": None,
}


def _employee_view(emp: Employee, request: Request) -> dict:
    out = EmployeeResponse.model_validate(emp).model_dump()
    if not may_run_payroll(request):
        out.update(_EMPLOYEE_PRIVATE_DEFAULTS)
    return out


@router.get("", response_model=list[EmployeeResponse])
def list_employees(
    request: Request,
    active_only: bool = False,
    inactive_only: bool = False,
    db: Session = Depends(get_db),
):
    q = db.query(Employee)
    if active_only:
        q = q.filter(Employee.is_active == True)  # noqa: E712
    if inactive_only:  # the list page's Inactive view (#210)
        q = q.filter(Employee.is_active == False)  # noqa: E712
    rows = q.order_by(Employee.last_name, Employee.first_name).all()
    return [_employee_view(e, request) for e in rows]


@router.get("/{emp_id}", response_model=EmployeeResponse)
def get_employee(request: Request, emp_id: int, db: Session = Depends(get_db)):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    return _employee_view(emp, request)


# US territories: real work locations with no engine of their own (no state
# income tax is withheld there), unlike a typo.
_TERRITORIES = {"PR", "GU", "VI", "AS", "MP"}


def _take_full_ssn(request: Request, fields: dict):
    """Pull the full Social Security number (#1654) out of a create or
    update body: absent, or the value to save ("" or None clears it).

    Saving or clearing it is an administrator's, signed in. An API token
    never writes it, whatever its grants, the way no token reaches an
    employee's bank accounts; nor does a Bookkeeper's sign-in with Can run
    payroll (#2010), which reaches what such a token reaches. The value is
    checked here and never repeated in a refusal."""
    if "ssn" not in fields:
        return _ABSENT
    raw = fields.pop("ssn")
    if getattr(getattr(request, "state", None), "token_principal", None):
        raise HTTPException(status_code=403, detail=_TOKEN_SSN_REFUSAL)
    if not is_admin(request):
        raise HTTPException(status_code=403, detail=_FULL_SSN_ADMIN_ONLY)
    if raw is not None and not isinstance(raw, str):
        raise HTTPException(status_code=400, detail=employee_ssn.INVALID_MESSAGE)
    if raw and raw.strip():
        try:
            digits = employee_ssn.normalize(raw)
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        last = (fields.get("ssn_last_four") or "").strip()
        if "ssn_last_four" in fields and last and last != digits[-4:]:
            raise HTTPException(
                status_code=400,
                detail=(
                    "The last four don't match the full Social Security "
                    "number. Enter one or the other; the last four are taken "
                    "from the full number."
                ),
            )
        fields.pop("ssn_last_four", None)
        return digits
    return None


def _guard_last_four(fields: dict, emp: Employee | None, full) -> None:
    """A new last four on a record holding a full number would leave the
    two out of step: refused, unless the same request replaces or clears
    the full number."""
    if emp is None or not emp.ssn_enc or full is not _ABSENT:
        return
    if "ssn_last_four" not in fields:
        return
    last = (fields["ssn_last_four"] or "").strip() or None
    if last != emp.ssn_last_four:
        raise HTTPException(
            status_code=400,
            detail=(
                "This employee has a full Social Security number on file. "
                "Enter the new full number, or clear it, to change the last four."
            ),
        )


def _take_stub_password(request: Request, fields: dict):
    """Pull the pay stub password rule and password (#1950) out of a create
    or update body: (mode or None, password, whether a password was sent).

    Both are an administrator's, signed in. An API token sets neither,
    whatever its grants: a token that could switch an employee back to the
    usual rule, or set a password it knows, could open that employee's
    emailed stubs. The value is checked by app.services.stub_password and
    never repeated in a refusal."""
    sent_mode = "stub_password_mode" in fields
    sent_password = "stub_password" in fields
    mode = fields.pop("stub_password_mode", None)
    password = fields.pop("stub_password", None)
    if not (sent_mode or sent_password):
        return None, None, False
    if mode is None and not password:
        return None, None, False  # nothing to change
    if getattr(getattr(request, "state", None), "token_principal", None):
        raise HTTPException(status_code=403, detail=_TOKEN_STUB_PASSWORD_REFUSAL)
    if not is_admin(request):
        raise HTTPException(status_code=403, detail="Admin role required")
    if mode is not None and mode not in stub_password.MODES:
        raise HTTPException(status_code=400, detail=stub_password.MODE_INVALID)
    return mode, password, sent_password


def _apply_stub_password(emp: Employee, taken) -> None:
    mode, password, given = taken
    if mode is None and not given:
        return
    try:
        stub_password.apply(emp, mode, password, password_given=given)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


_TOKEN_STUB_PASSWORD_REFUSAL = (
    "An API token cannot set an employee's pay stub password or its rule: "
    "that is done by an administrator signed in to SlowBooks Pro."
)

# no "ssn" in the body: leave the stored full number as it is
_ABSENT = object()
_FULL_SSN_ADMIN_ONLY = (
    "The full Social Security number is an administrator's to enter or "
    "clear. Enter the last four, and ask an administrator to add the rest."
)
_TOKEN_SSN_REFUSAL = (
    "An API token cannot save or clear a full Social Security number: it is "
    "entered by an administrator signed in to SlowBooks Pro. Send the last "
    "four in ssn_last_four instead."
)


def _clean_employee_fields(fields: dict) -> dict:
    """Refuse, in words, the values payroll cannot use, and tidy the rest.

    SSN last 4 "abcd", a pay rate of -5 and a work state of "Illinois" were
    all saved (2.17.3, skytech W-L4). The work state is how payroll picks
    the withholding engine; a name instead of a code matched none and no
    state income tax was withheld. Blanks from the form mean "none"."""
    if "ssn_last_four" in fields:
        ssn = (fields["ssn_last_four"] or "").strip()
        if ssn and not re.fullmatch(r"\d{4}", ssn):
            raise HTTPException(
                status_code=400,
                detail=(
                    "SSN last 4 must be four digits: the last four of the "
                    "employee's Social Security number, like 1234."
                ),
            )
        fields["ssn_last_four"] = ssn or None
    if "employee_number" in fields:
        # the company's own number (2.33.1): letters, digits, dashes; never
        # a Social Security number; blank is none
        try:
            fields["employee_number"] = employee_number.normalize(
                fields["employee_number"]
            )
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
    if "union_member_number" in fields:
        # the member's union number (#1654): text, blank is none
        fields["union_member_number"] = (
            fields["union_member_number"] or ""
        ).strip() or None
    if fields.get("pay_rate") is not None and fields["pay_rate"] < 0:
        raise HTTPException(
            status_code=400,
            detail=(
                "Pay rate can't be negative. Enter the hourly rate, or the "
                "yearly salary for a salaried employee."
            ),
        )
    for key, label in (
        ("work_state", "Work state"),
        ("residence_state", "Residence state"),
    ):
        if key not in fields:
            continue
        code = (fields[key] or "").strip().upper()
        if code and not (state_is_supported(code) or code in _TERRITORIES):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"{label} must be a two-letter state code, like IL. "
                    f'"{fields[key]}" is not one.'
                ),
            )
        fields[key] = code or None
    return fields


def _check_number_free(db: Session, fields: dict, emp: Employee = None) -> None:
    """An employee number (2.33.1) belongs to one employee, any case."""
    number = fields.get("employee_number")
    if not number:
        return
    other = employee_number.taken_by(db, number, emp.id if emp is not None else None)
    if other is not None:
        raise HTTPException(
            status_code=409, detail=employee_number.taken_message(number, other)
        )


def _refuse_if_number_taken(db: Session, fields: dict) -> None:
    """After the database refused a write: two saves of one number at the
    same moment both pass the check above, and the unique index refuses the
    second. Say so in the same words; any other refusal is not ours."""
    db.rollback()
    number = fields.get("employee_number")
    other = employee_number.find(db, number) if number else None
    if other is not None:
        raise HTTPException(
            status_code=409, detail=employee_number.taken_message(number, other)
        )


def _commit_employee(db: Session, fields: dict) -> None:
    try:
        db.commit()
    except IntegrityError:
        _refuse_if_number_taken(db, fields)
        raise


def _check_local_tax(db: Session, fields: dict, emp: Employee = None) -> None:
    """The local tax jurisdictions and exemption (#1691)."""
    try:
        check_local_tax_fields(db, fields, emp)
    except LocalTaxProblem as e:
        raise HTTPException(status_code=422, detail=str(e))


def _check_union_home(db: Session, fields: dict, emp: Employee = None) -> None:
    """The home local and classification (#1654) are on file and agree: a
    classification belongs to one local. A classification sent without a
    local takes its own local."""
    from app.models.union_payroll import UnionClassification, UnionLocal

    if "union_local_id" not in fields and "union_classification_id" not in fields:
        return
    local_id = fields.get(
        "union_local_id", emp.union_local_id if emp is not None else None
    )
    class_id = fields.get(
        "union_classification_id",
        emp.union_classification_id if emp is not None else None,
    )
    if local_id is not None and not db.get(UnionLocal, local_id):
        raise HTTPException(
            status_code=422, detail="The home local chosen is not on file."
        )
    if class_id is None:
        _not_a_determination(db, local_id)
        return
    c = db.get(UnionClassification, class_id)
    if c is None:
        raise HTTPException(
            status_code=422, detail="The union classification chosen is not on file."
        )
    _not_a_determination(db, local_id if local_id is not None else c.local_id)
    if local_id is None:
        fields["union_local_id"] = c.local_id
    elif c.local_id != local_id:
        raise HTTPException(
            status_code=422,
            detail=said(
                "{} is a classification of another local. Choose one of the "
                "home local's classifications, or change the home local.",
                c.name,
            ),
        )


def _not_a_determination(db: Session, local_id) -> None:
    """A wage determination (#1654, piece 5) is no one's home local: an
    employee with none is paid at least its wage on the jobs it governs."""
    from app.models.union_payroll import UnionLocal

    local = db.get(UnionLocal, local_id) if local_id is not None else None
    if local is not None and local.kind == "prevailing_wage":
        raise HTTPException(
            status_code=422,
            detail=said(
                "{} is a wage determination, not a union local, so it can't be "
                "a home local. Leave the home local empty: on a job the "
                "determination governs the pay run pays at least its wage.",
                local.name,
            ),
        )


@router.post("", response_model=EmployeeResponse, status_code=201)
def create_employee(
    request: Request, data: EmployeeCreate, db: Session = Depends(get_db)
):
    fields = data.model_dump(exclude={"ssn", "stub_password_mode", "stub_password"})
    for name in ("ssn", "stub_password_mode", "stub_password"):
        if name in data.model_fields_set:
            fields[name] = getattr(data, name)
    full = _take_full_ssn(request, fields)
    stub_rule = _take_stub_password(request, fields)
    fields = _clean_employee_fields(fields)
    _check_number_free(db, fields)
    _check_union_home(db, fields)
    _check_local_tax(db, fields)
    emp = Employee(**fields)
    if full is not _ABSENT:
        employee_ssn.store(emp, full)
    _apply_stub_password(emp, stub_rule)
    # Every new hire gets a self-service portal token and an onboarding checklist.
    _mint_portal_token(emp)
    db.add(emp)
    try:
        db.flush()
    except IntegrityError:
        _refuse_if_number_taken(db, fields)
        raise
    seed_onboarding_tasks(db, emp.id)
    _commit_employee(db, fields)
    db.refresh(emp)
    return emp


@router.put("/{emp_id}", response_model=EmployeeResponse)
def update_employee(
    request: Request, emp_id: int, data: EmployeeUpdate, db: Session = Depends(get_db)
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    update_data = data.model_dump(exclude_unset=True)
    stub_rule = _take_stub_password(request, update_data)
    update_data = reject_null_updates(Employee, update_data)
    full = _take_full_ssn(request, update_data)
    _guard_last_four(update_data, emp, full)
    _check_union_home(db, update_data, emp)
    _check_local_tax(db, update_data, emp)
    update_data = _clean_employee_fields(update_data)
    _check_number_free(db, update_data, emp)
    for key, val in update_data.items():
        setattr(emp, key, val)
    if full is not _ABSENT:
        employee_ssn.store(emp, full)
    _apply_stub_password(emp, stub_rule)
    _commit_employee(db, update_data)
    db.refresh(emp)
    return emp


# --- The full Social Security number (#1654) --------------------------------
class SsnRevealRequest(StrictModel):
    # why it is read: shown on the screen, printed, or written to a file
    purpose: Literal["view", "print", "export"] = "view"


@router.post("/{emp_id}/ssn")
def reveal_full_ssn(
    request: Request,
    emp_id: int,
    data: SsnRevealRequest,
    db: Session = Depends(get_db),
):
    """The employee's full Social Security number, for an administrator
    signed in (the employee form's Show button). Every call writes an audit
    row naming who, which employee and the purpose, never the number.

    The role gate in app.main already refuses every other role and every
    API token on this path (it is one of the employee's HR parts, like the
    bank accounts); the check here says so again, so the rule holds if the
    gate's list ever changes. ``ssn`` is null with ``note`` when only the
    last four are on file."""
    if getattr(getattr(request, "state", None), "token_principal", None):
        raise HTTPException(status_code=403, detail=_TOKEN_REVEAL_REFUSAL)
    require_admin(request)
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    try:
        number = employee_ssn.full_ssn_for_document(
            db, emp, data.purpose, db.info.get("acting_username")
        )
    except employee_ssn.SsnUnreadable as e:
        raise HTTPException(status_code=409, detail=str(e))
    db.commit()
    answer = {
        "employee_id": emp.id,
        "ssn": number,
        "ssn_last_four": emp.ssn_last_four,
        "has_full_ssn": emp.has_full_ssn,
    }
    if number is None:
        answer["note"] = (
            "Only the last four of this employee's Social Security number "
            "are on file."
        )
    return answer


_TOKEN_REVEAL_REFUSAL = (
    "An API token cannot read a full Social Security number: it is shown to "
    "an administrator signed in to SlowBooks Pro."
)


# --- Self-service portal access -------------------------------------------
def _portal_url(request: Request, token: str) -> str:
    """Absolute portal link. The employee opens this in THEIR browser (or
    their phone), so it must carry the host the server is reachable on —
    127.0.0.1 on a desktop install, the LAN address on Server Edition, the
    public name behind a reverse proxy (X-Forwarded-* is honoured through
    request.base_url when the proxy is trusted)."""
    return f"{str(request.base_url).rstrip('/')}/portal/{token}"


@router.get("/{emp_id}/portal-token")
def get_portal_token(request: Request, emp_id: int, db: Session = Depends(get_db)):
    """The employee's self-service portal link as it stands. A read: it
    never mints one (#659; it used to, so a read-only role or an agent's
    read tool could make an employee's login). POST on this path makes or
    rotates the link. ``portal_token`` is null with ``note`` saying why:
    none yet, or a copy this install's payroll key cannot open."""
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    token = emp.portal_token if emp.portal_token_hash else None
    answer = {
        "employee_id": emp.id,
        "portal_token": token,
        "portal_url": _portal_url(request, token) if token else None,
        "expires_at": _iso_utc(emp.portal_token_expires_at),
        "last_used_at": _iso_utc(emp.portal_token_last_used),
        # Said outright, so the page never guesses from expires_at (a link
        # from before that column existed has none, and still works).
        "has_link": bool(emp.portal_token_hash),
    }
    if not emp.portal_token_hash:
        answer["note"] = "This employee has no portal link yet. Make Link makes one."
    elif not token:
        # A link whose encrypted copy this install's payroll key can't open:
        # it still works, and the next time the employee uses it the copy is
        # kept again (routes/portal.py). Never re-minted here: that would
        # break the link the employee has.
        answer["note"] = (
            "This link can't be shown here: it was saved under a payroll key "
            "this install no longer has. The employee's link still works; "
            "Rotate Token makes a new one to send."
        )
    return answer


@router.get("/{emp_id}/everify")
def get_everify(emp_id: int, db: Session = Depends(get_db)):
    """Return the employee's E-Verify case record."""
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    return {
        "employee_id": emp.id,
        "case_number": emp.everify_case_number,
        "status": emp.everify_status or "not_submitted",
        "submitted_at": _iso_utc(emp.everify_submitted_at),
        "closed_at": _iso_utc(emp.everify_closed_at),
        "notes": emp.everify_notes,
    }


_EVERIFY_STATUSES = {
    "not_submitted",
    "pending",
    "photo_match_required",
    "tnc",
    "employment_authorized",
    "final_non_confirmation",
    "case_closed",
}


@router.put("/{emp_id}/everify")
def update_everify(
    emp_id: int,
    data: dict,
    db: Session = Depends(get_db),
):
    """Record / update an E-Verify case for the employee.

    Pure record-keeping — the actual case is submitted through the
    federal E-Verify portal (or a vendor like Equifax). This endpoint
    just stores what the operator entered there alongside the employee
    so DHS inspections find it in one place.
    """
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    status = (data.get("status") or "").strip().lower() or None
    if status and status not in _EVERIFY_STATUSES:
        raise HTTPException(
            status_code=400,
            detail=f"status must be one of {sorted(_EVERIFY_STATUSES)}",
        )

    if "case_number" in data:
        emp.everify_case_number = (data.get("case_number") or "").strip() or None
    if status is not None:
        # Auto-stamp lifecycle timestamps the first time we see each one.
        if status != "not_submitted" and emp.everify_submitted_at is None:
            emp.everify_submitted_at = datetime.now(timezone.utc)
        if status in ("employment_authorized", "final_non_confirmation", "case_closed"):
            if emp.everify_closed_at is None:
                emp.everify_closed_at = datetime.now(timezone.utc)
        emp.everify_status = status
    if "notes" in data:
        emp.everify_notes = (data.get("notes") or "").strip() or None

    db.commit()
    db.refresh(emp)
    return {
        "employee_id": emp.id,
        "case_number": emp.everify_case_number,
        "status": emp.everify_status or "not_submitted",
        "submitted_at": _iso_utc(emp.everify_submitted_at),
        "closed_at": _iso_utc(emp.everify_closed_at),
        "notes": emp.everify_notes,
    }


@router.get("/{emp_id}/portal-access")
def list_portal_access(
    emp_id: int,
    limit: int = Query(default=20, ge=1, le=200),
    db: Session = Depends(get_db),
):
    """Recent portal_accesses rows for one employee. Powers the admin
    "who hit my portal page when?" view in the Employee Details modal."""
    from app.models.portal_access import PortalAccess

    if not db.query(Employee).filter(Employee.id == emp_id).first():
        raise HTTPException(status_code=404, detail="Employee not found")
    rows = (
        db.query(PortalAccess)
        .filter(PortalAccess.employee_id == emp_id)
        .order_by(PortalAccess.id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "created_at": _iso_utc(r.created_at),
            "ip": r.ip,
            "user_agent": r.user_agent,
            "path": r.path,
            "success": r.success,
        }
        for r in rows
    ]


@router.post("/{emp_id}/portal-token")
def regenerate_portal_token(
    request: Request, emp_id: int, db: Session = Depends(get_db)
):
    """Make the portal link, or rotate it (the previous self-service link
    stops working). The one way a link is made (#659)."""
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    _mint_portal_token(emp)
    db.commit()
    return {
        "employee_id": emp.id,
        "portal_token": emp.portal_token,
        "portal_url": _portal_url(request, emp.portal_token),
        "expires_at": _iso_utc(emp.portal_token_expires_at),
    }


# --- Year-to-date ----------------------------------------------------------
@router.get("/{emp_id}/ytd", response_model=YTDResponse)
def get_employee_ytd(
    emp_id: int, year: int = Query(default=None), db: Session = Depends(get_db)
):
    """Year-to-date payroll totals for an employee (exposes the Bug 1 fix)."""
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    year = year or date.today().year
    totals = employee_ytd(db, emp_id, year)
    return YTDResponse(
        employee_id=emp_id,
        year=year,
        gross=float(totals["gross"]),
        federal=float(totals["federal"]),
        state=float(totals["state"]),
        state_other=float(totals["state_other"]),
        local_income_tax=float(totals["local_income_tax"]),
        local_services_tax=float(totals["local_services_tax"]),
        ss=float(totals["ss"]),
        medicare=float(totals["medicare"]),
        pretax_deductions=float(totals["pretax_deductions"]),
        net=float(totals["net"]),
    )


# --- Direct-deposit bank accounts ------------------------------------------
@router.get("/{emp_id}/bank-accounts", response_model=list[BankAccountResponse])
def list_bank_accounts(emp_id: int, db: Session = Depends(get_db)):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    rows = (
        db.query(EmployeeBankAccount)
        .filter(EmployeeBankAccount.employee_id == emp_id)
        .all()
    )
    return sorted(
        rows,
        key=lambda a: (
            not a.is_active,
            a.deposit_type == DepositType.REMAINDER,
            a.priority or 0,
            a.id,
        ),
    )


@router.post(
    "/{emp_id}/bank-accounts", response_model=BankAccountResponse, status_code=201
)
def add_bank_account(
    emp_id: int, data: BankAccountCreate, db: Session = Depends(get_db)
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    try:
        kind = BankAccountKind(data.account_kind)
        deposit = DepositType(data.deposit_type)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=said("Invalid value: {}", e))

    routing = (data.routing_number or "").strip()
    account = (data.account_number or "").strip()
    # ABA checksum, not just 9-digits — same validation the portal and the
    # NACHA exporter use, so a typo'd routing number is caught at entry.
    if not validate_routing_number(routing):
        raise HTTPException(status_code=400, detail="Invalid routing number")
    if not account.isdigit():
        raise HTTPException(status_code=400, detail="Account number must be numeric")

    val, split_err = validate_deposit_split(db, emp_id, deposit, data.deposit_value)
    if split_err:
        raise HTTPException(status_code=400, detail=split_err)
    prio = (
        int(data.priority)
        if data.priority
        else (
            0
            if deposit in (DepositType.FULL, DepositType.REMAINDER)
            else next_split_priority(db, emp_id)
        )
    )

    ba = EmployeeBankAccount(
        employee_id=emp_id,
        nickname=(data.nickname or "").strip() or None,
        account_kind=kind,
        routing_number_enc=encrypt(routing),
        account_number_enc=encrypt(account),
        account_last_four=account[-4:],
        deposit_type=deposit,
        deposit_value=val,
        priority=prio,
    )
    db.add(ba)
    db.commit()
    db.refresh(ba)
    return ba


@router.put("/{emp_id}/bank-accounts/{ba_id}", response_model=BankAccountResponse)
def update_bank_account(
    emp_id: int, ba_id: int, data: BankAccountUpdate, db: Session = Depends(get_db)
):
    ba = (
        db.query(EmployeeBankAccount)
        .filter(
            EmployeeBankAccount.id == ba_id,
            EmployeeBankAccount.employee_id == emp_id,
        )
        .first()
    )
    if not ba:
        raise HTTPException(status_code=404, detail="Bank account not found")
    try:
        new_dtype = (
            DepositType(data.deposit_type)
            if data.deposit_type is not None
            else ba.deposit_type
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid value: {e}")

    raw_val = data.deposit_value if data.deposit_value is not None else ba.deposit_value
    new_active = (
        bool(data.is_active) if data.is_active is not None else bool(ba.is_active)
    )
    val, split_err = validate_deposit_split(
        db,
        emp_id,
        new_dtype,
        raw_val,
        exclude_account_id=ba.id,
        is_active=new_active,
    )
    if split_err:
        raise HTTPException(status_code=400, detail=split_err)

    if "nickname" in data.model_fields_set:
        ba.nickname = (data.nickname or "").strip() or None
    ba.deposit_type = new_dtype
    ba.deposit_value = val
    ba.is_active = new_active
    if data.priority is not None:
        ba.priority = int(data.priority)
    elif new_dtype in (DepositType.FULL, DepositType.REMAINDER):
        ba.priority = 0
    elif not ba.priority:
        ba.priority = next_split_priority(db, emp_id)

    db.commit()
    db.refresh(ba)
    return ba


@router.delete("/{emp_id}/bank-accounts/{ba_id}")
def remove_bank_account(emp_id: int, ba_id: int, db: Session = Depends(get_db)):
    ba = (
        db.query(EmployeeBankAccount)
        .filter(
            EmployeeBankAccount.id == ba_id, EmployeeBankAccount.employee_id == emp_id
        )
        .first()
    )
    if not ba:
        raise HTTPException(status_code=404, detail="Bank account not found")
    db.delete(ba)
    db.commit()
    return {"status": "deleted", "id": ba_id}


# --- HR document vault -----------------------------------------------------
# Each document's bytes are kept in the company's own database. They used to
# be written to uploads/attachments/employee/<employee id>/<name> in a folder
# every company on a desktop install shared: company B's employee #1 W-4.pdf
# replaced company A's employee #1 W-4.pdf, an updated W-4.pdf replaced the
# original within one company, and deleting a document left the file (with
# its SSN) on disk (2.18.0 gate, skytech).


def _employee_document(db: Session, emp_id: int, doc_id: int) -> Attachment:
    doc = (
        db.query(Attachment)
        .filter(Attachment.id == doc_id, Attachment.employee_id == emp_id)
        .first()
    )
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    return doc


@router.get("/{emp_id}/documents", response_model=list[EmployeeDocumentResponse])
def list_employee_documents(emp_id: int, db: Session = Depends(get_db)):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")
    return (
        db.query(Attachment)
        .filter(Attachment.employee_id == emp_id)
        .order_by(Attachment.uploaded_at.desc(), Attachment.id.desc())
        .all()
    )


@router.post(
    "/{emp_id}/documents", response_model=EmployeeDocumentResponse, status_code=201
)
async def upload_employee_document(
    emp_id: int,
    doc_category: str = Form(default="general"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="Employee not found")

    safe_filename = _sanitize_filename(file.filename or "")
    extension = Path(safe_filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400, detail=said("File extension '{}' not allowed", extension)
        )
    if file.content_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=400,
            detail=said("MIME type '{}' not allowed", file.content_type),
        )

    content = await read_limited(file, label="The document")
    if len(content) > 50 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="File too large (max 50MB)")

    # Its own row, always: an updated W-4.pdf is a second document, and the
    # first is kept (payroll records keep every W-4 an employee filed).
    doc = file_store.add_attachment(
        db,
        entity_type="employee",
        entity_id=emp_id,
        employee_id=emp_id,
        doc_category=(doc_category or "general")[:50],
        filename=safe_filename,
        content_type=file.content_type,
        data=content,
    )
    db.commit()
    db.refresh(doc)
    return doc


@router.get("/{emp_id}/documents/{doc_id}")
def download_employee_document(emp_id: int, doc_id: int, db: Session = Depends(get_db)):
    doc = _employee_document(db, emp_id, doc_id)
    return file_store.attachment_response(db, doc, file_store.MISSING_DOCUMENT)


@router.delete("/{emp_id}/documents/{doc_id}")
def delete_employee_document(emp_id: int, doc_id: int, db: Session = Depends(get_db)):
    doc = _employee_document(db, emp_id, doc_id)
    # The document's bytes go with it: a deleted W-4 is gone, not kept.
    file_store.delete_attachment(db, doc)
    db.commit()
    return {"status": "deleted", "id": doc_id}
