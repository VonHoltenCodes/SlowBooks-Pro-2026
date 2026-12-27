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
lease (``set_up_billing``) and tied to it. The recurring run asks
``price_installment`` before each installment of such a schedule, which
puts the rent in effect on the installment's date on its rent line: a rent
step takes effect on its own, and the schedule's form shows the rent being
billed now. Nothing here posts.
"""

from __future__ import annotations

import csv
import io
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterable, Optional

from dateutil.relativedelta import relativedelta
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.contacts import Customer
from app.models.items import Item
from app.models.leases import LEASE_TYPES, Lease, LeaseRentStep
from app.models.recurring import RecurringInvoice, RecurringInvoiceLine
from app.services.accounting import _q

ZERO = Decimal("0")
CENT = Decimal("0.01")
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
    if lease.end_date is not None and lease.end_date < lease.start_date:
        raise HTTPException(
            status_code=422, detail="The lease can't end before it starts."
        )
    if lease.move_out_date is not None and lease.move_out_date < lease.start_date:
        raise HTTPException(
            status_code=422,
            detail="The move-out date can't be before the lease starts.",
        )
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


def lease_out(db: Session, lease: Lease, on: date, balance=None) -> dict:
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
        "annual_rent_per_sf": (
            (annual / sf).quantize(CENT, rounding=ROUND_HALF_UP) if sf else None
        ),
        "monthly_recoveries": _q(lease.monthly_recoveries),
        "security_deposit": _q(lease.security_deposit),
        "next_step_date": nxt.effective_date if nxt else None,
        "next_step_rent": _q(nxt.monthly_rent) if nxt else None,
        "months_remaining": months_remaining(lease, on),
        "balance": _q(balance) if balance is not None else None,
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
    balances = tenant_balances(db, [le.customer_id for le in leases], as_of)
    rows = [
        lease_out(db, le, as_of, balances.get(le.customer_id, ZERO)) for le in leases
    ]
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
    # the balance is owed whether or not the tenant is still in
    out["balance"] = sum((r["balance"] or ZERO for r in rows), ZERO)
    out["leases_in_place"] = len(in_place)
    out["leases_upcoming"] = sum(1 for r in rows if r["status"] == "upcoming")
    out["holding_over"] = sum(1 for r in in_place if r["status"] == "holdover")
    out["month_to_month"] = sum(
        1 for r in in_place if r["status"] in ("month_to_month", "holdover")
    )
    sf = out["square_feet"]
    out["annual_rent_per_sf"] = (
        (out["annual_rent"] / sf).quantize(CENT, rounding=ROUND_HALF_UP) if sf else None
    )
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


def _first_of_next_month(on: date) -> date:
    return (on.replace(day=1) + relativedelta(months=1)).replace(day=1)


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
    schedule brought in step instead. Rent is billed without sales tax; a company that must tax
    rent ticks the line on the schedule. `first_due` defaults to the later
    of the lease start and the first of next month."""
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
            first_due = max(lease.start_date, _first_of_next_month(date.today()))
        if first_due < lease.start_date:
            raise HTTPException(
                status_code=422,
                detail=f"The first bill ({_day(first_due)}) can't be dated before "
                f"the lease starts ({_day(lease.start_date)}).",
            )
        if lease.move_out_date is not None and first_due > lease.move_out_date:
            raise HTTPException(
                status_code=409,
                detail=f"The tenant moved out on {_day(lease.move_out_date)}, before "
                f"the first bill ({_day(first_due)}), so there is nothing to bill.",
            )
        rec = RecurringInvoice(
            customer_id=lease.customer_id,
            frequency="monthly",
            start_date=first_due,
            next_due=first_due,
            terms=terms,
            payment_term_id=picked_term_id(db, terms, None),
            tax_rate=0,
            notes=_billing_note(lease.unit),
            is_active=True,
        )
        db.add(rec)
        lease.recurring_invoice = rec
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
    dated the old start is dated the new one."""
    rec = lease.recurring_invoice
    if rec is None:
        return
    ended = billing_state(lease) == "ended"
    first = not rec.invoices_created
    if rec.next_due < lease.start_date or (first and rec.next_due == start_before):
        rec.next_due = lease.start_date
        if first:
            rec.start_date = lease.start_date
    rec.customer_id = lease.customer_id
    rec.end_date = lease.move_out_date
    if ended and billing_state(lease) != "ended":
        rec.is_active = True
    _set_lines(rec, lease, rec.next_due)


def _billing_note(unit: Optional[str]) -> str:
    where = f" — {unit}" if unit else ""
    return f"Lease{where}"


def _rent_words(unit: Optional[str]) -> str:
    return RENT_LINE + (f" — {unit}" if unit else "")


def _set_lines(rec: RecurringInvoice, lease: Lease, on: date) -> None:
    """The schedule's lines as the lease bills on `on`. The lease writes two
    lines and knows them by their role, not by their item: a changed item
    changes its line, a cleared one takes the line away, and neither is ever
    there twice. Lines the bookkeeper added stay as they are, and so do the
    words and the sales tax tick on the lease's own."""
    wanted = (
        (
            "rent",
            lease.rent_item_id,
            rent_on(lease, max(on, lease.start_date)),
            _rent_words(lease.unit),
        ),
        (
            "recoveries",
            lease.recoveries_item_id if _q(lease.monthly_recoveries) > 0 else None,
            _q(lease.monthly_recoveries),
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
    lease = db.get(Lease, rec.lease_id)
    if lease is None or lease.customer_id != rec.customer_id:
        raise NotItsLease(
            "It was set up from a lease that is no longer this customer's. Set "
            "up billing on the tenant's own lease, and delete or pause this "
            "schedule."
        )
    return lease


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


def price_installment(
    db: Session, rec: RecurringInvoice, lease: Lease, on: date
) -> bool:
    """Before the recurring run makes an installment of a lease's schedule:
    put what the lease bills on `on` on its lines, so a rent step bills from
    its date. True when a line changed (the caller commits it)."""

    def shown():
        return [
            (ln.lease_role, ln.item_id, ln.quantity, _q(ln.rate), ln.description)
            for ln in rec.lines
        ]

    before = shown()
    _set_lines(rec, lease, on)
    return shown() != before
