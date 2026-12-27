# ============================================================================
# Leases and the rent roll — a landlord's tenants, what each one pays and for
# how long, and the rent roll read from them as of a date. Bookkeeper-
# writable, like customers and invoices; a read-only sign-in reads it. See
# app/services/leases.py for the rules.
# ============================================================================

from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.leases import Lease
from app.routes._helpers import refuse_unknown_filters
from app.schemas.common import choice_error
from app.schemas.leases import (
    BillingIn,
    LeaseCreate,
    LeaseOut,
    LeaseUpdate,
    RentRollOut,
)
from app.services import leases as svc


def _only_while_on(db: Session = Depends(get_db)) -> None:
    """Leases and the rent roll are a Real Estate company's, once it turns on
    Property Management; refused everywhere else, reads included."""
    from app.services.features import area_on
    from app.services.terminology import terms_from_db

    if area_on(db, "property_management"):
        return
    raise HTTPException(
        status_code=409,
        detail=(
            "Property Management is turned off for this company. An "
            "administrator can turn it on under Settings → Company → Features."
            if terms_from_db(db).is_real_estate
            else "Leases and the rent roll are for real estate companies. Set "
            "Company Type to Real Estate under Settings → Company, then turn on "
            "Property Management under Features."
        ),
    )


router = APIRouter(
    prefix="/api/leases",
    tags=["leases"],
    dependencies=[Depends(_only_while_on)],
)

STILL_BILLED = (
    "This lease's monthly bill is still running. Set the tenant's move-out "
    "date instead (the bill stops at it), or make its recurring invoice "
    "inactive first."
)


def _get(db: Session, lease_id: int) -> Lease:
    le = db.get(Lease, lease_id)
    if le is None:
        raise HTTPException(status_code=404, detail="Lease not found")
    return le


def _out(db: Session, le: Lease, on: Optional[date] = None) -> LeaseOut:
    on = on or date.today()
    bal = svc.tenant_balances(db, [le.customer_id], on).get(le.customer_id, svc.ZERO)
    return LeaseOut.model_validate(svc.lease_out(db, le, on, bal))


def _refuse_status(status: Optional[str]) -> None:
    if status and status not in svc.STATUS_LABELS:
        raise HTTPException(
            status_code=422,
            detail=str(choice_error("Status", svc.STATUS_LABELS, "status")),
        )


def _sync_billing(db: Session, le: Lease) -> None:
    """A billed lease's schedule follows the lease: its lines (rent in effect
    on its next bill, recoveries), and its end, the term's end or the
    move-out, whichever is first."""
    rec = le.recurring_invoice
    if rec is None:
        return
    ends = [d for d in (le.end_date, le.move_out_date) if d is not None]
    rec.end_date = min(ends) if ends else None
    rec.customer_id = le.customer_id
    svc._set_lines(rec, le, rec.next_due)


@router.get(
    "/rent-roll",
    response_model=RentRollOut,
    dependencies=[Depends(refuse_unknown_filters)],
)
def rent_roll(
    request: Request,
    as_of: Optional[date] = Query(None, description="Default today."),
    property_id: Optional[int] = Query(None, ge=1),
    include_ended: bool = Query(False, description="List the moved-out leases too."),
    expiring_within_days: Optional[int] = Query(
        None, ge=0, le=3660, description="Only the leases ending within this many days."
    ),
    format: str = Query("json", description="json or csv"),
    db: Session = Depends(get_db),
):
    """The rent roll on a date: each lease grouped by property, with the rent
    in effect that day, the annual rent and rent per square foot, the
    recoveries billed, the deposit held, the next rent step, the months left
    in the term and what the tenant owed. Totals count the tenants in place
    (active, month to month and holdover), with the weighted average lease
    term remaining (WALT). `format=csv` downloads it."""
    if format not in ("json", "csv"):
        raise HTTPException(status_code=422, detail="Format must be json or csv.")
    report = svc.rent_roll(
        db,
        as_of or date.today(),
        property_id=property_id,
        include_ended=include_ended,
        expiring_within_days=expiring_within_days,
    )
    if format == "csv":
        from app.routes.csv import _csv_response

        return _csv_response(
            svc.rent_roll_csv(report),
            f"rent-roll-{report['as_of'].isoformat()}.csv",
            request,
        )
    return RentRollOut.model_validate(report)


@router.get(
    "",
    response_model=list[LeaseOut],
    dependencies=[Depends(refuse_unknown_filters)],
)
def list_leases(
    as_of: Optional[date] = Query(None, description="Default today."),
    customer_id: Optional[int] = Query(None, ge=1),
    property_id: Optional[int] = Query(None, ge=1),
    status: Optional[str] = Query(
        None, description="upcoming, active, month_to_month, holdover or ended"
    ),
    db: Session = Depends(get_db),
):
    """Every lease, read as of a date (default today): its status, the rent
    in effect, the next rent step, the months left and the tenant's balance.
    Filter by tenant (`customer_id`), by property (`property_id`, the
    tenants' parent customer) or by `status`."""
    _refuse_status(status)
    return [
        LeaseOut.model_validate(r)
        for r in svc.list_leases(
            db,
            as_of or date.today(),
            customer_id=customer_id,
            property_id=property_id,
            status=status,
        )
    ]


@router.get(
    "/{lease_id}",
    response_model=LeaseOut,
    dependencies=[Depends(refuse_unknown_filters)],
)
def get_lease(
    lease_id: int,
    as_of: Optional[date] = Query(None),
    db: Session = Depends(get_db),
):
    return _out(db, _get(db, lease_id), as_of)


@router.post("", response_model=LeaseOut, status_code=201)
def create_lease(data: LeaseCreate, db: Session = Depends(get_db)):
    """A lease with a tenant: the unit, its square feet, the lease type, the
    term (no end date for month to month), the starting monthly rent and
    the rent steps after it, the monthly recoveries and the security
    deposit. Its monthly bill is set up apart (POST /{id}/billing)."""
    le = Lease(
        customer_id=data.customer_id,
        unit=data.unit,
        square_feet=data.square_feet,
        lease_type=data.lease_type or "gross",
        start_date=data.start_date,
        end_date=data.end_date,
        monthly_rent=data.monthly_rent,
        monthly_recoveries=data.monthly_recoveries or 0,
        security_deposit=data.security_deposit or 0,
        rent_item_id=data.rent_item_id,
        recoveries_item_id=data.recoveries_item_id,
        move_out_date=data.move_out_date,
        notes=data.notes,
    )
    svc.check_lease(db, le)
    svc.set_steps(le, data.steps or [])
    db.add(le)
    db.commit()
    db.refresh(le)
    return _out(db, le)


@router.put("/{lease_id}", response_model=LeaseOut)
def update_lease(lease_id: int, data: LeaseUpdate, db: Session = Depends(get_db)):
    """Change what was sent. A billed lease's monthly bill follows: its rent
    and recoveries lines, and its end (the term's end or the move-out)."""
    le = _get(db, lease_id)
    unit_before = le.unit
    sent = data.model_dump(exclude_unset=True)
    steps = sent.pop("steps", None)
    for field in ("customer_id", "start_date", "monthly_rent", "lease_type"):
        if field in sent and sent[field] is None:
            raise HTTPException(status_code=422, detail=f"{field} can't be cleared.")
    if "customer_id" in sent:
        svc.refuse_another_tenant(db, le, sent["customer_id"])
    for field, value in sent.items():
        if field in ("monthly_recoveries", "security_deposit") and value is None:
            value = 0
        setattr(le, field, value)
    with db.no_autoflush:
        svc.check_lease(db, le)
        if steps is not None:
            svc.set_steps(le, data.steps)
        else:
            # the steps the lease has still have to fall after its start
            svc.check_steps(le)
        _sync_billing(db, le)
        if le.unit != unit_before:
            svc.rename_unit(le, unit_before)
    db.commit()
    db.refresh(le)
    return _out(db, le)


@router.delete("/{lease_id}", status_code=204)
def delete_lease(lease_id: int, db: Session = Depends(get_db)):
    """Delete a lease entered by mistake. One whose monthly bill is running
    is refused: a tenant who left gets a move-out date instead, which keeps
    the lease's history on the rent roll."""
    le = _get(db, lease_id)
    rec = le.recurring_invoice
    if rec is not None and rec.is_active:
        raise HTTPException(status_code=409, detail=STILL_BILLED)
    if rec is not None and not svc.made_invoices(db, rec):
        db.delete(rec)  # it bills nothing but this lease
    elif rec is not None:
        # paused, and kept with the invoices it made: an ordinary schedule now
        rec.lease_id = None
        for line in rec.lines:
            line.lease_role = None
    db.delete(le)
    db.commit()


@router.post("/{lease_id}/billing", response_model=LeaseOut)
def set_up_billing(
    lease_id: int, data: Optional[BillingIn] = None, db: Session = Depends(get_db)
):
    """Bill the lease every month: a recurring invoice to the tenant with a
    rent line (on the rent item, at the rent in effect on each bill's date,
    so rent steps take effect on their own) and a recoveries line, ending
    with the term or the move-out. A lease already billed has its schedule
    brought in step with it."""
    le = _get(db, lease_id)
    data = data or BillingIn()
    svc.set_up_billing(db, le, data.first_due, data.terms or "Due on receipt")
    _sync_billing(db, le)
    db.commit()
    db.refresh(le)
    return _out(db, le)
