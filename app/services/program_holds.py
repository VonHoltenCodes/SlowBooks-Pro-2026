# ============================================================================
# Payment holds from the paperwork (#1569): the facts already in the books
# that say a Sub's bill should wait, and the holds SlowBooks Pro suggests or
# places for them.
#
# The facts, for an open bill (unpaid or part paid, with a balance) of a Sub:
#   coi_expired:<date>  the Sub's certificate of insurance expired on <date>
#                       (a date on file that is before today)
#   no_w9               the Sub has no W-9 on file
#   waiver_missing:<id> bill <id> of the same Sub on the same job (or both on
#                       no job) has been paid, and no unconditional lien
#                       waiver received covers it (the bill itself counts:
#                       a part-paid bill waits for its first draw's waiver)
#   joint_check:<id>    lien notice <id>, from a second-tier party (a
#                       supplier or sub-subcontractor of this Sub) on the
#                       bill's job, asks to be paid by joint check
#                       (2.33.1). It stands while the notice keeps its
#                       joint-check mark; a person turns the mark off once
#                       the arrangement is made, or releases the hold.
#
# An unconditional waiver received covers a paid bill when it names that
# bill, or names no bill and is for the bill's job and is a final waiver or
# is waived through a date on or after the bill's date. A bill whose old
# lien-waiver status (#553) says Unconditional or Not required is covered
# too, so books kept that way read as they did.
#
# Settings -> program_payment_holds (off by default): off, the facts are
# only suggestions, shown on the bill and in Pay Bills; on, SlowBooks Pro
# puts the bill on payment hold, marked as placed by the program with the
# facts in its reason. Either way a person releases a hold as any other;
# the release records the facts that stood then (bill_hold_releases), and
# those facts neither hold the bill again nor show as a suggestion for it.
#
# A hold SlowBooks Pro placed does not outlive its paperwork (round 13):
# whenever holds are looked at, and when a paper is recorded (a waiver, the
# W-9, a certificate date), the facts it was placed for (hold_facts) are
# read again. All gone, SlowBooks Pro releases its own hold; some gone, the
# hold stays and its reason names only what is still missing. Either change
# is in the audit log as SlowBooks Pro's, with "paperwork on file" as its
# source. This runs with the setting on or off (a reason no longer true
# should not keep a bill from being paid). A person's hold is never
# touched, and nothing here writes bill_hold_releases: a fact that comes
# back holds the bill again, with the setting on.
#
# A certificate that is still expired is the same missing paper whatever
# date is typed for it (round 14, NEW-308): a hold placed for
# coi_expired:<one date> stands while the Sub has any expired certificate
# fact, and its reason and key are brought up to the date now on file (in
# the audit log the same way, as SlowBooks Pro's). Only a date of today or
# later, or none, lifts it.
#
# A hold whose own facts are all gone while another fact stands for the
# bill is kept too, with the setting on (round 15, P14-1): the bill would
# be held again at once for that fact, so one row keeps the hold naming
# what is missing now, where round 14 wrote a release and a new hold in
# the same second though the bill was never payable. With the setting off
# nothing new holds a bill, so that hold is released as before.
#
# A hold SlowBooks Pro places is its own act too (round 14): the audit log
# names SlowBooks Pro, with "paperwork missing" as its source, however the
# placing was reached; the change of the person that set it off is flushed
# first, under that person's name.
#
# Nothing here works out a date from any law: the dates are the ones on
# file (the COI date the user typed, the payment's date).
# ============================================================================

from __future__ import annotations

from contextlib import contextmanager
from datetime import date as _date
from decimal import Decimal
from typing import Iterable

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.bills import (
    Bill,
    BillHoldRelease,
    BillPayment,
    BillPaymentAllocation,
    BillStatus,
)
from app.models.contacts import Vendor
from app.models.lien_waivers import IncomingLienWaiver, LienNotice
from app.services.bill_holds import PROGRAM_PREFIX

SETTING = "program_payment_holds"
PROGRAM = "program"
# who the audit log names for a hold SlowBooks Pro places, lifts or narrows
# itself (a sign-in name is lower case with no spaces, so no person is
# this), and the source it gives a lift or a narrowing
ACTOR = "SlowBooks Pro"
PAPERWORK_SOURCE = "paperwork on file"
# the source of a hold SlowBooks Pro places (round 14)
PLACED_SOURCE = "paperwork missing"
# the stored reason's lead; every sentence a person reads takes it off
# (bill_holds.shown_reason, NEW-307)
PLACED_PREFIX = PROGRAM_PREFIX + " "

# a paid bill's old status (#553) that already says the waiver is settled
_COVERED_STATUSES = ("unconditional", "not_required")
_OPEN = (BillStatus.UNPAID, BillStatus.PARTIAL)


def enabled(db: Session) -> bool:
    from app.services.settings_service import get_setting_raw

    return get_setting_raw(db, SETTING) == "true"


def _iso(d) -> str:
    return d.isoformat() if d else ""


def _is_open(bill: Bill) -> bool:
    status = bill.status
    status = getattr(status, "value", status)
    return status in ("unpaid", "partial") and float(bill.balance_due or 0) > 0


class _Context:
    """What the facts are read from, for a set of vendors, in a handful of
    queries however many bills are asked about: each Sub's paid bills, the
    first payment date of each, and the unconditional waivers received."""

    def __init__(self, db: Session, vendor_ids: Iterable[int], today: _date):
        self.today = today
        ids = sorted({v for v in vendor_ids if v is not None})
        self.vendors = (
            {v.id: v for v in db.query(Vendor).filter(Vendor.id.in_(ids)).all()}
            if ids
            else {}
        )
        sub_ids = [i for i, v in self.vendors.items() if v.vendor_type == "sub"]
        # paid bills of the Subs, with the day each was first paid
        self.paid: dict[int, list] = {}
        self.waivers: dict[int, list] = {}
        self.joint_checks: dict[int, list] = {}
        if not sub_ids:
            return
        # the second-tier parties' notices asking for a joint check
        for n in (
            db.query(LienNotice)
            .filter(
                LienNotice.subcontractor_id.in_(sub_ids),
                LienNotice.joint_check.is_(True),
            )
            .order_by(LienNotice.received_date, LienNotice.id)
            .all()
        ):
            self.joint_checks.setdefault(n.subcontractor_id, []).append(n)
        rows = (
            db.query(
                Bill.id,
                Bill.vendor_id,
                Bill.job_id,
                Bill.bill_number,
                Bill.date,
                Bill.lien_waiver_status,
                func.min(BillPayment.date),
            )
            .join(BillPaymentAllocation, BillPaymentAllocation.bill_id == Bill.id)
            .join(BillPayment, BillPayment.id == BillPaymentAllocation.bill_payment_id)
            .filter(
                Bill.vendor_id.in_(sub_ids),
                Bill.status != BillStatus.VOID,
                BillPayment.is_voided.is_(False),
                BillPaymentAllocation.amount > 0,
            )
            .group_by(
                Bill.id,
                Bill.vendor_id,
                Bill.job_id,
                Bill.bill_number,
                Bill.date,
                Bill.lien_waiver_status,
            )
            .order_by(Bill.date, Bill.id)
            .all()
        )
        for row in rows:
            self.paid.setdefault(row[1], []).append(row)
        for w in (
            db.query(IncomingLienWaiver)
            .filter(
                IncomingLienWaiver.vendor_id.in_(sub_ids),
                IncomingLienWaiver.waiver_type.in_(
                    ("unconditional_progress", "unconditional_final")
                ),
            )
            .all()
        ):
            self.waivers.setdefault(w.vendor_id, []).append(w)

    def _covered(self, paid_row) -> bool:
        bill_id, vendor_id, job_id, _num, bill_date, status, _first = paid_row
        if status in _COVERED_STATUSES:
            return True
        for w in self.waivers.get(vendor_id, []):
            if w.bill_id == bill_id:
                return True
            if w.bill_id is None and job_id is not None and w.job_id == job_id:
                if w.waiver_type == "unconditional_final":
                    return True
                if w.through_date is not None and w.through_date >= bill_date:
                    return True
        return False

    def facts(self, bill: Bill) -> list[dict]:
        """The facts that stand for `bill`, oldest kind first: each a key
        and the sentence a person reads."""
        if not _is_open(bill):
            return []
        vendor = self.vendors.get(bill.vendor_id)
        if vendor is None or vendor.vendor_type != "sub":
            return []
        out = []
        if vendor.coi_expires is not None and vendor.coi_expires < self.today:
            out.append(
                {
                    "key": f"coi_expired:{_iso(vendor.coi_expires)}",
                    "kind": "coi_expired",
                    "text": f"{vendor.name}'s certificate of insurance expired on "
                    f"{_iso(vendor.coi_expires)}",
                }
            )
        if not vendor.w9_on_file:
            out.append(
                {
                    "key": "no_w9",
                    "kind": "no_w9",
                    "text": f"no W-9 on file for {vendor.name}",
                }
            )
        for row in self.paid.get(bill.vendor_id, []):
            if row[2] != bill.job_id or self._covered(row):
                continue
            out.append(
                {
                    "key": f"waiver_missing:{row[0]}",
                    "kind": "waiver_missing",
                    "text": f"bill {row[3]} was paid on {_iso(row[6])} and no "
                    "unconditional lien waiver for it is on file",
                }
            )
        for notice in self.joint_checks.get(bill.vendor_id, []):
            if bill.job_id is None or notice.job_id != bill.job_id:
                continue
            party = (
                notice.vendor.name if notice.vendor else notice.sender_name
            ) or "a second-tier party"
            out.append(
                {
                    "key": f"joint_check:{notice.id}",
                    "kind": "joint_check",
                    "text": f"a joint check with {party} was asked for on this job",
                }
            )
        return out


def _released(db: Session, bill_ids: Iterable[int]) -> dict[int, set[str]]:
    ids = sorted(set(bill_ids))
    if not ids:
        return {}
    out: dict[int, set[str]] = {}
    for bill_id, key in (
        db.query(BillHoldRelease.bill_id, BillHoldRelease.fact_key)
        .filter(BillHoldRelease.bill_id.in_(ids))
        .all()
    ):
        out.setdefault(bill_id, set()).add(key)
    return out


def standing_facts(
    db: Session, bills: list[Bill], today: _date | None = None
) -> dict[int, list[dict]]:
    """{bill id: its facts not released on it}, for every bill given (an
    empty list for a bill with none). A handful of queries for any number
    of bills."""
    today = today or _date.today()
    open_bills = [b for b in bills if _is_open(b)]
    out: dict[int, list[dict]] = {b.id: [] for b in bills}
    if not open_bills:
        return out
    ctx = _Context(db, (b.vendor_id for b in open_bills), today)
    released = _released(db, (b.id for b in open_bills))
    for b in open_bills:
        gone = released.get(b.id, set())
        out[b.id] = [f for f in ctx.facts(b) if f["key"] not in gone]
    return out


def hold_text(facts: list[dict]) -> str:
    """The reason a hold SlowBooks Pro placed carries: that the program
    placed it, and why, in one sentence fitting the reason column."""
    from app.services.bill_holds import REASON_MAX

    body = "; ".join(f["text"] for f in facts)
    text = PLACED_PREFIX + body[:1].upper() + body[1:] + "."
    if len(text) > REASON_MAX:
        text = text[: REASON_MAX - 1].rstrip() + "…"
    return text


def suggestions_for(bill: Bill, facts: list[dict]) -> list[dict]:
    """What a person is shown for a bill: the facts as suggestions while
    the bill is not on hold (a held bill's reason already says why)."""
    if getattr(bill, "on_hold", False):
        return []
    return [{"kind": f["kind"], "text": f["text"]} for f in facts]


def _held_for(bill: Bill) -> list[str]:
    return [k for k in (bill.hold_facts or "").split(",") if k]


_COI = "coi_expired:"


@contextmanager
def _as_program(db: Session, source: str):
    """Writes made inside are the audit log's as SlowBooks Pro's, with
    `source`. The caller's own pending changes are flushed first, under
    the caller's name; the caller's name and source come back after."""
    db.flush()
    info = db.info
    saved = {k: info[k] for k in ("acting_username", "audit_source") if k in info}
    info["acting_username"] = ACTOR
    info["audit_source"] = source
    try:
        yield
        db.flush()
    finally:
        for k in ("acting_username", "audit_source"):
            info.pop(k, None)
        info.update(saved)


def _still_standing(keys: list[str], standing: dict[str, dict], cut: bool):
    """The facts a held list of keys still stands on, and whether any key
    moved (a certificate still expired with another date on file, NEW-308)
    or dropped out. A list cut at the column's length may have cut its
    last key: it stands while a standing fact begins with it, and the
    facts after it (cut off the list) are kept with it."""
    coi_now = [f for k, f in standing.items() if k.startswith(_COI)]
    order = list(standing)
    remaining: dict[str, dict] = {}
    changed = False
    for i, key in enumerate(keys):
        last = cut and i == len(keys) - 1
        found = {}
        if key in standing:
            found = {key: standing[key]}
        elif last:
            found = {k: f for k, f in standing.items() if k.startswith(key)}
        if found:
            if last:
                after = max(order.index(k) for k in found) + 1
                found.update({k: standing[k] for k in order[after:]})
            for k, f in found.items():
                remaining.setdefault(k, f)
            continue
        if key.startswith(_COI) and coi_now:
            # the same paper, still missing: the date on file changed
            remaining.setdefault(coi_now[0]["key"], coi_now[0])
            changed = True
            continue
        changed = True
    return list(remaining.values()), changed


def recheck(db: Session, bills: list[Bill], today: _date | None = None) -> list[Bill]:
    """Read again the facts each hold SlowBooks Pro placed on these bills
    stands on: with none left, lift the hold; with some, keep it naming
    only those (an expired certificate with another past date on file is
    still the same fact, named with that date). With the setting on, a
    hold with none of its own facts left is kept all the same while
    another fact stands for the bill, naming that one: the bill would be
    held again at once (P14-1). Writes as SlowBooks Pro (see the header),
    with the setting on or off. A person's hold, and a bill not open, are
    left alone. Returns the bills lifted (flushed, not committed)."""
    held = [b for b in bills if placed_by_program(b) and _is_open(b) and _held_for(b)]
    if not held:
        return []
    ctx = _Context(db, (b.vendor_id for b in held), today or _date.today())
    places = enabled(db)
    released = _released(db, (b.id for b in held)) if places else {}
    changes = []
    for b in held:
        standing = {f["key"]: f for f in ctx.facts(b)}
        cut = len(b.hold_facts or "") >= 500
        remaining, changed = _still_standing(_held_for(b), standing, cut)
        if changed and not remaining and places:
            # what `place` would hold this bill for the moment it was
            # lifted: the facts standing now that no person released
            gone = released.get(b.id, set())
            remaining = [f for k, f in standing.items() if k not in gone]
        if changed:
            changes.append((b, remaining))
    if not changes:
        return []
    with _as_program(db, PAPERWORK_SOURCE):
        for b, remaining in changes:
            if remaining:
                b.hold_reason = hold_text(remaining)
                b.hold_facts = ",".join(f["key"] for f in remaining)[:500]
            else:
                b.on_hold = False
                b.hold_reason = None
                b.hold_placed_by = None
                b.hold_facts = None
    return [b for b, remaining in changes if not remaining]


def recheck_for_vendors(
    db: Session, vendor_ids: Iterable[int], today: _date | None = None
) -> list[Bill]:
    """`recheck` over every open bill of these vendors that SlowBooks Pro
    holds."""
    ids = sorted({v for v in vendor_ids if v is not None})
    if not ids:
        return []
    bills = (
        db.query(Bill)
        .filter(
            Bill.vendor_id.in_(ids),
            Bill.status.in_(_OPEN),
            Bill.on_hold.is_(True),
            Bill.hold_placed_by == PROGRAM,
        )
        .all()
    )
    return recheck(db, bills, today)


def place(db: Session, bills: list[Bill], today: _date | None = None) -> list[Bill]:
    """First `recheck` the holds SlowBooks Pro placed on these bills (with
    the setting on or off); then, with the setting on, put each open,
    unheld bill with a standing fact on hold as placed by SlowBooks Pro.
    Returns the bills held (flushed, not committed). A bill already on
    hold, a person's hold included, is left as it is."""
    if not bills:
        return []
    recheck(db, bills, today)
    if not enabled(db):
        return []
    candidates = [b for b in bills if _is_open(b) and not b.on_hold]
    if not candidates:
        return []
    facts = standing_facts(db, candidates, today)
    found = [(b, facts.get(b.id) or []) for b in candidates]
    found = [(b, f) for b, f in found if f]
    if not found:
        return []
    # SlowBooks Pro's own act in the audit log, after the change (of the
    # person) that set it off, which keeps that person's name (round 14)
    with _as_program(db, PLACED_SOURCE):
        for b, f in found:
            b.on_hold = True
            b.hold_reason = hold_text(f)
            b.hold_placed_by = PROGRAM
            b.hold_facts = ",".join(x["key"] for x in f)[:500]
    return [b for b, _f in found]


def held_total(held: list[Bill]) -> Decimal:
    """The balance due of the bills given, together."""
    return sum((Decimal(str(b.balance_due or 0)) for b in held), Decimal("0"))


def placed_note(held: list[Bill]) -> str:
    """What turning the setting on did, for the person who turned it on
    (P12-1): how many open bills SlowBooks Pro put on payment hold and
    their total due, or that none needed one."""
    if not held:
        return "No open bill needed a hold for missing paperwork."
    total = held_total(held)
    count = len(held)
    noun = "open bill" if count == 1 else "open bills"
    return (
        f"SlowBooks Pro put {count} {noun} on payment hold (${total:,.2f}) for "
        "missing paperwork. To pay one, open the bill and choose Release hold."
    )


def place_for_vendors(
    db: Session, vendor_ids: Iterable[int], today: _date | None = None
) -> list[Bill]:
    """`place` over every open bill of these vendors: after a payment, a
    vendor's paperwork changing, a waiver recorded, changed or taken away.
    The holds SlowBooks Pro placed are rechecked with the setting off too."""
    ids = sorted({v for v in vendor_ids if v is not None})
    if not ids:
        return []
    recheck_for_vendors(db, ids, today)
    if not enabled(db):
        return []
    bills = (
        db.query(Bill)
        .filter(
            Bill.vendor_id.in_(ids),
            Bill.status.in_(_OPEN),
            Bill.balance_due > 0,
            Bill.on_hold.is_(False),
        )
        .all()
    )
    return place(db, bills, today)


def place_everywhere(db: Session, today: _date | None = None) -> list[Bill]:
    """`place` over every open bill of every Sub: when the setting is
    turned on, and when Pay Bills opens (a certificate expires by the date
    alone, with nothing written to say so). Every hold SlowBooks Pro placed
    is rechecked first, with the setting off too."""
    recheck(
        db,
        db.query(Bill)
        .filter(
            Bill.status.in_(_OPEN),
            Bill.on_hold.is_(True),
            Bill.hold_placed_by == PROGRAM,
        )
        .all(),
        today,
    )
    if not enabled(db):
        return []
    sub_ids = [
        v for (v,) in db.query(Vendor.id).filter(Vendor.vendor_type == "sub").all()
    ]
    return place_for_vendors(db, sub_ids, today)


def record_release(
    db: Session, bill: Bill, who: str | None, today: _date | None = None
) -> list[str]:
    """A person released `bill`'s hold: record the facts that stand for it
    now (and those the program placed it for), so neither holds it again
    nor shows as a suggestion. Returns the keys recorded."""
    keys = set((bill.hold_facts or "").split(",")) - {""}
    keys |= {f["key"] for f in standing_facts(db, [bill], today).get(bill.id, [])}
    if not keys:
        return []
    have = _released(db, [bill.id]).get(bill.id, set())
    new = sorted(keys - have)
    for key in new:
        db.add(BillHoldRelease(bill_id=bill.id, fact_key=key[:100], released_by=who))
    if new:
        db.flush()
    return new


def placed_by_program(bill: Bill) -> bool:
    return bool(bill is not None and bill.on_hold and bill.hold_placed_by == PROGRAM)
