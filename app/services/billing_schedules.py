# ============================================================================
# Billing schedule (#1090) — the rules behind a customer's purchase order
# billed in milestones. See app/models/billing_schedules.py for the record
# and app/routes/billing_schedules.py for the API.
#
# - A milestone's amount is a fixed amount or a percent of the PO value; the
#   milestones never add up to more than the PO value, so the schedule
#   cannot bill past it.
# - A milestone's status is read, never stored: pending until its event is
#   marked complete (or, with a date and no event, until the date arrives),
#   then ready to invoice, invoiced once it has an invoice, and paid when
#   that invoice is paid in full.
# - A milestone is invoiced once. While it is on an invoice it is not edited
#   or removed; voiding the invoice puts it back to ready.
# - A job uses one billing tool: a billing schedule, or a schedule of values
#   billed on pay applications.
# ============================================================================

from datetime import date
from decimal import Decimal
from typing import Optional

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.billing_schedules import BillingMilestone, BillingSchedule
from app.models.invoices import InvoiceStatus
from app.models.jobs import Job, SovLine
from app.models.pay_applications import PayApplication
from app.services.accounting import _q

_ZERO = Decimal("0")
_HUNDRED = Decimal("100")

# One job, one billing tool: said the same way from either side.
ON_BILLING_SCHEDULE = (
    "This job is billed by its billing schedule. A job uses one billing tool, "
    "so it has no schedule of values and no pay applications. Delete the "
    "billing schedule to bill the job that way."
)
ON_PAY_APPLICATIONS = (
    "This job is billed by its schedule of values on pay applications. A job "
    "uses one billing tool, so it cannot have a billing schedule as well."
)


def _money(v) -> str:
    return f"${_q(v):,.2f}"


# ── One billing tool per job ───────────────────────────────────────────────


def schedule_for_job(db: Session, job_id: int) -> Optional[BillingSchedule]:
    return (
        db.query(BillingSchedule).filter(BillingSchedule.job_id == job_id).one_or_none()
    )


def refuse_pay_application_billing(db: Session, job_id: int) -> None:
    """A job on a billing schedule takes no schedule of values and no pay
    application: asked before a schedule of values is saved or built and
    before a pay application is made."""
    if schedule_for_job(db, job_id) is not None:
        raise HTTPException(status_code=409, detail=ON_BILLING_SCHEDULE)


def refuse_job_on_pay_applications(db: Session, job: Job) -> None:
    """A job with a schedule of values, or with any pay application, takes
    no billing schedule."""
    has_sov = db.query(SovLine.id).filter(SovLine.job_id == job.id).first()
    has_app = (
        db.query(PayApplication.id).filter(PayApplication.job_id == job.id).first()
    )
    if has_sov is not None or has_app is not None:
        raise HTTPException(status_code=409, detail=ON_PAY_APPLICATIONS)


# ── Milestones ─────────────────────────────────────────────────────────────


def _live_invoice(m: BillingMilestone):
    inv = m.invoice if m.invoice_id is not None else None
    if inv is None or inv.status == InvoiceStatus.VOID:
        return None
    return inv


def milestone_status(m: BillingMilestone, today: Optional[date] = None) -> str:
    """pending | ready | invoiced | paid, read from what the milestone
    points at."""
    inv = _live_invoice(m)
    if inv is not None:
        return "paid" if inv.status == InvoiceStatus.PAID else "invoiced"
    if m.completed_on is not None:
        return "ready"
    if not m.event and m.due_date is not None:
        if m.due_date <= (today or date.today()):
            return "ready"
    return "pending"


def _amount_for(total: Decimal, percent, amount) -> Decimal:
    if percent is not None:
        return _q(Decimal(str(total)) * Decimal(str(percent)) / _HUNDRED)
    return _q(amount)


def _label(m: BillingMilestone) -> str:
    return f"Milestone {m.line_no} ({m.description})"


def _refuse_invoiced(m: BillingMilestone, action: str) -> None:
    inv = _live_invoice(m)
    if inv is not None:
        raise HTTPException(
            status_code=409,
            detail=f"{_label(m)} is on invoice {inv.invoice_number} and cannot "
            f"be {action}. Void the invoice first.",
        )


def _same_measure(m: BillingMilestone, line) -> bool:
    if line.percent is not None:
        return m.percent is not None and Decimal(str(m.percent)) == line.percent
    return m.percent is None and _q(m.amount) == _q(line.amount)


def set_milestones(db: Session, s: BillingSchedule, lines) -> None:
    """Make the schedule's milestones the list sent: a line with an id is
    that milestone edited, one without is new, and a milestone left out is
    removed. A milestone on an invoice keeps its description and amount and
    is never removed."""
    have = {m.id: m for m in s.milestones}
    seen = set()
    for line in lines:
        if line.id is None:
            continue
        if line.id not in have:
            raise HTTPException(
                status_code=404,
                detail=f"Milestone {line.id} is not on this billing schedule.",
            )
        if line.id in seen:
            raise HTTPException(
                status_code=422,
                detail=f"Milestone {line.id} was sent twice.",
            )
        seen.add(line.id)
    for mid, m in have.items():
        if mid not in seen:
            _refuse_invoiced(m, "removed")
            s.milestones.remove(m)
    db.flush()
    total = _q(s.total_amount)
    for n, line in enumerate(lines, start=1):
        m = have.get(line.id) if line.id is not None else None
        if m is None:
            m = BillingMilestone(description=line.description)
            s.milestones.append(m)
        elif _live_invoice(m) is not None:
            if m.description != line.description or not _same_measure(m, line):
                _refuse_invoiced(m, "changed")
            # what it waits on has happened; its order may still move
            m.line_no = n
            continue
        m.line_no = n
        m.description = line.description
        m.percent = line.percent
        m.amount = _amount_for(total, line.percent, line.amount)
        m.event = line.event
        m.due_date = line.due_date
    db.flush()


def follow_po_value(s: BillingSchedule) -> None:
    """The PO value changed: each percent milestone not yet on an invoice is
    its share of the new value. One on an invoice keeps what was billed."""
    total = _q(s.total_amount)
    for m in s.milestones:
        if m.percent is not None and _live_invoice(m) is None:
            m.amount = _amount_for(total, m.percent, None)


def check_within_po_value(s: BillingSchedule) -> None:
    """The milestones never add up to more than the PO value."""
    total = _q(s.total_amount)
    scheduled = sum((_q(m.amount) for m in s.milestones), _ZERO)
    for m in s.milestones:
        if _q(m.amount) <= _ZERO:
            raise HTTPException(
                status_code=422,
                detail=f"{_label(m)} comes to {_money(m.amount)}; a milestone's "
                "amount is more than zero.",
            )
    if scheduled > total:
        raise HTTPException(
            status_code=422,
            detail=f"The milestones add up to {_money(scheduled)}, more than "
            f"the PO value of {_money(total)}.",
        )


def get_milestone(s: BillingSchedule, milestone_id: int) -> BillingMilestone:
    for m in s.milestones:
        if m.id == milestone_id:
            return m
    raise HTTPException(status_code=404, detail="Milestone not found")


def complete_milestone(m: BillingMilestone, on: Optional[date]) -> None:
    """Record the day the milestone's event happened: it is ready to invoice."""
    _refuse_invoiced(m, "changed")
    m.completed_on = on or date.today()


def reopen_milestone(m: BillingMilestone) -> None:
    """Take back a completion recorded by mistake."""
    _refuse_invoiced(m, "reopened")
    if m.completed_on is None:
        raise HTTPException(
            status_code=409, detail=f"{_label(m)} is not marked complete."
        )
    m.completed_on = None


def refuse_delete(s: BillingSchedule) -> None:
    for m in s.milestones:
        inv = _live_invoice(m)
        if inv is not None:
            raise HTTPException(
                status_code=409,
                detail="This billing schedule has milestones on invoices "
                f"(invoice {inv.invoice_number}) and cannot be deleted. Void "
                "those invoices first.",
            )


# ── Milestone → invoice ────────────────────────────────────────────────────


def invoice_milestone(
    db: Session,
    s: BillingSchedule,
    m: BillingMilestone,
    invoice_date: Optional[date],
    allow_over_credit_limit: bool = False,
):
    """Bill one milestone: an invoice to the job's customer for the
    milestone's amount, carrying the customer's PO number and the job. Only a
    milestone that is ready is billed, and only once: one already on an
    invoice is refused, so a milestone is never billed twice. The invoice is
    made by the one path every invoice is made by (closing date, credit
    limit, sales tax and numbering as on any invoice)."""
    from app.models.contacts import Customer
    from app.routes.invoices.crud import post_invoice
    from app.schemas.invoices import InvoiceCreate, InvoiceLineCreate
    from app.services.settings_service import get_setting_raw

    status = milestone_status(m)
    if status in ("invoiced", "paid"):
        raise HTTPException(
            status_code=409,
            detail=f"{_label(m)} is already on invoice "
            f"{m.invoice.invoice_number}. A milestone is invoiced once.",
        )
    if status != "ready":
        if m.event:
            waits = f"waits on {m.event}. Mark it complete before invoicing it."
        elif m.due_date is not None:
            waits = (
                f"is not due until {m.due_date.isoformat()}. Mark it complete "
                "to invoice it sooner."
            )
        else:
            waits = "is not marked complete. Mark it complete before invoicing it."
        raise HTTPException(status_code=409, detail=f"{_label(m)} {waits}")
    job = s.job
    customer = db.get(Customer, job.customer_id)
    terms = (
        (customer.terms if customer else None)
        or get_setting_raw(db, "default_terms")
        or "Net 30"
    ).strip()
    schedule_id, milestone_id = s.id, m.id
    count = len(s.milestones)
    resp = post_invoice(
        InvoiceCreate(
            customer_id=job.customer_id,
            date=invoice_date or date.today(),
            terms=terms,
            po_number=s.po_number,
            job_id=job.id,
            notes=f"Billing schedule milestone {m.line_no} of {count}: "
            f"{m.description}",
            allow_over_credit_limit=allow_over_credit_limit,
            lines=[
                InvoiceLineCreate(
                    description=m.description,
                    quantity=Decimal("1"),
                    rate=_q(m.amount),
                    job_id=job.id,
                )
            ],
        ),
        db,
    )
    # the invoice path committed: read the milestone again and link it
    m = db.get(BillingMilestone, milestone_id)
    m.invoice_id = resp.id
    db.flush()
    return db.get(BillingSchedule, schedule_id), m, resp


def release_invoice(db: Session, invoice) -> None:
    """An invoice was voided: the milestone it billed is ready to invoice
    again."""
    for m in db.query(BillingMilestone).filter(
        BillingMilestone.invoice_id == invoice.id
    ):
        m.invoice_id = None


# ── Output ─────────────────────────────────────────────────────────────────


def schedule_out(db: Session, s: BillingSchedule) -> dict:
    """The schedule as the API returns it: its milestones with their status
    and invoice, and the running totals."""
    today = date.today()
    total = _q(s.total_amount)
    scheduled = invoiced = ready = paid = unpaid = _ZERO
    rows = []
    for m in s.milestones:
        status = milestone_status(m, today)
        inv = _live_invoice(m)
        amount = _q(m.amount)
        scheduled += amount
        if inv is not None:
            invoiced += amount
            paid += _q(inv.amount_paid)
            unpaid += _q(inv.balance_due)
        elif status == "ready":
            ready += amount
        rows.append(
            {
                "id": m.id,
                "line_no": m.line_no,
                "description": m.description,
                "percent": float(m.percent) if m.percent is not None else None,
                "amount": float(amount),
                "event": m.event,
                "due_date": m.due_date,
                "completed_on": m.completed_on,
                "status": status,
                "invoice_id": inv.id if inv is not None else None,
                "invoice_number": inv.invoice_number if inv is not None else None,
                "invoice_date": inv.date if inv is not None else None,
                "invoice_total": float(_q(inv.total)) if inv is not None else None,
                "invoice_balance_due": (
                    float(_q(inv.balance_due)) if inv is not None else None
                ),
            }
        )
    job = s.job
    customer = job.customer if job is not None else None
    return {
        "id": s.id,
        "job_id": s.job_id,
        "job_name": job.name if job is not None else None,
        "customer_id": job.customer_id if job is not None else None,
        "customer_name": customer.name if customer is not None else None,
        "po_number": s.po_number,
        "po_date": s.po_date,
        "notes": s.notes,
        "total_amount": float(total),
        "scheduled": float(scheduled),
        "unscheduled": float(total - scheduled),
        "invoiced": float(invoiced),
        "unbilled": float(total - invoiced),
        "ready": float(ready),
        "paid": float(paid),
        "unpaid": float(unpaid),
        "milestones": rows,
    }
