# The payroll register (#1690): processed pay in a range of pay dates, by
# employee, by pay run and by paycheck, each earnings type its own column.

from datetime import date
from typing import Literal, Optional

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.payroll._router import router
from app.services import payroll_register
from app.services.request_utils import file_name


def _range(start_date: date, end_date: date) -> None:
    if end_date < start_date:
        raise HTTPException(
            status_code=422, detail="The end date is before the start date."
        )


@router.get("/register")
def get_register(
    start_date: date,
    end_date: date,
    employee_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    """Pay by employee (`employees`), by pay run (`runs`) and paycheck by
    paycheck (`paychecks`) for pay dates in the range, processed runs only.
    `earnings_types` lists the types paid in it."""
    _range(start_date, end_date)
    return payroll_register.register(db, start_date, end_date, employee_id)


@router.get("/register/csv")
def get_register_csv(
    request: Request,
    start_date: date,
    end_date: date,
    view: Literal["employees", "runs", "paychecks"] = "employees",
    employee_id: Optional[int] = Query(default=None),
    db: Session = Depends(get_db),
):
    from app.routes.csv import _csv_response

    _range(start_date, end_date)
    data = payroll_register.register(db, start_date, end_date, employee_id)
    return _csv_response(
        payroll_register.csv_text(data, view),
        file_name("Payroll-Register", start_date, end_date) + ".csv",
        request,
    )
