from datetime import date as dt_date, datetime
from typing import Annotated, Optional
from pydantic import BaseModel, Field
from app.schemas.common import BIGINT_MAX, BIGINT_MIN, StrictModel

# an id past what the database holds is a 422, not an OverflowError at the query
RowId = Annotated[int, Field(ge=BIGINT_MIN, le=BIGINT_MAX)]


class TimeEntryCreate(StrictModel):
    billable: bool = False
    employee_id: RowId
    date: dt_date
    hours_regular: float = 0
    hours_overtime: float = 0
    hours_doubletime: float = 0
    project_id: Optional[RowId] = None
    job_id: Optional[RowId] = None
    cost_code_id: Optional[RowId] = None
    customer_id: Optional[RowId] = None
    work_type_id: Optional[RowId] = None
    notes: Optional[str] = None
    # Union payroll (#1654): the classification the hours were worked in
    # (blank = the employee's own; with Union Payroll on, a new entry for
    # an employee with a home local takes the employee's), of the home
    # local or of another local whose area the work was in; and whether
    # the hours are paid at the row's second wage (shift or off-hours).
    union_classification_id: Optional[RowId] = None
    union_second_wage: bool = False
    # The sheet's options (#1654): the split was changed by hand (a sheet's
    # overtime rule leaves it as typed); the hours carry deductions and no
    # employer fund; the sheet extras chosen (premiums, allowances), by id.
    union_split_by_hand: bool = False
    union_no_contribution: bool = False
    union_extra_ids: list[RowId] = []


class TimeEntryUpdate(StrictModel):
    billable: Optional[bool] = None
    date: Optional[dt_date] = None
    hours_regular: Optional[float] = None
    hours_overtime: Optional[float] = None
    hours_doubletime: Optional[float] = None
    project_id: Optional[RowId] = None
    job_id: Optional[RowId] = None
    cost_code_id: Optional[RowId] = None
    customer_id: Optional[RowId] = None
    work_type_id: Optional[RowId] = None
    notes: Optional[str] = None
    union_classification_id: Optional[RowId] = None
    union_second_wage: Optional[bool] = None
    union_split_by_hand: Optional[bool] = None
    union_no_contribution: Optional[bool] = None
    union_extra_ids: Optional[list[RowId]] = None
    # Accepted so a client can round-trip the whole entry, but PUT may only
    # resend the CURRENT status. A real change (e.g. to "approved")
    # is rejected — status moves only through /submit, /approve and /reject.
    status: Optional[str] = None


class TimeEntryResponse(BaseModel):
    billable: bool = False
    portal_entered: bool = False
    return_reason: Optional[str] = None
    customer_name: Optional[str] = None
    work_type_name: Optional[str] = None
    id: int
    employee_id: int
    employee_name: Optional[str] = None
    date: dt_date
    hours_regular: float = 0
    hours_overtime: float = 0
    hours_doubletime: float = 0
    project_id: Optional[int] = None
    job_id: Optional[int] = None
    cost_code_id: Optional[int] = None
    customer_id: Optional[int] = None
    work_type_id: Optional[int] = None
    job_name: Optional[str] = None
    cost_code_label: Optional[str] = None
    job_cost_id: Optional[int] = None
    notes: Optional[str] = None
    union_classification_id: Optional[int] = None
    union_classification_name: Optional[str] = None
    union_second_wage: bool = False
    union_split_by_hand: bool = False
    union_no_contribution: bool = False
    union_extra_ids: list[int] = []
    status: str
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    pay_run_id: Optional[int] = None
    # from QuickBooks (#323): the importer's name, the billing status, the
    # service item and the customer or job label as printed
    source: Optional[str] = None
    billing: Optional[str] = None
    service: Optional[str] = None
    customer_job: Optional[str] = None
    model_config = {"from_attributes": True}


class TimeEntryApprove(StrictModel):
    # Accepted for backward compatibility but IGNORED: the approver is
    # taken from the signed-in principal, not the request body, so no caller
    # can record an approval in someone else's name. The field stays so older
    # clients that still send it don't get a 422.
    approved_by: str = "manager"
