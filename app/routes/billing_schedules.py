# ============================================================================
# Billing schedule (#1090) — a customer's purchase order billed in
# milestones, on a job. Every company type has it. Bookkeeper-writable, like
# jobs and invoices; a read-only sign-in reads it. See
# app/services/billing_schedules.py for the rules.
# ============================================================================

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.billing_schedules import MILESTONE_STATUSES, BillingSchedule
from app.models.jobs import Job
from app.routes._helpers import refuse_unknown_filters
from app.schemas.billing_schedules import (
    STATUS_LABELS,
    BillingScheduleCreate,
    BillingScheduleOut,
    BillingScheduleUpdate,
    CompleteIn,
    MilestoneInvoiceIn,
    ReopenIn,
)
from app.schemas.common import choice_error
from app.services import billing_schedules as svc
from app.services import file_store

router = APIRouter(prefix="/api/billing-schedules", tags=["billing-schedules"])

ALREADY_HAS_ONE = (
    "This job already has a billing schedule. Add the milestones to it; a job "
    "has one billing schedule."
)


def _get(db: Session, schedule_id: int) -> BillingSchedule:
    s = db.get(BillingSchedule, schedule_id)
    if s is None:
        raise HTTPException(status_code=404, detail="Billing schedule not found")
    return s


def _out(db: Session, s: BillingSchedule) -> BillingScheduleOut:
    return BillingScheduleOut.model_validate(svc.schedule_out(db, s))


@router.get(
    "",
    response_model=list[BillingScheduleOut],
    dependencies=[Depends(refuse_unknown_filters)],
)
def list_billing_schedules(
    job_id: Optional[int] = Query(None),
    status: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    """Billing schedules, each with its milestones and running totals: one
    job's (`job_id`), or every job's. `status` keeps the schedules that have
    a milestone in that status (pending, ready, invoiced, paid): `ready` is
    what can be invoiced now. Each schedule's own `status` is `complete`
    once every milestone is on an invoice, `open` otherwise, and
    `change_orders` lists the job's approved owner change orders, billed on
    their own invoices and outside the schedule's figures."""
    if status and status not in MILESTONE_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=str(choice_error("Status", STATUS_LABELS, "status")),
        )
    return [
        BillingScheduleOut.model_validate(s)
        for s in svc.list_schedules(db, job_id, status)
    ]


@router.get("/{schedule_id}", response_model=BillingScheduleOut)
def get_billing_schedule(schedule_id: int, db: Session = Depends(get_db)):
    return _out(db, _get(db, schedule_id))


@router.post("", response_model=BillingScheduleOut, status_code=201)
def create_billing_schedule(data: BillingScheduleCreate, db: Session = Depends(get_db)):
    """Put a job on a billing schedule: the customer's PO number and value,
    and the milestones it is billed in. A milestone is a percent of the PO
    value or a fixed amount, and the milestones may add up to less than the
    PO value but never more. A job has one billing schedule, and a job
    billed by a schedule of values on pay applications takes none."""
    job = db.get(Job, data.job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    if svc.schedule_for_job(db, job.id) is not None:
        raise HTTPException(status_code=409, detail=ALREADY_HAS_ONE)
    svc.refuse_job_on_pay_applications(db, job)
    svc.take_over_billing(db, job)
    s = BillingSchedule(
        job_id=job.id,
        po_number=data.po_number,
        po_date=data.po_date,
        total_amount=data.total_amount,
        notes=data.notes,
    )
    db.add(s)
    try:
        db.flush()
    except IntegrityError as e:  # two requests at once: the unique job_id
        db.rollback()
        raise HTTPException(status_code=409, detail=ALREADY_HAS_ONE) from e
    svc.set_milestones(db, s, data.milestones)
    svc.check_within_po_value(s)
    db.commit()
    db.refresh(s)
    return _out(db, s)


@router.put("/{schedule_id}", response_model=BillingScheduleOut)
def update_billing_schedule(
    schedule_id: int, data: BillingScheduleUpdate, db: Session = Depends(get_db)
):
    """Edit the schedule: its PO number, date, value and notes, and its
    milestones (the whole list when sent: a milestone with its `id` is
    edited, one without is new, one left out is removed). A milestone on an
    invoice keeps its description and amount and cannot be removed, so an
    edit never changes what was billed; a percent milestone not yet invoiced
    follows a new PO value."""
    s = _get(db, schedule_id)
    fields = data.model_dump(exclude_unset=True, exclude={"milestones"})
    if "total_amount" in fields and fields["total_amount"] is None:
        del fields["total_amount"]
    for key, val in fields.items():
        setattr(s, key, val)
    if data.milestones is not None:
        svc.set_milestones(db, s, data.milestones)
    else:
        svc.follow_po_value(s)
    svc.check_within_po_value(s)
    db.commit()
    db.refresh(s)
    return _out(db, s)


@router.delete("/{schedule_id}")
def delete_billing_schedule(schedule_id: int, db: Session = Depends(get_db)):
    """Delete the schedule, its milestones and the files attached to it
    (the customer's PO). Refused while a milestone is on an invoice: void
    the invoice first."""
    s = _get(db, schedule_id)
    svc.refuse_delete(s)
    job = s.job
    # its files go with it, so a reused id never shows another schedule's PO
    file_store.delete_record_attachments(db, "billing_schedule", s.id)
    db.delete(s)
    db.flush()
    svc.hand_back_billing(db, job)
    db.commit()
    return {"deleted": True}


@router.post(
    "/{schedule_id}/milestones/{milestone_id}/complete",
    response_model=BillingScheduleOut,
)
def complete_milestone(
    schedule_id: int,
    milestone_id: int,
    data: CompleteIn | None = None,
    db: Session = Depends(get_db),
):
    """Mark a milestone's event complete, on the day it happened (today when
    no date is sent): the milestone is ready to invoice. Sent again, it
    corrects the date. A day after today is refused (422): the event has not
    happened yet."""
    s = _get(db, schedule_id)
    m = svc.get_milestone(s, milestone_id)
    svc.complete_milestone(m, data.completed_on if data else None)
    db.commit()
    db.refresh(s)
    return _out(db, s)


@router.post(
    "/{schedule_id}/milestones/{milestone_id}/reopen",
    response_model=BillingScheduleOut,
)
def reopen_milestone(
    schedule_id: int,
    milestone_id: int,
    data: ReopenIn | None = None,
    db: Session = Depends(get_db),
):
    """Take back a completion recorded by mistake: the milestone waits on
    its event again. Refused once the milestone is on an invoice."""
    s = _get(db, schedule_id)
    m = svc.get_milestone(s, milestone_id)
    svc.reopen_milestone(m)
    db.commit()
    db.refresh(s)
    return _out(db, s)


@router.post("/{schedule_id}/milestones/{milestone_id}/invoice", status_code=201)
def invoice_milestone(
    schedule_id: int,
    milestone_id: int,
    data: MilestoneInvoiceIn | None = None,
    db: Session = Depends(get_db),
):
    """Invoice one milestone, and only that one: an invoice to the job's
    customer for the milestone's amount, with the customer's PO number, dated
    `date` (today when none is sent). The milestone must be ready to invoice
    and is invoiced once: a second request is refused, naming the invoice.
    Voiding the invoice makes the milestone ready again. As on any invoice, a
    closed period is refused and a customer past their credit limit is asked
    about (409 `credit_limit`; send `allow_over_credit_limit`)."""
    s = _get(db, schedule_id)
    m = svc.get_milestone(s, milestone_id)
    s, m, invoice = svc.invoice_milestone(
        db,
        s,
        m,
        data.date if data else None,
        bool(data and data.allow_over_credit_limit),
    )
    db.commit()
    db.refresh(s)
    return {
        "invoice_id": invoice.id,
        "invoice_number": invoice.invoice_number,
        "total": float(invoice.total),
        "milestone_id": m.id,
        "schedule": _out(db, s),
    }
