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
# - Percents that add up to exactly 100 add up to exactly the PO value: the
#   last percent milestone not on an invoice takes the odd cents.
# - A milestone is invoiced once. While it is on an invoice it is not edited
#   or removed, and the invoice keeps its lines, customer and job; voiding
#   the invoice puts it back to ready, at its share of the PO value as it is
#   then.
# - A milestone's invoice line is taxable only when its Taxable box is
#   ticked (off by default). The schedule's figures are milestone amounts
#   before tax; a taxable milestone's invoice adds sales tax on top.
# - A job uses one billing tool: a billing schedule, or a schedule of values
#   billed on pay applications. A job on a billing schedule keeps no
#   schedule of values line, not even the ones a contingency or an approved
#   change order writes; those come back when the billing schedule is
#   deleted. A schedule made after a change order wrote its line takes that
#   line away the same way.
# - The job's approved owner change orders that move the contract are listed
#   with the schedule, for reference: they are billed on their own invoices
#   and stay outside its figures (PO value, invoiced, left to bill, paid and
#   unpaid). The contract amount and the job's own figures move as on any
#   job.
# - A schedule is Complete once every milestone is on an invoice (read, never
#   stored): voiding one of those invoices takes it out of Complete.
# - A milestone is ready to invoice from the day its event was marked
#   complete, or, with only a date, from that date. Milestones ready across
#   every job are the dashboard's Ready to Invoice card.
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
from app.services.donor_documents import document_label
from app.services.terminology import (
    AsWritten,
    Sentence,
    keeping_invoice_words,
    said,
    terms_from_db,
)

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


# Schedule of values lines nobody typed: the contract's contingency term and
# an approved owner change order each write their own.
WRITTEN_FOR_THE_JOB = ("contingency", "change_order")


def refuse_job_on_pay_applications(db: Session, job: Job) -> None:
    """A job with a schedule of values, or with any pay application, takes
    no billing schedule. A line the contingency term or a change order wrote
    is not the job having chosen a schedule of values."""
    has_sov = (
        db.query(SovLine.id)
        .filter(SovLine.job_id == job.id, SovLine.kind.notin_(WRITTEN_FOR_THE_JOB))
        .first()
    )
    has_app = (
        db.query(PayApplication.id).filter(PayApplication.job_id == job.id).first()
    )
    if has_sov is not None or has_app is not None:
        raise HTTPException(status_code=409, detail=ON_PAY_APPLICATIONS)


def take_over_billing(db: Session, job: Job) -> None:
    """The job goes on a billing schedule: the lines its contingency term
    and its change orders wrote leave the schedule of values (nothing bills
    them: the job has no pay application), so the job has one billing tool.
    The contingency and the change orders themselves are untouched."""
    for line in list(job.sov_lines):
        db.delete(line)
    db.flush()
    db.expire(job, ["sov_lines"])


def hand_back_billing(db: Session, job: Job) -> None:
    """The billing schedule is deleted: the schedule of values gets back the
    lines the contingency term and the approved change orders write."""
    from app.services.change_orders import restore_sov_lines
    from app.services.contracts import sync_contingency_line

    db.expire(job, ["sov_lines"])
    restore_sov_lines(db, job)
    if job.contingency_amount is not None:
        sync_contingency_line(db, job)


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


def ready_on(m: BillingMilestone, today: Optional[date] = None) -> Optional[date]:
    """The day the milestone became ready to invoice: the day its event was
    marked complete, or, with a date and no event, that date once it has
    come. None while it waits."""
    if m.completed_on is not None:
        return m.completed_on
    if not m.event and m.due_date is not None:
        if m.due_date <= (today or date.today()):
            return m.due_date
    return None


def schedule_status(milestones: list[dict]) -> str:
    """complete once the schedule has milestones and every one is on an
    invoice (invoiced or paid); open otherwise. Read, never stored."""
    if milestones and all(m["status"] in ("invoiced", "paid") for m in milestones):
        return "complete"
    return "open"


def _amount_for(total: Decimal, percent, amount) -> Decimal:
    if percent is not None:
        return _q(Decimal(str(total)) * Decimal(str(percent)) / _HUNDRED)
    return _q(amount)


def settle_percents(s: BillingSchedule) -> None:
    """Percents that add up to exactly 100 bill exactly the PO value: each
    is rounded to the cent on its own, and the last percent milestone not on
    an invoice takes the cents the rounding left over or ran past (50% and
    50% of 1,000.01 are 500.01 and 500.00)."""
    rows = [m for m in s.milestones if m.percent is not None]
    if not rows or sum(Decimal(str(m.percent)) for m in rows) != _HUNDRED:
        return
    total = _q(s.total_amount)
    odd = total - sum((_amount_for(total, m.percent, None) for m in rows), _ZERO)
    free = [m for m in rows if _live_invoice(m) is None]
    if not free:
        return
    last = max(free, key=lambda m: m.line_no)
    last.amount = _amount_for(total, last.percent, None) + odd


def _label(m: BillingMilestone) -> Sentence:
    """A milestone by its number and its description as it was typed: the
    vocabulary swap never rewords what a person wrote ("Customer sign-off"
    stays "Customer sign-off" on a nonprofit)."""
    return said("Milestone {} ({})", m.line_no, m.description)


def _says(template: str, *values) -> Sentence:
    """A sentence of ours about a billing schedule: its own words keep their
    invoice words (keeping_invoice_words) and are reworded for the company
    otherwise; each value filled into a "{}" is shown as it is (a milestone's
    label, an invoice number, an amount, a typed event)."""
    pieces = template.split("{}")
    out: list = [keeping_invoice_words(pieces[0])]
    for value, prose in zip(values, pieces[1:]):
        out.append(value if isinstance(value, Sentence) else AsWritten(str(value)))
        out.append(keeping_invoice_words(prose))
    return Sentence(*out)


def _refuse_invoiced(m: BillingMilestone, action: str) -> None:
    inv = _live_invoice(m)
    if inv is not None:
        raise HTTPException(
            status_code=409,
            detail=_says(
                "{} is on invoice {} and cannot be "
                + action
                + ". Void the invoice first.",
                _label(m),
                inv.invoice_number,
            ),
        )


def _same_measure(m: BillingMilestone, line) -> bool:
    if line.is_taxable is not None and line.is_taxable != bool(m.is_taxable):
        return False
    if line.percent is not None:
        return m.percent is not None and Decimal(str(m.percent)) == line.percent
    return m.percent is None and _q(m.amount) == _q(line.amount)


def set_milestones(db: Session, s: BillingSchedule, lines) -> None:
    """Make the schedule's milestones the list sent: a line with an id is
    that milestone edited, one without is new, and a milestone left out is
    removed. A milestone on an invoice keeps its description, amount and
    Taxable box and is never removed. A line sent without `is_taxable` is
    not taxable when new and keeps its setting when it is not."""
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
            # deleted through the session, so the audit log (and the
            # schedule's Activity) has the milestone removed, with what it
            # was; an orphan left for the cascade was logged as an update
            db.delete(m)
            s.milestones.remove(m)
    db.flush()
    total = _q(s.total_amount)
    for n, line in enumerate(lines, start=1):
        m = have.get(line.id) if line.id is not None else None
        if m is None:
            m = BillingMilestone(description=line.description, is_taxable=False)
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
        if line.is_taxable is not None:
            m.is_taxable = line.is_taxable
    settle_percents(s)
    db.flush()


def follow_po_value(s: BillingSchedule) -> None:
    """The PO value changed: each percent milestone not yet on an invoice is
    its share of the new value. One on an invoice keeps what was billed."""
    total = _q(s.total_amount)
    for m in s.milestones:
        if m.percent is not None and _live_invoice(m) is None:
            m.amount = _amount_for(total, m.percent, None)
    settle_percents(s)


def check_within_po_value(s: BillingSchedule) -> None:
    """The milestones never add up to more than the PO value."""
    total = _q(s.total_amount)
    scheduled = sum((_q(m.amount) for m in s.milestones), _ZERO)
    for m in s.milestones:
        if _q(m.amount) <= _ZERO:
            raise HTTPException(
                status_code=422,
                detail=_says(
                    "{} comes to {}; a milestone's amount is more than zero.",
                    _label(m),
                    _money(m.amount),
                ),
            )
    if scheduled > total:
        raise HTTPException(
            status_code=422,
            detail=_says(
                "The milestones add up to {}, more than the PO value of {}.",
                _money(scheduled),
                _money(total),
            ),
        )


def get_milestone(s: BillingSchedule, milestone_id: int) -> BillingMilestone:
    for m in s.milestones:
        if m.id == milestone_id:
            return m
    raise HTTPException(status_code=404, detail="Milestone not found")


def complete_milestone(m: BillingMilestone, on: Optional[date]) -> None:
    """Record the day the milestone's event happened: it is ready to invoice.
    A day that has not come yet is refused: the event has not happened."""
    _refuse_invoiced(m, "changed")
    today = date.today()
    if on is not None and on > today:
        raise HTTPException(
            status_code=422,
            detail=_says(
                "{} cannot be marked complete on {}: that day has not come yet. "
                "Give the day it was reached, today or earlier.",
                _label(m),
                on.isoformat(),
            ),
        )
    m.completed_on = on or today


def reopen_milestone(m: BillingMilestone) -> None:
    """Take back a completion recorded by mistake."""
    _refuse_invoiced(m, "reopened")
    if m.completed_on is None:
        raise HTTPException(
            status_code=409, detail=_says("{} is not marked complete.", _label(m))
        )
    m.completed_on = None


def refuse_delete(s: BillingSchedule) -> None:
    for m in s.milestones:
        inv = _live_invoice(m)
        if inv is not None:
            raise HTTPException(
                status_code=409,
                detail=_says(
                    "This billing schedule has milestones on invoices "
                    "(invoice {}) and cannot be deleted. Void those invoices "
                    "first.",
                    inv.invoice_number,
                ),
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
    limit, sales tax and numbering as on any invoice). Its line is taxable
    only when the milestone's Taxable box is ticked: the amount is before
    tax, and a taxable milestone's invoice adds the tax on top."""
    from app.models.contacts import Customer
    from app.routes.invoices import crud
    from app.schemas.invoices import InvoiceCreate, InvoiceLineCreate
    from app.services.settings_service import get_setting_raw

    # Two requests for one milestone wait their turn here, and the second
    # reads what the first one did.
    m = (
        db.query(BillingMilestone)
        .filter(BillingMilestone.id == m.id)
        .with_for_update()
        .populate_existing()
        .one()
    )
    status = milestone_status(m)
    if status in ("invoiced", "paid"):
        raise HTTPException(
            status_code=409,
            detail=_says(
                "{} is already on invoice {}. A milestone is invoiced once.",
                _label(m),
                m.invoice.invoice_number,
            ),
        )
    if status != "ready":
        if m.event:
            # the event as it was typed
            waits = _says(
                "{} waits on {}. Mark it complete before invoicing it.",
                _label(m),
                m.event,
            )
        elif m.due_date is not None:
            waits = _says(
                "{} is not due until {}. Mark it complete to invoice it sooner.",
                _label(m),
                m.due_date.isoformat(),
            )
        else:
            waits = _says(
                "{} is not marked complete. Mark it complete before invoicing it.",
                _label(m),
            )
        raise HTTPException(status_code=409, detail=waits)
    # The schedule never bills past the PO value (a save checks the
    # milestones; a void can bring one back at a larger share of a PO value
    # raised since).
    billed = sum(
        (_q(o.amount) for o in s.milestones if _live_invoice(o) is not None), _ZERO
    )
    if billed + _q(m.amount) > _q(s.total_amount):
        raise HTTPException(
            status_code=409,
            detail=_says(
                "Invoicing {} for {} would take this schedule to {} invoiced, "
                "more than the PO value of {}. Change the milestones or the PO "
                "value first.",
                _label(m),
                _money(m.amount),
                _money(billed + _q(m.amount)),
                _money(s.total_amount),
            ),
        )
    job = s.job
    customer = db.get(Customer, job.customer_id)
    terms = (
        (customer.terms if customer else None)
        or get_setting_raw(db, "default_terms")
        or "Net 30"
    ).strip()
    schedule_id, milestone_id = s.id, m.id
    count = len(s.milestones)
    label = _label(m)
    resp = crud.post_invoice(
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
                    is_taxable=bool(m.is_taxable),
                )
            ],
        ),
        db,
    )
    # The invoice path committed, which let go of the milestone: take it
    # again and link it only if it is still free. Another request that
    # billed it meanwhile keeps it, and this invoice is voided, so one
    # milestone is never left on two invoices.
    m = (
        db.query(BillingMilestone)
        .filter(BillingMilestone.id == milestone_id)
        .with_for_update()
        .populate_existing()
        .one_or_none()
    )
    linked = m is not None and m.invoice_id is None
    if linked:
        m.invoice_id = resp.id
        db.flush()
    if not linked:
        from app.routes.invoices.lifecycle import void_invoice_unchecked

        db.rollback()
        void_invoice_unchecked(resp.id, db)
        m = db.get(BillingMilestone, milestone_id)
        other = _live_invoice(m) if m is not None else None
        made = f"{document_label(resp, terms_from_db(db))} {resp.invoice_number}"
        raise HTTPException(
            status_code=409,
            detail=(
                _says("{} was invoiced by someone else just now", label)
                + (
                    _says(", on invoice {}", other.invoice_number)
                    if other is not None
                    else ""
                )
                # the made document by its printed name, as it is
                + _says(
                    ". {}, made here for it, was voided. A milestone is "
                    "invoiced once.",
                    made,
                )
            ),
        )
    return db.get(BillingSchedule, schedule_id), m, resp


def release_invoice(db: Session, invoice) -> None:
    """An invoice was voided: the milestone it billed is ready to invoice
    again. A percent milestone kept what was billed while it was on the
    invoice; free again, it is its share of the PO value as it is now."""
    for m in db.query(BillingMilestone).filter(
        BillingMilestone.invoice_id == invoice.id
    ):
        m.invoice_id = None
        if m.percent is not None:
            s = m.schedule
            m.amount = _amount_for(_q(s.total_amount), m.percent, None)
            settle_percents(s)


def milestone_of_invoice(db: Session, invoice_id: int) -> Optional[BillingMilestone]:
    return (
        db.query(BillingMilestone)
        .filter(BillingMilestone.invoice_id == invoice_id)
        .first()
    )


def refuse_invoice_edit(db: Session, invoice, data) -> None:
    """A milestone's invoice is what the schedule billed: its lines, its
    customer and its job stay as billed, so the schedule's invoiced and left
    to bill stay true and it cannot bill past the PO value. A line's taxable
    state is part of its lines: it follows the milestone. The dates, terms,
    notes and the rest edit as on any invoice. The invoice form sends every
    line as stored: the same lines are no change, and a line sent without
    its tax box keeps the one it has."""
    m = milestone_of_invoice(db, invoice.id)
    if m is None:
        return
    sent = set(data.model_fields_set)
    changed = (
        data.customer_id is not None and data.customer_id != invoice.customer_id
    ) or ("job_id" in sent and data.job_id != invoice.job_id)
    if not changed and data.lines is not None:
        stored = list(invoice.lines)
        for line, kept in zip(data.lines, stored):
            if line.is_taxable is None:
                line.is_taxable = bool(kept.is_taxable)

        def billed(ln):
            return (
                ln.item_id,
                _q(Decimal(str(ln.quantity)) * Decimal(str(ln.rate))),
                ln.description or "",
                ln.job_id,
                bool(ln.is_taxable),
            )

        changed = [billed(ln) for ln in data.lines] != [
            billed(ln) for ln in invoice.lines
        ]
    if changed:
        raise HTTPException(
            status_code=409,
            detail=_says(
                "This invoice bills {} of the job's billing schedule, so its "
                "lines, customer and job stay as billed. To change them, void "
                "the invoice, change the milestone on the billing schedule and "
                "invoice it again. The dates, terms and notes can be edited "
                "here.",
                _label(m),
            ),
        )


# ── Output ─────────────────────────────────────────────────────────────────


def approved_change_orders(db: Session, job: Optional[Job]) -> list[dict]:
    """The job's approved owner change orders that move the contract, for
    reference beside the schedule: number, title, description, the day it
    was approved and its amount. They are billed on their own invoices, so
    none of them is in the schedule's figures."""
    if job is None:
        return []
    from app.models.change_orders import ChangeOrder
    from app.services.change_orders import co_totals

    cos = (
        db.query(ChangeOrder)
        .filter(
            ChangeOrder.job_id == job.id,
            ChangeOrder.kind == "owner",
            ChangeOrder.status == "approved",
            ChangeOrder.funding == "contract",
        )
        .all()
    )
    cos.sort(key=lambda c: (c.approved_on or c.date or date.min, c.id))
    return [
        {
            "id": co.id,
            "number": co.number,
            "title": co.title,
            "description": co.description,
            "approved_on": co.approved_on,
            "amount": float(co_totals(co, job)["sell_total"]),
        }
        for co in cos
    ]


def list_schedules(
    db: Session, job_id: Optional[int] = None, status: Optional[str] = None
) -> list[dict]:
    """Billing schedules as the API lists them, newest first: one job's, or
    every job's; `status` keeps the schedules with a milestone in that
    status (ready is what can be invoiced now)."""
    q = db.query(BillingSchedule)
    if job_id is not None:
        q = q.filter(BillingSchedule.job_id == job_id)
    found = [schedule_out(db, s) for s in q.order_by(BillingSchedule.id.desc()).all()]
    if status:
        found = [
            s for s in found if any(m["status"] == status for m in s["milestones"])
        ]
    return found


def ready_to_invoice(db: Session) -> dict:
    """Every milestone ready to invoice and not yet invoiced, on every job,
    the longest waiting first: its customer, job, PO number, description,
    amount and the day it became ready. Read through the list's own
    status=ready filter."""
    items = []
    for s in list_schedules(db, status="ready"):
        for m in s["milestones"]:
            if m["status"] != "ready":
                continue
            items.append(
                {
                    "schedule_id": s["id"],
                    "job_id": s["job_id"],
                    "job": s["job_name"],
                    "customer": s["customer_name"],
                    "po_number": s["po_number"],
                    "milestone_id": m["id"],
                    "line_no": m["line_no"],
                    "milestone": m["description"],
                    "amount": m["amount"],
                    "ready_on": m["ready_on"].isoformat() if m["ready_on"] else None,
                }
            )
    items.sort(key=lambda r: (r["ready_on"] or "", r["schedule_id"], r["line_no"]))
    total = sum((Decimal(str(r["amount"])) for r in items), _ZERO)
    return {"count": len(items), "total": float(_q(total)), "items": items}


def schedule_out(db: Session, s: BillingSchedule) -> dict:
    """The schedule as the API returns it: its milestones with their status
    and invoice, the running totals, whether it is complete, and the job's
    approved change orders (outside the figures)."""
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
                "ready_on": ready_on(m, today),
                "is_taxable": bool(m.is_taxable),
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
        "status": schedule_status(rows),
        "milestones": rows,
        "change_orders": approved_change_orders(db, job),
    }
