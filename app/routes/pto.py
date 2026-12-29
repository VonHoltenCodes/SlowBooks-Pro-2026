# ============================================================================
# Paid time off — policies, per-employee accrual balances, time-off requests
# ============================================================================

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from app.services.terminology import said
from app.schemas.common import StrictModel
from sqlalchemy.orm import Session, joinedload

from app.database import get_db
from app.models.payroll import Employee
from app.models.pto import (
    PTOPolicy,
    PTOAccrual,
    PTORequest,
    PTOType,
    AccrualMethod,
    PTORequestStatus,
)
from app.schemas.pto import (
    PTOPolicyCreate,
    PTOPolicyResponse,
    PTOAccrualCreate,
    PTOAccrualResponse,
    PTORequestCreate,
    PTORequestDecision,
    PTORequestResponse,
)
from app.services.pto_accrual import (
    apply_accrual,
    compute_period_accrual,
    run_year_end_carryover,
)
from app.services import labor_text, pto_liability

_POLICY_FIELDS = (
    "accrue_liability",
    "valuation",
    "expense_account_id",
    "liability_account_id",
    "pays_out_on_termination",
)


def _check_valuation(v: str):
    if v not in ("current_rate", "average_rate"):
        raise HTTPException(
            status_code=400, detail="valuation must be current_rate or average_rate"
        )


router = APIRouter(prefix="/api/pto", tags=["pto"])


# --- Policies --------------------------------------------------------------
@router.get("/policies", response_model=list[PTOPolicyResponse])
def list_policies(db: Session = Depends(get_db)):
    return db.query(PTOPolicy).order_by(PTOPolicy.name).all()


@router.get("/policies/{policy_id}", response_model=PTOPolicyResponse)
def get_policy(policy_id: int, db: Session = Depends(get_db)):
    policy = db.query(PTOPolicy).filter(PTOPolicy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    return policy


@router.put("/policies/{policy_id}", response_model=PTOPolicyResponse)
def update_policy(policy_id: int, data: PTOPolicyCreate, db: Session = Depends(get_db)):
    policy = db.query(PTOPolicy).filter(PTOPolicy.id == policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")
    try:
        policy.pto_type = PTOType(data.pto_type)
        policy.accrual_method = AccrualMethod(data.accrual_method)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=said("Invalid value: {}", e))
    policy.name = data.name
    policy.accrual_rate = data.accrual_rate
    policy.max_carryover = data.max_carryover
    policy.max_balance = data.max_balance
    _check_valuation(data.valuation)
    for f in _POLICY_FIELDS:
        setattr(policy, f, getattr(data, f))
    db.commit()
    db.refresh(policy)
    return policy


@router.post("/policies", response_model=PTOPolicyResponse, status_code=201)
def create_policy(data: PTOPolicyCreate, db: Session = Depends(get_db)):
    try:
        pto_type = PTOType(data.pto_type)
        method = AccrualMethod(data.accrual_method)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=said("Invalid value: {}", e))
    _check_valuation(data.valuation)
    policy = PTOPolicy(
        name=data.name,
        pto_type=pto_type,
        accrual_method=method,
        accrual_rate=data.accrual_rate,
        max_carryover=data.max_carryover,
        max_balance=data.max_balance,
        **{f: getattr(data, f) for f in _POLICY_FIELDS},
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


# --- Accruals --------------------------------------------------------------
REVALUE_REFUSAL = (
    "Restating a bank's dollars at the employee's pay rate is an " "administrator's."
)


def _bank(db: Session, accrual: PTOAccrual) -> PTOAccrualResponse:
    """A bank as its reader is given it. Its dollars are its hours at the
    employee's pay rate, so beside the hours they say the rate: a reader
    without payroll access (labor_text) reads the hours and not the dollars
    (2.34.1)."""
    out = PTOAccrualResponse.model_validate(accrual)
    if labor_text.withheld_from(db):
        out.dollar_balance = None
    return out


@router.get("/accruals", response_model=list[PTOAccrualResponse])
def list_accruals(
    employee_id: int = Query(default=None), db: Session = Depends(get_db)
):
    q = db.query(PTOAccrual)
    if employee_id:
        q = q.filter(PTOAccrual.employee_id == employee_id)
    return [_bank(db, a) for a in q.all()]


@router.post("/accruals", response_model=PTOAccrualResponse, status_code=201)
def create_accrual(data: PTOAccrualCreate, db: Session = Depends(get_db)):
    if not db.query(Employee).filter(Employee.id == data.employee_id).first():
        raise HTTPException(status_code=404, detail="Employee not found")
    if not db.query(PTOPolicy).filter(PTOPolicy.id == data.policy_id).first():
        raise HTTPException(status_code=404, detail="Policy not found")
    existing = (
        db.query(PTOAccrual)
        .filter(
            PTOAccrual.employee_id == data.employee_id,
            PTOAccrual.policy_id == data.policy_id,
        )
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=400, detail="Employee already enrolled in this policy"
        )
    accrual = PTOAccrual(
        employee_id=data.employee_id,
        policy_id=data.policy_id,
        balance=data.balance,
    )
    db.add(accrual)
    db.commit()
    db.refresh(accrual)
    return _bank(db, accrual)


class AccrueRequest(StrictModel):
    hours_worked: float = 0  # required for per-hour-worked policies (e.g. WA sick)
    as_of: Optional[date] = None  # posting date for the liability entry


@router.post("/accruals/{accrual_id}/accrue", response_model=PTOAccrualResponse)
def run_accrual(accrual_id: int, data: AccrueRequest, db: Session = Depends(get_db)):
    """Apply one accrual cycle (a pay period, or an annual grant) to a balance.
    Hours actually added (after the max-balance cap) are valued at the
    employee's current rate and, when the policy books a liability, posted
    DR PTO expense / CR accrued PTO liability."""
    accrual = db.query(PTOAccrual).filter(PTOAccrual.id == accrual_id).first()
    if not accrual:
        raise HTTPException(status_code=404, detail="Accrual record not found")
    policy = db.query(PTOPolicy).filter(PTOPolicy.id == accrual.policy_id).first()
    if not policy:
        raise HTTPException(status_code=404, detail="Policy not found")

    earned = compute_period_accrual(policy, Decimal(str(data.hours_worked or 0)))
    old_balance = Decimal(str(accrual.balance or 0))
    new_balance = apply_accrual(
        old_balance,
        earned,
        Decimal("0"),
        Decimal(str(policy.max_balance)) if policy.max_balance is not None else None,
    )
    accrual.accrued_ytd = (accrual.accrued_ytd or 0) + earned
    accrual.balance = new_balance
    emp = db.query(Employee).filter(Employee.id == accrual.employee_id).first()
    try:
        pto_liability.accrue_dollars(
            db,
            policy,
            accrual,
            emp,
            new_balance - old_balance,
            data.as_of or date.today(),
        )
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    db.commit()
    db.refresh(accrual)
    return _bank(db, accrual)


class RevalueRequest(StrictModel):
    as_of: Optional[date] = None


@router.post("/accruals/{accrual_id}/revalue", response_model=PTOAccrualResponse)
def revalue_accrual(
    accrual_id: int, data: RevalueRequest = None, db: Session = Depends(get_db)
):
    """Restate the bank's dollars at hours × the employee's current rate
    (after a raise). Posts the difference to the PTO liability. It writes
    the pay rate into the bank, so it is for a reader with payroll access."""
    if labor_text.withheld_from(db):
        raise HTTPException(status_code=403, detail=REVALUE_REFUSAL)
    accrual = db.query(PTOAccrual).filter(PTOAccrual.id == accrual_id).first()
    if not accrual:
        raise HTTPException(status_code=404, detail="Accrual record not found")
    policy = db.query(PTOPolicy).filter(PTOPolicy.id == accrual.policy_id).first()
    emp = db.query(Employee).filter(Employee.id == accrual.employee_id).first()
    when = (data.as_of if data else None) or date.today()
    try:
        pto_liability.revalue(db, policy, accrual, emp, when)
    except ValueError as e:
        db.rollback()
        raise HTTPException(status_code=400, detail=str(e))
    db.commit()
    db.refresh(accrual)
    return _bank(db, accrual)


# --- Requests --------------------------------------------------------------
@router.get("/requests", response_model=list[PTORequestResponse])
def list_requests(
    employee_id: int = Query(default=None),
    status: str = Query(default=None),
    db: Session = Depends(get_db),
):
    q = db.query(PTORequest).options(joinedload(PTORequest.employee))
    if employee_id:
        q = q.filter(PTORequest.employee_id == employee_id)
    if status:
        try:
            q = q.filter(PTORequest.status == PTORequestStatus(status))
        except ValueError:
            raise HTTPException(
                status_code=400, detail=said("Invalid status: {}", status)
            )
    results = []
    for req in q.order_by(PTORequest.start_date.desc()).all():
        r = PTORequestResponse.model_validate(req)
        if req.employee:
            r.employee_name = req.employee.full_name
        results.append(r)
    return results


@router.post("/requests", response_model=PTORequestResponse, status_code=201)
def create_request(data: PTORequestCreate, db: Session = Depends(get_db)):
    if not db.query(Employee).filter(Employee.id == data.employee_id).first():
        raise HTTPException(status_code=404, detail="Employee not found")
    if data.end_date < data.start_date:
        raise HTTPException(status_code=400, detail="end_date is before start_date")
    try:
        pto_type = PTOType(data.pto_type)
    except ValueError:
        raise HTTPException(
            status_code=400, detail=said("Invalid pto_type: {}", data.pto_type)
        )
    req = PTORequest(
        employee_id=data.employee_id,
        start_date=data.start_date,
        end_date=data.end_date,
        hours=data.hours,
        pto_type=pto_type,
        notes=data.notes,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    return PTORequestResponse.model_validate(req)


@router.post("/requests/{request_id}/decision", response_model=PTORequestResponse)
def decide_request(
    request_id: int, data: PTORequestDecision, db: Session = Depends(get_db)
):
    req = db.query(PTORequest).filter(PTORequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="PTO request not found")
    if data.status not in ("approved", "denied"):
        raise HTTPException(status_code=400, detail="status must be approved or denied")
    if req.status != PTORequestStatus.PENDING:
        raise HTTPException(status_code=400, detail="Request already decided")

    req.status = PTORequestStatus(data.status)
    req.approver_id = data.approver_id

    # Approving a request draws the hours down from a matching accrual balance.
    if req.status == PTORequestStatus.APPROVED:
        accrual = _bank_for(db, req)
        # nothing drawn until a bank says otherwise — a cancel then has
        # nothing to put back
        req.hours_drawn = Decimal("0")
        req.dollars_relieved = Decimal("0")
        if accrual:
            hours = Decimal(str(req.hours or 0))
            before = Decimal(str(accrual.balance or 0))
            policy = (
                db.query(PTOPolicy).filter(PTOPolicy.id == accrual.policy_id).first()
            )
            emp = db.query(Employee).filter(Employee.id == req.employee_id).first()
            try:
                # dollars leave the bank for the hours that were actually in
                # it, valued while the hours are still in the bank
                req.dollars_relieved = pto_liability.relieve_dollars(
                    db, policy, accrual, emp, min(hours, before), req.start_date
                )
            except ValueError as e:
                db.rollback()
                raise HTTPException(status_code=400, detail=str(e))
            req.hours_drawn = max(Decimal("0"), min(hours, before))
            accrual.balance = max(Decimal("0"), before - hours)
            accrual.used_ytd = (accrual.used_ytd or 0) + hours

    db.commit()
    db.refresh(req)
    return PTORequestResponse.model_validate(req)


def _bank_for(db: Session, req: PTORequest):
    """The employee's accrual bank for the request's type, if enrolled."""
    return (
        db.query(PTOAccrual)
        .join(PTOPolicy, PTOAccrual.policy_id == PTOPolicy.id)
        .filter(
            PTOAccrual.employee_id == req.employee_id,
            PTOPolicy.pto_type == req.pto_type,
        )
        .first()
    )


def cancel_pto_request(db: Session, req: PTORequest) -> None:
    """Cancel a pending or approved request. An approved one gives the bank
    back what the approval took — the hours that were drawn and, when a
    relief journal was posted, its dollars through a reversing entry. The
    request stays on the list as cancelled. Raises HTTPException when the
    request is in no state to cancel; the caller commits."""
    if req.status == PTORequestStatus.CANCELLED:
        raise HTTPException(status_code=400, detail="Request already cancelled")
    if req.status == PTORequestStatus.DENIED:
        raise HTTPException(
            status_code=400, detail="A denied request has nothing to cancel"
        )
    if req.status == PTORequestStatus.APPROVED:
        accrual = _bank_for(db, req)
        if accrual:
            hours = Decimal(str(req.hours or 0))
            # approved before the draw was recorded: the request's own hours
            drawn = (
                hours if req.hours_drawn is None else Decimal(str(req.hours_drawn or 0))
            )
            policy = (
                db.query(PTOPolicy).filter(PTOPolicy.id == accrual.policy_id).first()
            )
            emp = db.query(Employee).filter(Employee.id == req.employee_id).first()
            if req.dollars_relieved is None:
                # the relief's dollars weren't kept: value the hours the way
                # the policy values the bank today
                dollars = drawn * pto_liability.unit_value(policy, accrual, emp)
            else:
                dollars = Decimal(str(req.dollars_relieved or 0))
            try:
                pto_liability.restore_dollars(
                    db, policy, accrual, emp, dollars, req.start_date
                )
            except ValueError as e:
                db.rollback()
                raise HTTPException(status_code=400, detail=str(e))
            accrual.balance = Decimal(str(accrual.balance or 0)) + drawn
            accrual.used_ytd = max(
                Decimal("0"), Decimal(str(accrual.used_ytd or 0)) - hours
            )
    req.status = PTORequestStatus.CANCELLED


@router.post("/requests/{request_id}/cancel", response_model=PTORequestResponse)
def cancel_request(request_id: int, db: Session = Depends(get_db)):
    req = db.query(PTORequest).filter(PTORequest.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="PTO request not found")
    cancel_pto_request(db, req)
    db.commit()
    db.refresh(req)
    return PTORequestResponse.model_validate(req)


# Convenience aliases the SPA buttons hit directly. They forward into
# decide_request() with a fixed status so the approval logic — including the
# accrual draw-down — lives in exactly one place.
@router.post("/requests/{request_id}/approve", response_model=PTORequestResponse)
def approve_request(request_id: int, db: Session = Depends(get_db)):
    return decide_request(request_id, PTORequestDecision(status="approved"), db)


@router.post("/requests/{request_id}/reject", response_model=PTORequestResponse)
def reject_request(request_id: int, db: Session = Depends(get_db)):
    return decide_request(request_id, PTORequestDecision(status="denied"), db)


# --- Year-end carryover -----------------------------------------------------


@router.post("/accruals/year-end-carryover")
def year_end_carryover(
    target_year: int = Query(
        ..., description="Calendar year being closed out (e.g. 2026)"
    ),
    db: Session = Depends(get_db),
):
    """Apply each policy's max_carryover cap to every accrual balance and
    reset accrued_ytd / used_ytd to zero. Returns a per-row summary so the
    operator can see what changed and which balances were capped.

    Typical usage: invoke once per year on or just after Jan 1, with the
    PRIOR year's number — e.g. POST .../year-end-carryover?target_year=2026
    when rolling from 2026 into 2027.
    """
    return {
        "year_closed": target_year,
        "rolled": run_year_end_carryover(db, target_year),
    }
