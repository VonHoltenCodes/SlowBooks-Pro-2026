# Earnings types (#1690): the list a company sets up, under /api/payroll, so
# an administrator's (or a token granted payroll). A pay run takes lines of
# them on its own route (runs.create_pay_run, a stub's `earnings`).

from fastapi import Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.earnings_types import EarningsType
from app.routes._helpers import reject_null_updates
from app.routes.payroll._router import router
from app.schemas.earnings_types import (
    EarningsTypeCreate,
    EarningsTypeResponse,
    EarningsTypeUpdate,
)
from app.services import earnings_types as et


def _get(db: Session, type_id: int) -> EarningsType:
    row = db.get(EarningsType, type_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Earnings type not found")
    return row


def _response(row: EarningsType, used: bool) -> EarningsTypeResponse:
    resp = EarningsTypeResponse.model_validate(row)
    resp.used = used
    return resp


def _check(db: Session, row: EarningsType, account_changed: bool = True) -> None:
    with db.no_autoflush:
        taken = (
            db.query(EarningsType)
            .filter(func.lower(EarningsType.name) == row.name.lower())
            .first()
        )
        if taken is not None and taken.id != row.id:
            raise HTTPException(
                status_code=409,
                detail=f"There is already an earnings type named {taken.name}"
                + ("." if taken.is_active else " (inactive)."),
            )
        try:
            et.check_type(db, row, account_changed)
        except et.EarningsProblem as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/earnings-types", response_model=list[EarningsTypeResponse])
def list_earnings_types(
    include_inactive: bool = Query(default=False), db: Session = Depends(get_db)
):
    q = db.query(EarningsType)
    if not include_inactive:
        q = q.filter(EarningsType.is_active)
    used = et.used_ids(db)
    return [
        _response(row, row.id in used)
        for row in q.order_by(func.lower(EarningsType.name))
    ]


@router.post("/earnings-types", response_model=EarningsTypeResponse, status_code=201)
def create_earnings_type(data: EarningsTypeCreate, db: Session = Depends(get_db)):
    row = EarningsType(**data.model_dump(), is_active=True)
    _check(db, row)
    db.add(row)
    db.commit()
    db.refresh(row)
    return _response(row, False)


@router.get("/earnings-types/{type_id}", response_model=EarningsTypeResponse)
def get_earnings_type(type_id: int, db: Session = Depends(get_db)):
    row = _get(db, type_id)
    return _response(row, et.is_used(db, row.id))


@router.put("/earnings-types/{type_id}", response_model=EarningsTypeResponse)
def update_earnings_type(
    type_id: int, data: EarningsTypeUpdate, db: Session = Depends(get_db)
):
    """Change a type, or make it inactive or active again. Pay runs already
    made, drafts included, keep the type as it was when they were figured."""
    row = _get(db, type_id)
    changes = reject_null_updates(EarningsType, data.model_dump(exclude_unset=True))
    # an account made inactive since it was chosen does not stop a change to
    # the rest (the pay run is what refuses it)
    account_changed = (
        "expense_account_id" in changes
        and changes["expense_account_id"] != row.expense_account_id
    )
    with db.no_autoflush:
        for key, value in changes.items():
            setattr(row, key, value)
        _check(db, row, account_changed)
    db.commit()
    db.refresh(row)
    return _response(row, et.is_used(db, row.id))


@router.delete("/earnings-types/{type_id}")
def delete_earnings_type(type_id: int, db: Session = Depends(get_db)):
    """Delete a type no pay stub has a line of. One that was used is made
    inactive instead (PUT is_active=false): stubs, W-2s and reports name it."""
    row = _get(db, type_id)
    if et.is_used(db, row.id):
        raise HTTPException(
            status_code=409,
            detail=f"{row.name} is on a pay run, so it can't be deleted. Make it "
            "inactive instead: it is no longer offered on a new run, and the "
            "pay already made keeps it.",
        )
    db.delete(row)
    db.commit()
    return {"status": "deleted", "id": type_id}
