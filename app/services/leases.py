"""Leases and the rent roll: what each tenant pays, for how long, and what
the property brings in.

A property is a customer and each tenant a sub-customer under it (#638); a
lease is the agreement with one tenant (app/models/leases.py). Everything a
landlord asks of a rent roll is read here from the leases, their rent steps
and the tenants' balances, as of a date, and nothing is stored:

* ``rent_on`` is the base rent in effect on a date: the lease's starting
  rent, or the latest rent step on or before the date.
* ``status_on`` names where the lease stands on a date: upcoming (signed,
  not started), active (inside its term), month to month (no end date),
  holding over (the term ended and the tenant is still in, so the lease is
  billed month to month until a move-out date ends it) or moved out.
* ``rent_roll`` is the report: one row a lease, grouped by property, with
  the in-place totals, the weighted average lease term remaining (WALT) and
  each tenant's balance as of the date.

A lease's monthly bill is an ordinary recurring invoice set up from the
lease (``set_up_billing``) and tied to it. The recurring run asks ``bill_on``
what each installment of such a schedule covers and comes to: a calendar
month, by the day where the tenant has the space for part of it or the rent
changes inside it. ``Lease.billed_through`` keeps the last day billed, so no
day is billed twice. Nothing here posts.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from types import SimpleNamespace
from typing import Iterable, Optional

from dateutil.relativedelta import relativedelta
from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.contacts import Customer
from app.models.items import Item
from app.models.leases import LEASE_TYPES, Lease, LeaseRentStep
from app.models.recurring import RecurringInvoice, RecurringInvoiceLine
from app.services.accounting import _q

ZERO = Decimal("0")
TENTH = Decimal("0.1")

TYPE_LABELS = {
    "gross": "Gross",
    "modified_gross": "Modified gross",
    "nnn": "Triple net (NNN)",
}
assert tuple(TYPE_LABELS) == LEASE_TYPES

STATUS_LABELS = {
    "upcoming": "Upcoming",
    "active": "Active",
    "month_to_month": "Month to month",
    "holdover": "Holding over",
    "ended": "Moved out",
}
# The statuses a tenant is in the space and paying: the rent roll's in-place
# totals count these
IN_PLACE = ("active", "month_to_month", "holdover")

RENT_LINE = "Rent"
RECOVERIES_LINE = "Recoveries (CAM, taxes, insurance)"


# ---------------------------------------------------------------------------
# Reading a lease on a date
# ---------------------------------------------------------------------------


def rent_on(lease: Lease, on: date) -> Decimal:
    """The base rent a month in effect on `on`: the latest rent step dated
    on or before it, or the lease's starting rent."""
    rent = _q(lease.monthly_rent)
    for step in sorted(lease.steps, key=lambda s: s.effective_date):
        if step.effective_date <= on:
            rent = _q(step.monthly_rent)
        else:
            break
    return rent


def next_step_after(lease: Lease, on: date) -> Optional[LeaseRentStep]:
    """The first rent step after `on`, if the lease has one."""
    for step in sorted(lease.steps, key=lambda s: s.effective_date):
        if step.effective_date > on:
            return step
    return None


def status_on(lease: Lease, on: date) -> str:
    if lease.move_out_date is not None and lease.move_out_date <= on:
        return "ended"
    if lease.start_date > on:
        return "upcoming"
    if lease.end_date is None:
        return "month_to_month"
    if lease.end_date >= on:
        return "active"
    return "holdover"


def months_remaining(lease: Lease, on: date) -> Optional[Decimal]:
    """Months left in the term on `on`, to a tenth (a lease ending in 45
    days has 1.5); None when there is no term left to count (month to month,
    holdover, moved out). An upcoming lease counts from its start."""
    status = status_on(lease, on)
    if status not in ("active", "upcoming") or lease.end_date is None:
        return None
    start = max(on, lease.start_date)
    # the term runs through its end date: a lease ending Dec 31 has a whole
    # month left on Dec 1
    end = lease.end_date + timedelta(days=1)
    delta = relativedelta(end, start)
    whole = delta.years * 12 + delta.months
    after = start + relativedelta(months=whole)
    month_days = ((after + relativedelta(months=1)) - after).days
    fraction = Decimal((end - after).days) / Decimal(month_days)
    return (Decimal(whole) + fraction).quantize(TENTH, rounding=ROUND_HALF_UP)


def property_of(customer: Optional[Customer]) -> tuple[Optional[int], str]:
    """The property a tenant is under: its parent customer. A tenant with no
    parent is its own property (a single-tenant building billed by its
    tenant's name)."""
    if customer is None:
        return None, "(No tenant)"
    if customer.parent_customer_id and customer.parent is not None:
        return customer.parent.id, customer.parent.name
    return customer.id, customer.name


# ---------------------------------------------------------------------------
# Saving a lease
# ---------------------------------------------------------------------------


def _item(db: Session, item_id: Optional[int], label: str) -> Optional[Item]:
    if item_id is None:
        return None
    item = db.get(Item, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail=f"{label} item not found")
    if item.is_active is False:
        raise HTTPException(
            status_code=409,
            detail=f'The {label.lower()} item "{item.name}" is inactive. '
            "Make it active again or pick another.",
        )
    return item


def check_lease(db: Session, lease: Lease) -> None:
    """Refuse what a lease cannot be: a tenant or item that is not there, a
    term ending before it starts, a move-out before the start."""
    customer = db.get(Customer, lease.customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Tenant (customer) not found")
    check_dates(lease)
    _item(db, lease.rent_item_id, "Rent")
    _item(db, lease.recoveries_item_id, "Recoveries")
    if (
        lease.recoveries_item_id is not None
        and lease.recoveries_item_id == lease.rent_item_id
    ):
        raise HTTPException(
            status_code=422,
            detail="Recoveries are billed on an item of their own, not the "
            "rent item, so each bill's rent line can follow the rent steps.",
        )


def check_dates(lease: Lease) -> None:
    if lease.end_date is not None and lease.end_date < lease.start_date:
        raise HTTPException(
            status_code=422, detail="The lease can't end before it starts."
        )
    if lease.move_out_date is not None and lease.move_out_date < lease.start_date:
        raise HTTPException(
            status_code=422,
            detail="The move-out date can't be before the lease starts.",
        )


def set_steps(lease: Lease, steps: Iterable) -> None:
    """Replace the lease's rent steps with `steps` (each with
    effective_date and monthly_rent). A step on or before the start date
    would hide the starting rent, and two steps on one date can't both
    apply."""
    wanted: dict = {}
    for s in steps:
        if s.effective_date in wanted:
            raise HTTPException(
                status_code=422,
                detail=f"Two rent steps on {s.effective_date.isoformat()}.",
            )
        wanted[s.effective_date] = _q(s.monthly_rent)
    _check_step_dates(lease, wanted)
    # A step kept on its date is the same row (the date is unique per lease,
    # and a delete is flushed after an insert)
    have = {s.effective_date: s for s in lease.steps}
    for d, step in have.items():
        if d not in wanted:
            lease.steps.remove(step)
    for d, amt in sorted(wanted.items()):
        if d in have:
            have[d].monthly_rent = amt
        else:
            lease.steps.append(LeaseRentStep(effective_date=d, monthly_rent=amt))


def check_steps(lease: Lease) -> None:
    """The lease's own steps still fall after its start (a start moved
    later)."""
    _check_step_dates(lease, [s.effective_date for s in lease.steps])


def _check_step_dates(lease: Lease, dates) -> None:
    for d in sorted(dates):
        if d <= lease.start_date:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"A rent step on {d.isoformat()} is not after the lease "
                    f"start ({lease.start_date.isoformat()}). The starting "
                    "rent is the lease's monthly rent."
                ),
            )


# ---------------------------------------------------------------------------
# One lease, as the API and the rent roll show it
# ---------------------------------------------------------------------------


# How a lease's monthly bill stands, in the words the lists show
BILLING_LABELS = {
    "none": "Not billed",
    "active": "Monthly",
    "waiting": "Waiting for an item",
    "paused": "Paused",
    "ended": "Ended",
}


def billing_state(lease: Lease) -> str:
    rec = lease.recurring_invoice
    if rec is None:
        return "none"
    if rec.end_date is not None and rec.next_due > rec.end_date:
        return "ended"
    if not rec.is_active:
        return "paused"
    return "waiting" if cannot_bill(lease) else "active"


def lease_out(db: Session, lease: Lease, on: date, balances) -> dict:
    customer = lease.customer
    prop_id, prop_name = property_of(customer)
    status = status_on(lease, on)
    rent = rent_on(lease, max(on, lease.start_date))
    sf = Decimal(str(lease.square_feet)) if lease.square_feet else None
    annual = rent * 12
    nxt = next_step_after(lease, on)
    rec = lease.recurring_invoice
    billing = billing_state(lease)
    return {
        "id": lease.id,
        "customer_id": lease.customer_id,
        "tenant_name": customer.name if customer else None,
        "property_id": prop_id,
        "property_name": prop_name,
        "unit": lease.unit,
        "square_feet": sf,
        "lease_type": lease.lease_type,
        "lease_type_label": TYPE_LABELS.get(lease.lease_type, lease.lease_type),
        "start_date": lease.start_date,
        "end_date": lease.end_date,
        "move_out_date": lease.move_out_date,
        "status": status,
        "status_label": STATUS_LABELS[status],
        "monthly_rent": _q(lease.monthly_rent),
        "current_rent": rent,
        "annual_rent": annual,
        "annual_rent_per_sf": (_q(annual / sf) if sf else None),
        "monthly_recoveries": _q(lease.monthly_recoveries),
        "security_deposit": _q(lease.security_deposit),
        "next_step_date": nxt.effective_date if nxt else None,
        "next_step_rent": _q(nxt.monthly_rent) if nxt else None,
        "months_remaining": months_remaining(lease, on),
        "balance": _q(balances[0]),
        "tenant_balance": _q(balances[1]),
        "prorate": lease.prorate,
        "billed_through": lease.billed_through,
        "rent_item_id": lease.rent_item_id,
        "recoveries_item_id": lease.recoveries_item_id,
        "recurring_invoice_id": rec.id if rec else None,
        "billing_state": billing,
        "billing_state_label": BILLING_LABELS[billing],
        "billing_active": billing in ("active", "waiting"),
        "billing_next_due": (
            rec.next_due if billing not in ("none", "ended") else None
        ),
        "billing_problem": cannot_bill(lease) if rec else None,
        "unbilled": unbilled_words(lease),
        "notes": lease.notes,
        "steps": [
            {"effective_date": s.effective_date, "monthly_rent": _q(s.monthly_rent)}
            for s in sorted(lease.steps, key=lambda s: s.effective_date)
        ],
    }


def tenant_balances(db: Session, customer_ids, as_of: date) -> dict:
    """What each tenant owed on `as_of`, read as the A/R Aging reads it."""
    from app.services.contact_balances import customer_balances

    ids = list(dict.fromkeys(customer_ids))
    if not ids:
        return {}
    return customer_balances(db, ids, as_of=as_of)


def lease_balances(db: Session, leases: Iterable[Lease], as_of: date) -> dict:
    """What is owed on each lease on `as_of`, by lease id: the balance to
    show on it, and the tenant's whole balance. With one lease they are the
    same. A tenant with several has each show what is open on its own
    invoices, the ones its schedule made; what else the tenant owes, or has
    paid ahead, is on none of them."""
    leases = list(leases)
    tenants = {le.customer_id for le in leases}
    whole = tenant_balances(db, tenants, as_of)
    several = {
        cid
        for (cid,) in db.query(Lease.customer_id)
        .group_by(Lease.customer_id)
        .having(func.count(Lease.id) > 1)
        if cid in tenants
    }
    own: dict = {}
    if several:
        from app.services.open_balances import open_invoices_as_of

        for inv, owed in open_invoices_as_of(db, as_of):
            if inv.customer_id in several and inv.recurring_invoice_id is not None:
                key = inv.recurring_invoice_id
                own[key] = own.get(key, ZERO) + owed
    out = {}
    for le in leases:
        owes = whole.get(le.customer_id, ZERO)
        if le.customer_id in several:
            rec = le.recurring_invoice
            out[le.id] = (own.get(rec.id, ZERO) if rec else ZERO, owes)
        else:
            out[le.id] = (owes, owes)
    return out


def list_leases(
    db: Session,
    as_of: date,
    customer_id: Optional[int] = None,
    property_id: Optional[int] = None,
    status: Optional[str] = None,
) -> list[dict]:
    q = db.query(Lease)
    if customer_id is not None:
        q = q.filter(Lease.customer_id == customer_id)
    leases = q.all()
    balances = lease_balances(db, leases, as_of)
    rows = [lease_out(db, le, as_of, balances[le.id]) for le in leases]
    if property_id is not None:
        rows = [r for r in rows if r["property_id"] == property_id]
    if status is not None:
        rows = [r for r in rows if r["status"] == status]
    rows.sort(
        key=lambda r: (
            (r["property_name"] or "").lower(),
            (r["unit"] or "").lower(),
            (r["tenant_name"] or "").lower(),
        )
    )
    return rows


# ---------------------------------------------------------------------------
# The rent roll
# ---------------------------------------------------------------------------

_SUMMED = (
    "square_feet",
    "current_rent",
    "annual_rent",
    "monthly_recoveries",
    "security_deposit",
    "balance",
)


def _totals(rows: list[dict]) -> dict:
    in_place = [r for r in rows if r["status"] in IN_PLACE]
    out = {k: ZERO for k in _SUMMED}
    for r in in_place:
        for k in _SUMMED:
            if r[k] is not None:
                out[k] += r[k]
    # the balance is owed whether or not the tenant is still in, and by the
    # tenant, once, however many leases they have
    owed = {r["customer_id"]: r["tenant_balance"] for r in rows}
    out["balance"] = sum(owed.values(), ZERO)
    out["other_balance"] = out["balance"] - sum((r["balance"] for r in rows), ZERO)
    out["leases_in_place"] = len(in_place)
    out["leases_upcoming"] = sum(1 for r in rows if r["status"] == "upcoming")
    out["holding_over"] = sum(1 for r in in_place if r["status"] == "holdover")
    out["month_to_month"] = sum(
        1 for r in in_place if r["status"] in ("month_to_month", "holdover")
    )
    sf = out["square_feet"]
    # only the rent of leases whose square feet are known: the rest have
    # nothing to divide by, and counting it overstated the figure
    measured = sum((r["annual_rent"] for r in in_place if r["square_feet"]), ZERO)
    out["annual_rent_per_sf"] = _q(measured / sf) if sf else None
    # Weighted average lease term remaining, in years, weighted by annual
    # rent, over the in-place leases that have a term (a month-to-month
    # tenant has none to weigh)
    termed = [
        r for r in in_place if r["months_remaining"] is not None and r["annual_rent"]
    ]
    weight = sum((r["annual_rent"] for r in termed), ZERO)
    out["walt_years"] = (
        (
            sum((r["annual_rent"] * r["months_remaining"] for r in termed), ZERO)
            / weight
            / 12
        ).quantize(TENTH, rounding=ROUND_HALF_UP)
        if weight
        else None
    )
    return out


def rent_roll(
    db: Session,
    as_of: date,
    property_id: Optional[int] = None,
    include_ended: bool = False,
    expiring_within_days: Optional[int] = None,
) -> dict:
    """The rent roll on `as_of`: every lease not moved out (or every lease,
    with include_ended), grouped by property, each with the rent in effect
    that day, its next rent step, the months left in its term and what the
    tenant owed. `expiring_within_days` keeps the leases whose term ends
    within that many days of the date. The totals count the tenants in place
    (active, month to month, holdover); an upcoming lease is listed and
    counted apart."""
    rows = list_leases(db, as_of, property_id=property_id)
    if not include_ended:
        rows = [r for r in rows if r["status"] != "ended"]
    if expiring_within_days is not None:
        last = as_of + timedelta(days=expiring_within_days)
        rows = [
            r
            for r in rows
            if r["end_date"] is not None and as_of <= r["end_date"] <= last
        ]
    groups: dict = {}
    for r in rows:
        key = (r["property_name"] or "", r["property_id"])
        groups.setdefault(key, []).append(r)
    properties = [
        {
            "property_id": pid,
            "property_name": name,
            "leases": group,
            "totals": _totals(group),
        }
        for (name, pid), group in sorted(
            groups.items(), key=lambda kv: kv[0][0].lower()
        )
    ]
    return {
        "as_of": as_of,
        "expiring_within_days": expiring_within_days,
        "properties": properties,
        "totals": _totals(rows),
    }


# What tenants with more than one lease owe outside the ones listed
OTHER_BALANCE = "Not on a listed lease"

CSV_COLUMNS = (
    ("Property", "property_name"),
    ("Unit", "unit"),
    ("Tenant", "tenant_name"),
    ("Lease type", "lease_type_label"),
    ("Status", "status_label"),
    ("Square feet", "square_feet"),
    ("Start", "start_date"),
    ("End", "end_date"),
    ("Months remaining", "months_remaining"),
    ("Monthly rent", "current_rent"),
    ("Annual rent", "annual_rent"),
    ("Annual rent / SF", "annual_rent_per_sf"),
    ("Monthly recoveries", "monthly_recoveries"),
    ("Security deposit", "security_deposit"),
    ("Next step", "next_step_date"),
    ("Next step rent", "next_step_rent"),
    ("Balance", "balance"),
)


def rent_roll_csv(report: dict) -> str:
    from app.services.csv_export import _csv_safe

    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow([f"Rent roll as of {report['as_of'].isoformat()}"])
    w.writerow([label for label, _ in CSV_COLUMNS])

    def cell(v):
        if v is None:
            return ""
        if isinstance(v, date):
            return v.isoformat()
        return _csv_safe(str(v))

    for prop in report["properties"]:
        for r in prop["leases"]:
            w.writerow([cell(r[k]) for _, k in CSV_COLUMNS])
    t = report["totals"]
    if t["other_balance"]:
        blank = [""] * (len(CSV_COLUMNS) - 2)
        w.writerow([OTHER_BALANCE, *blank, cell(t["other_balance"])])
    w.writerow(
        [
            "Total in place",
            "",
            f"{t['leases_in_place']} leases",
            "",
            "",
            cell(t["square_feet"]),
            "",
            "",
            cell(t["walt_years"] and f"WALT {t['walt_years']} yrs"),
            cell(t["current_rent"]),
            cell(t["annual_rent"]),
            cell(t["annual_rent_per_sf"]),
            cell(t["monthly_recoveries"]),
            cell(t["security_deposit"]),
            "",
            "",
            cell(t["balance"]),
        ]
    )
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Billing: the lease's recurring invoice
# ---------------------------------------------------------------------------


def _month_end(d: date) -> date:
    return d.replace(day=1) + relativedelta(months=1) - timedelta(days=1)


@dataclass(frozen=True)
class Bill:
    """One monthly bill of a lease: the days it covers and what they come
    to. `next_due` is the date of the bill after it."""

    date: date
    first_day: date
    last_day: date
    rent: Decimal
    recoveries: Decimal
    rent_changes: Optional[date]  # a rent step inside the days covered
    part_month: bool  # billed for its days, not for the whole month

    @property
    def days(self) -> int:
        return (self.last_day - self.first_day).days + 1

    @property
    def month_days(self) -> int:
        return _month_end(self.date).day

    @property
    def total(self) -> Decimal:
        return self.rent + self.recoveries

    @property
    def next_due(self) -> date:
        return self.last_day + timedelta(days=1)


def bill_on(lease: Lease, on: date) -> Bill:
    """The lease's bill dated `on`. A bill is for the calendar month it is
    dated in: from the first of it, or the lease's start, or the day after
    the last one billed (`billed_through`), whichever is latest, so no day is
    billed twice; through the month's end, or the move-out day.

    By the day (`prorate`, the usual), a part-month is the days the tenant
    has the space, the first and the last included, over the days in the
    month, and a term ending part way through a month is billed to its last
    day: a tenant still in after it is billed the rest of that month next.
    A lease that is not prorated owes every month it touches whole."""
    month = on.replace(day=1)
    first = max(month, lease.start_date)
    if lease.billed_through is not None:
        first = max(first, lease.billed_through + timedelta(days=1))
    last = _month_end(on)
    if lease.prorate:
        for end in (lease.move_out_date, lease.end_date):
            if end is not None and first <= end and on <= end:
                last = min(last, end)
    if first > last:  # every day of it is billed: nothing, and on to the next
        return Bill(on, last, last, ZERO, ZERO, None, True)
    steps = [s.effective_date for s in lease.steps if first < s.effective_date <= last]
    return Bill(
        on,
        first,
        last,
        _charge(lease, first, last, lambda day: rent_on(lease, day)),
        _charge(lease, first, last, lambda day: _q(lease.monthly_recoveries)),
        min(steps, default=None) if lease.prorate else None,
        (last - first).days + 1 < _month_end(on).day
        and (lease.prorate or first > max(month, lease.start_date)),
    )


def last_day_owed(lease: Lease) -> Optional[date]:
    """The last day a lease with a move-out date is billed for; None while
    the tenant is in. By the day it is the move-out day. A lease that owes
    whole months owes the one it moves out in, but not a month that only
    begins on the move-out day."""
    out = lease.move_out_date
    if out is None or lease.prorate:
        return out
    if out.day == 1 and out > lease.start_date:
        return out - timedelta(days=1)
    return _month_end(out)


def _charge(lease: Lease, first: date, last: date, monthly) -> Decimal:
    """What `first` to `last`, inside one month, come to at `monthly(day)` a
    month. Counted from the tenant's first day in the month, less what the
    days before `first` came to, so the bills of one month always add up to
    that month's charge to the cent."""
    begins = max(first.replace(day=1), lease.start_date)

    def through(day: date) -> Decimal:
        days = range((day - begins).days + 1)
        owed = sum((monthly(begins + timedelta(days=n)) for n in days), ZERO)
        return _q(owed / _month_end(day).day)

    whole = through(last) if lease.prorate else monthly(begins)
    return whole - through(first - timedelta(days=1))


def _days_words(first: date, last: date) -> str:
    if first == last:
        return _day(first)
    return f"{first:%B} {first.day} to {last.day}, {last.year}"


def installment_lines(rec: RecurringInvoice, bill: Bill) -> list:
    """The lines of one of a lease's invoices: the schedule's, with the
    lease's own at what `bill` comes to and, for a part-month, its days. The
    schedule's stored lines are not touched, so its words stay whole."""
    out = []
    for ln in rec.lines:
        rate, words = ln.rate, ln.description
        if ln.lease_role is not None:
            rate = bill.rent if ln.lease_role == "rent" else bill.recoveries
            said = [_days_words(bill.first_day, bill.last_day)] * bill.part_month
            if ln.lease_role == "rent" and bill.rent_changes:
                said.append(f"rent changes {_day(bill.rent_changes)}")
            if said:
                words = f"{words or ''} ({'; '.join(said)})".strip()
            if not rate:
                continue
        out.append(
            SimpleNamespace(
                item_id=ln.item_id,
                description=words,
                quantity=ln.quantity,
                rate=rate,
                is_taxable=ln.is_taxable,
                line_order=ln.line_order,
            )
        )
    return out


def installment_made(rec: RecurringInvoice, lease: Lease, bill: Bill) -> None:
    """After a bill is claimed, in the same transaction: its days are billed,
    and the schedule shows what the next one comes to."""
    lease.billed_through = bill.last_day
    _set_lines(rec, lease, bill.next_due)


def preview(lease: Lease) -> dict:
    """The first and the last bill of a lease as it stands on the form, for
    the person to read before it is saved. The last is the one with the
    move-out day, or the term's last day; None for month to month."""
    end = last_day_owed(lease) or lease.end_date
    first = bill_on(lease, lease.start_date)
    last = None
    if end is not None and end >= lease.start_date:
        last = bill_on(lease, max(end.replace(day=1), lease.start_date))
    return {"first": first, "last": last}


def _usual_first_bill(lease: Lease, today: date) -> date:
    """The lease's start when it is in this month or ahead; for a tenant
    already in, the coming first of the month (their months before it were
    billed some other way)."""
    this_month = today.replace(day=1)
    if lease.start_date >= this_month:
        return lease.start_date
    return today if today == this_month else this_month + relativedelta(months=1)


def set_up_billing(
    db: Session,
    lease: Lease,
    first_due: Optional[date] = None,
    terms: str = "Due on receipt",
) -> RecurringInvoice:
    """Bill the lease every month: a recurring invoice to the tenant, a rent
    line on the rent item and, with recoveries, a recoveries line, until the
    tenant's move-out. The end of the term does not stop it: a tenant still
    in is holding over and still owes rent. A lease already billed has its
    schedule brought in step instead. Rent is billed without sales tax; a
    company that must tax rent ticks the line on the schedule. `first_due`
    defaults to the lease's start, or the coming first of the month for a tenant already in. The bill
    is for the month it is dated in; months before it are taken as billed
    some other way."""
    from app.services.payment_terms import picked_term_id

    if lease.rent_item_id is None:
        raise HTTPException(
            status_code=422,
            detail="Pick the rent item the lease is billed on before setting "
            "up its billing.",
        )
    if _q(lease.monthly_recoveries) > 0 and lease.recoveries_item_id is None:
        raise HTTPException(
            status_code=422,
            detail="The lease bills recoveries: pick the recoveries item "
            "before setting up its billing.",
        )
    rec = lease.recurring_invoice
    if rec is None:
        if first_due is None:
            first_due = _usual_first_bill(lease, date.today())
        if first_due < lease.start_date:
            raise HTTPException(
                status_code=422,
                detail=f"The first bill ({_day(first_due)}) can't be dated before "
                f"the lease starts ({_day(lease.start_date)}).",
            )
        owed_to = last_day_owed(lease)
        if owed_to is not None and first_due > owed_to:
            raise HTTPException(
                status_code=409,
                detail=f"The tenant moved out on {_day(lease.move_out_date)}, before "
                f"the first bill ({_day(first_due)}), so there is nothing to bill.",
            )
        rec = RecurringInvoice(
            customer_id=lease.customer_id,
            frequency="monthly",
            terms=terms,
            payment_term_id=picked_term_id(db, terms, None),
            tax_rate=0,
            notes=_billing_note(lease.unit),
            is_active=True,
        )
        db.add(rec)
        lease.recurring_invoice = rec
        _start_billing(lease, rec, first_due)
    sync_billing(lease)
    return rec


def sync_billing(lease: Lease, start_before: Optional[date] = None) -> None:
    """Bring a billed lease's schedule in step with it: its tenant, its lines
    at the rent in effect on its next bill, and its end. Only the move-out
    ends it, never the end of the term. One the move-out had ended runs again
    from where it stopped when that date is cleared or moved later: the
    recurring run had made it inactive, and it stayed so. A changed start
    (`start_before`, what it was) takes the next bill with it: never a bill
    dated before the lease starts, and a first bill not yet made that was
    dated the old start follows it, though not back over months already past:
    those would all be billed at once (start_notes says so)."""
    rec = lease.recurring_invoice
    if rec is None:
        return
    ended = billing_state(lease) == "ended"
    first = not rec.invoices_created
    moved = start_before is not None and start_before != lease.start_date
    if first and moved and rec.next_due == start_before:
        later = lease.start_date > start_before
        _start_billing(
            lease,
            rec,
            lease.start_date if later else _usual_first_bill(lease, date.today()),
        )
    elif rec.next_due < lease.start_date:
        rec.next_due = lease.start_date
    rec.customer_id = lease.customer_id
    rec.end_date = last_day_owed(lease)
    if ended and billing_state(lease) != "ended":
        rec.is_active = True
    _set_lines(rec, lease, rec.next_due)


def _start_billing(lease: Lease, rec: RecurringInvoice, first_due: date) -> None:
    """Bill from `first_due`: it covers the month it is in, every bill after
    it is dated the first, and the months before it count as billed."""
    rec.next_due = first_due
    rec.start_date = first_due.replace(day=1)
    before = rec.start_date - timedelta(days=1)
    lease.billed_through = before if before >= lease.start_date else None


def start_notes(lease: Lease, start_before: date) -> list[str]:
    """After the start is moved back: the months before the next bill that
    nothing here will bill."""
    rec = lease.recurring_invoice
    if rec is None or lease.start_date >= start_before:
        return []
    first = start_before if rec.invoices_created else rec.next_due.replace(day=1)
    if first <= lease.start_date:
        return []
    return [
        f"{_day(lease.start_date)} through {_day(first - timedelta(days=1))} is "
        "not billed by the monthly bill. Enter an invoice for those days if the "
        "tenant owes them."
    ]


def _billing_note(unit: Optional[str]) -> str:
    where = f" — {unit}" if unit else ""
    return f"Lease{where}"


def _rent_words(unit: Optional[str]) -> str:
    return RENT_LINE + (f" — {unit}" if unit else "")


def _set_lines(rec: RecurringInvoice, lease: Lease, on: date) -> None:
    """The schedule's lines as the lease's bill dated `on` comes to. The lease writes two
    lines and knows them by their role, not by their item: a changed item
    changes its line, a cleared one takes the line away, and neither is ever
    there twice. Lines the bookkeeper added stay as they are, and so do the
    words and the sales tax tick on the lease's own."""
    bill = bill_on(lease, on)
    wanted = (
        (
            "rent",
            lease.rent_item_id,
            bill.rent,
            _rent_words(lease.unit),
        ),
        (
            "recoveries",
            lease.recoveries_item_id if _q(lease.monthly_recoveries) > 0 else None,
            bill.recoveries,
            RECOVERIES_LINE,
        ),
    )
    for order, (role, item_id, amount, words) in enumerate(wanted):
        line = next((ln for ln in rec.lines if ln.lease_role == role), None)
        if item_id is None:
            if line is not None:
                rec.lines.remove(line)
            continue
        if line is None:
            line = RecurringInvoiceLine(
                lease_role=role,
                description=words,
                is_taxable=False,
                line_order=order,
            )
            rec.lines.append(line)
        line.item_id = item_id
        line.quantity = 1
        line.rate = amount


def term_notes(lease: Lease, state_before: str) -> list[str]:
    """What a changed term or move-out does to the lease's billing, said
    whenever the answer is not simply that it goes on."""
    state = billing_state(lease)
    rec = lease.recurring_invoice
    if state == "none":
        if lease.move_out_date is not None:
            return []
        return [
            "This lease has no monthly bill, so nothing is billed for it. Use "
            "Set up billing on the Leases page to start one."
        ]
    if state == "paused":
        return [
            "This lease's monthly bill is paused, so nothing is billed for it "
            "until it is made Active again under Recurring Invoices."
        ]
    if state_before == "ended" and state != "ended":
        return [
            f"Billing goes on from where it stopped: the next bill is dated "
            f"{_day(rec.next_due)}, and any month since then is billed on the "
            "next run."
        ]
    return []


def _day(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def unbilled_words(lease: Lease) -> Optional[str]:
    """The days between the last bill and the next that no bill will cover:
    a paused schedule skips the months it was paused when it is resumed."""
    if billing_state(lease) in ("none", "ended"):
        return None
    since = lease.start_date
    if lease.billed_through is not None:
        since = max(since, lease.billed_through + timedelta(days=1))
    until = bill_on(lease, lease.recurring_invoice.next_due).first_day
    if until <= since:
        return None
    return (
        f"Not billed: {_day(since)} through {_day(until - timedelta(days=1))}, "
        "while its recurring invoice was paused. Enter an invoice for those "
        "days if the tenant owes them."
    )


def billed_so_far(lease: Lease) -> Optional[Decimal]:
    """What the lease, as it stands, says the days already billed come to;
    None before the first bill. Read before and after an edit, it tells
    whether bills already made still agree with the lease."""
    rec = lease.recurring_invoice
    if rec is None or not rec.invoices_created or lease.billed_through is None:
        return None
    owed, owed_to = ZERO, last_day_owed(lease)
    month = rec.start_date.replace(day=1)
    while month <= lease.billed_through:
        first = max(month, lease.start_date)
        last = min(_month_end(month), lease.billed_through)
        if owed_to is not None:
            last = min(last, owed_to)
        if first <= last:
            owed += _charge(lease, first, last, lambda day: rent_on(lease, day))
            owed += _charge(
                lease, first, last, lambda day: _q(lease.monthly_recoveries)
            )
        month += relativedelta(months=1)
    return owed


def billed_notes(lease: Lease, before: Optional[Decimal]) -> list[str]:
    """An edit that changes what days already billed come to: those bills
    are not changed, and the person is told which way they are out."""
    now = billed_so_far(lease)
    if before is None or now is None or now == before:
        return []
    out = (
        "more than the lease now says. Enter a credit memo"
        if now < before
        else "less than the lease now says. Enter an invoice"
    )
    return [
        f"The bills already made, through {_day(lease.billed_through)}, stay as "
        f"they are, and they come to {out} for the difference if it is owed."
    ]


def rename_unit(lease: Lease, before: Optional[str]) -> None:
    """A changed unit on the rent line and the invoices' note, where they
    still say what the lease wrote."""
    rec = lease.recurring_invoice
    if rec is None:
        return
    for line in rec.lines:
        if line.lease_role == "rent" and line.description == _rent_words(before):
            line.description = _rent_words(lease.unit)
    if rec.notes == _billing_note(before):
        rec.notes = _billing_note(lease.unit)


def carried_roles(rec: RecurringInvoice, lines) -> list:
    """For an edit of the schedule as a recurring invoice, which replaces its
    lines: the role of each line sent. The lease's own lines have to be among
    them with the item and the amount the lease gives; their words and their
    sales tax are the bookkeeper's."""
    roles = [None] * len(lines)
    for own in rec.lines:
        if own.lease_role is None:
            continue
        for i, sent in enumerate(lines):
            if (
                roles[i] is None
                and sent.item_id == own.item_id
                and Decimal(str(sent.quantity)) == own.quantity
                and Decimal(str(sent.rate)) == own.rate
            ):
                roles[i] = own.lease_role
                break
        else:
            raise HTTPException(
                status_code=409,
                detail=f"The {own.lease_role} line comes from the lease this "
                "recurring invoice bills. Change its item or amount on the "
                "lease, under Leases.",
            )
    return roles


def cannot_bill(lease: Lease) -> Optional[str]:
    """Why the lease's next bill can't be made yet: a charge with no item to
    bill it on. The schedule waits on its date, so nothing is lost."""
    if _q(lease.monthly_recoveries) > 0 and lease.recoveries_item_id is None:
        missing = "recoveries"
    elif lease.rent_item_id is None and any(
        _q(r) > 0 for r in (lease.monthly_rent, *(s.monthly_rent for s in lease.steps))
    ):
        missing = "rent"
    else:
        return None
    return (
        f"The lease has {missing} to bill and no {missing} item, so it is not "
        "being billed. Pick the item on the lease; its bills catch up from "
        "where they stopped."
    )


def lease_for_schedule(db: Session, rec: RecurringInvoice) -> Optional[Lease]:
    """The lease `rec` bills, or None for an ordinary schedule. A schedule
    that names a lease it cannot be billing (the lease is gone, or is another
    tenant's) is NotItsLease: billing it on would charge one tenant another's
    rent."""
    if rec.lease_id is None:
        return None
    # as it is now, not as this session read it earlier
    lease = db.get(Lease, rec.lease_id, populate_existing=True)
    if lease is None or lease.customer_id != rec.customer_id:
        raise NotItsLease(NOT_ITS_LEASE)
    return lease


# What a person is told when a schedule's lease is another customer's. The
# sentence is fixed here: what is shown never comes out of an exception.
NOT_ITS_LEASE = (
    "It was set up from a lease that is no longer this customer's. Set "
    "up billing on the tenant's own lease, and delete or pause this "
    "schedule."
)


class NotItsLease(Exception):
    """A schedule and the lease it names do not belong together."""


def made_invoices(db: Session, rec: RecurringInvoice) -> int:
    from app.models.invoices import Invoice

    return db.query(Invoice).filter(Invoice.recurring_invoice_id == rec.id).count()


def refuse_another_tenant(db: Session, lease: Lease, customer_id: int) -> None:
    """A lease that has billed its tenant is theirs: its bills would become
    another tenant's history."""
    rec = lease.recurring_invoice
    if customer_id == lease.customer_id or rec is None:
        return
    if made_invoices(db, rec):
        raise HTTPException(
            status_code=409,
            detail="This lease has already billed its tenant, so it can't be "
            "given to another. Enter this tenant's move-out date, and a new "
            "lease for the next one.",
        )


def refuse_schedule_edit(rec: RecurringInvoice, changes: dict) -> None:
    """Editing a lease's schedule as a recurring invoice: how often it bills
    and when it stops are the lease's."""
    if rec.lease_id is None:
        return
    for key, words in (
        ("frequency", "is billed every month"),
        ("end_date", "is billed until the lease's move-out date"),
    ):
        if key in changes and changes[key] != getattr(rec, key):
            raise HTTPException(
                status_code=409,
                detail=f"This recurring invoice bills a lease, which {words}. "
                "Change the lease instead, under Leases.",
            )
