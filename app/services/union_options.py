"""Union payroll (#1654): the per-union options at work.

A rate sheet stores its options (app/services/union_sheets.py's registry);
this module and app/services/union_pay.py act on them. Every option is off
unless the sheet turns it on, and a sheet with none set pays exactly as
before.

Here:

  The overtime rule's split. A union employee's time entry, entered with
  a sheet in force whose overtime rule is set, is split into regular,
  overtime and double-time hours for the user: the entry's hours (its
  regular + overtime + double time, as typed) are the day's hours, and the
  rule of the sheet of the entry's WORK local in force that day decides.
  An entry whose split the user changed by hand (`union_split_by_hand`)
  keeps it; so does one a pay run paid or a job was costed from. The
  entries of the same pay week are split again whenever one of them
  changes, in date order (entries on one day in the order they were made).

    Sunday or a holiday, with a Sunday and holiday multiplier: every hour
      at that multiplier.
    Saturday, with a Saturday multiplier: every hour at that multiplier.
    Any other day: the hours past "double time after" in the day are
      double time; the hours past "overtime after" (and not double time)
      are at the overtime multiplier (1.5 when not set); of the hours
      left at straight time, those past "overtime after" in the pay week
      are at the overtime multiplier too. The day counts every entry of
      the employee that day; the week counts the straight-time hours of
      every entry that week.

  A multiplier is the pay run's bucket: 1 regular, 1.5 overtime, 2 double
  time (the registry refuses any other at save time).

  The pay week starts on the sheet's `week_starts_on` (Monday when not
  set); the company has no workweek setting.

  A time entry's context for its form: the sheets in force, the options
  that put fields on the form, the extras that can be chosen, and the
  split a rule gives.

  Apprentice steps that advance by hours (processing a run, voiding it),
  the member-chosen funds, and what a void says about fund lines already
  on a bill.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.models.payroll import Employee, PayRun, PayStub
from app.models.time_entries import TimeEntry, TimeEntryStatus
from app.models.union_payroll import (
    EmployeeUnionFundChoice,
    PayStubUnionStep,
    PayStubUnionWage,
    UnionClassification,
    UnionFund,
    UnionLocal,
    UnionRateSheet,
    UnionSheetExtra,
)
from app.services import union_sheets
from app.services.accounting import _q

ZERO = Decimal("0")
BUCKET_BY_MULTIPLIER = {
    Decimal("1"): "regular",
    Decimal("1.5"): "overtime",
    Decimal("2"): "doubletime",
}


def _d(v) -> Decimal:
    if v is None:
        return ZERO
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _num(v) -> Optional[Decimal]:
    return None if v is None else Decimal(str(v))


def _n(v: Decimal) -> str:
    """A number as a person writes it: 8, 1.5, 7.25."""
    return format(Decimal(str(v)).normalize(), "f")


# ---------------------------------------------------------------------------
# The overtime rule
# ---------------------------------------------------------------------------


@dataclass
class Rule:
    daily_after: Optional[Decimal] = None
    daily_double_after: Optional[Decimal] = None
    weekly_after: Optional[Decimal] = None
    overtime_multiplier: Decimal = Decimal("1.5")
    saturday_multiplier: Optional[Decimal] = None
    sunday_holiday_multiplier: Optional[Decimal] = None
    holidays: frozenset = frozenset()
    week_starts_on: int = 1

    def words(self) -> str:
        """The rule in a sentence, for the time entry form."""
        parts = []
        ot = f"{_n(self.overtime_multiplier)}x"
        if self.daily_after is not None:
            parts.append(f"over {_n(self.daily_after)} hours a day at {ot}")
        if self.daily_double_after is not None:
            parts.append(f"over {_n(self.daily_double_after)} hours a day at 2x")
        if self.weekly_after is not None:
            parts.append(f"over {_n(self.weekly_after)} hours a week at {ot}")
        if self.saturday_multiplier is not None:
            parts.append(f"Saturdays at {_n(self.saturday_multiplier)}x")
        if self.sunday_holiday_multiplier is not None:
            parts.append(
                f"Sundays and holidays at {_n(self.sunday_holiday_multiplier)}x"
            )
        return "; ".join(parts)


def rule_of(sheet: Optional[UnionRateSheet]) -> Optional[Rule]:
    """The sheet's overtime rule, or None when it sets none (the user
    enters the split)."""
    if sheet is None:
        return None
    opts = union_sheets.sheet_options(sheet)
    g = opts.get("overtime_rule")
    if not isinstance(g, dict):
        return None
    rule = Rule(
        daily_after=_num(g.get("daily_after_hours")),
        daily_double_after=_num(g.get("daily_double_after_hours")),
        weekly_after=_num(g.get("weekly_after_hours")),
        overtime_multiplier=_num(g.get("overtime_multiplier")) or Decimal("1.5"),
        saturday_multiplier=_num(g.get("saturday_multiplier")),
        sunday_holiday_multiplier=_num(g.get("sunday_holiday_multiplier")),
        holidays=frozenset(date.fromisoformat(d) for d in (opts.get("holidays") or [])),
        week_starts_on=union_sheets.week_starts_on(sheet),
    )
    if not rule.words():
        return None
    return rule


def _bucket(multiplier: Decimal) -> str:
    return BUCKET_BY_MULTIPLIER.get(Decimal(str(multiplier)).normalize(), "overtime")


@dataclass
class Item:
    """One entry of the employee's pay week as the split reads it."""

    key: object
    day: date
    order: int
    hours: Decimal
    rule: Optional[Rule]
    # kept as it is (changed by hand, paid, costed, or no rule): its own split
    fixed: bool = False
    split: tuple = (ZERO, ZERO, ZERO)


@dataclass
class _Totals:
    day: dict = field(default_factory=dict)
    week: dict = field(default_factory=dict)


def split_items(items: list[Item]) -> dict:
    """{key: (regular, overtime, doubletime)} for every item the split
    rewrites (not fixed, with a rule). Pure."""
    out: dict = {}
    t = _Totals()
    for it in sorted(items, key=lambda i: (i.day, i.order)):
        starts = it.rule.week_starts_on if it.rule else 1
        wk = union_sheets.week_start(it.day, starts)
        before_day = t.day.get(it.day, ZERO)
        before_week = t.week.get(wk, ZERO)
        if it.fixed or it.rule is None:
            reg, ot, dt = (_d(x) for x in it.split)
            t.day[it.day] = before_day + reg + ot + dt
            t.week[wk] = before_week + reg
            continue
        rule = it.rule
        hours = _d(it.hours)
        got = {"regular": ZERO, "overtime": ZERO, "doubletime": ZERO}
        special = None
        if (
            it.day in rule.holidays or it.day.weekday() == 6
        ) and rule.sunday_holiday_multiplier is not None:
            special = rule.sunday_holiday_multiplier
        elif it.day.weekday() == 5 and rule.saturday_multiplier is not None:
            special = rule.saturday_multiplier
        if special is not None:
            got[_bucket(special)] += hours
        else:

            def past(threshold):
                if threshold is None:
                    return ZERO
                return max(ZERO, min(hours, before_day + hours - threshold))

            dt = past(rule.daily_double_after)
            ot = max(ZERO, past(rule.daily_after) - dt)
            straight = hours - dt - ot
            if rule.weekly_after is not None:
                over = max(
                    ZERO, min(straight, before_week + straight - rule.weekly_after)
                )
                straight -= over
                ot += over
            got["doubletime"] += dt
            got[_bucket(rule.overtime_multiplier)] += ot
            got["regular"] += straight
        out[it.key] = (
            _q(got["regular"]),
            _q(got["overtime"]),
            _q(got["doubletime"]),
        )
        t.day[it.day] = before_day + hours
        t.week[wk] = before_week + got["regular"]
    return out


def _work_local_id(db: Session, emp: Employee, classification_id) -> Optional[int]:
    cid = classification_id or emp.union_classification_id
    if cid:
        cls = db.get(UnionClassification, cid)
        if cls is not None:
            return cls.local_id
    return emp.union_local_id


def work_sheet(
    db: Session, emp: Employee, day: date, classification_id
) -> Optional[UnionRateSheet]:
    """The sheet of the entry's work local (its classification's local,
    else the employee's own classification's, else the home local) in
    force on the day."""
    lid = _work_local_id(db, emp, classification_id)
    return union_sheets.sheet_in_force(db, lid, day) if lid else None


def _entry_total(te) -> Decimal:
    return _d(te.hours_regular) + _d(te.hours_overtime) + _d(te.hours_doubletime)


def _week_entries(db: Session, emp: Employee, start: date, end: date) -> list:
    return (
        db.query(TimeEntry)
        .filter(
            TimeEntry.employee_id == emp.id,
            TimeEntry.source.is_(None),
            TimeEntry.status != TimeEntryStatus.REJECTED,
            TimeEntry.date >= start,
            TimeEntry.date <= end,
        )
        .order_by(TimeEntry.date, TimeEntry.id)
        .all()
    )


def _window(db: Session, emp: Employee, day: date, classification_id):
    rule = rule_of(work_sheet(db, emp, day, classification_id))
    starts = rule.week_starts_on if rule else 1
    first = union_sheets.week_start(day, starts)
    return first, first + timedelta(days=6)


def _items(
    db: Session, emp: Employee, entries: list, rules: dict, approved_portal=False
) -> list[Item]:
    items = []
    for te in entries:
        rule = rules.get(te.id)
        fixed = bool(
            te.union_split_by_hand
            or (
                te.portal_entered
                and te.status == TimeEntryStatus.APPROVED
                and not approved_portal
            )
            or te.pay_run_id is not None
            or te.job_cost_id is not None
        )
        items.append(
            Item(
                key=te.id,
                day=te.date,
                order=te.id or 0,
                hours=_entry_total(te),
                rule=rule,
                fixed=fixed,
                split=(te.hours_regular, te.hours_overtime, te.hours_doubletime),
            )
        )
    return items


def _rules(db: Session, emp: Employee, entries: list) -> dict:
    return {
        te.id: rule_of(work_sheet(db, emp, te.date, te.union_classification_id))
        for te in entries
    }


def splits_on(db: Session) -> bool:
    from app.services.union_pay import union_on

    return union_on(db)


def resplit(
    db: Session,
    emp: Optional[Employee],
    day: date,
    classification_id=None,
    approved_portal: bool = False,
):
    """Split the employee's entries of the pay week holding `day` again,
    where a rule applies and the split is not kept. Nothing happens with
    Union Payroll off or for an employee with no home local. An approved
    portal week keeps the split its approval made, unless `approved_portal`:
    an administrator changed what such a row was worked as (#1805)."""
    if emp is None or emp.union_local_id is None or not splits_on(db):
        return
    start, end = _window(db, emp, day, classification_id)
    entries = _week_entries(db, emp, start, end)
    if not entries:
        return
    got = split_items(
        _items(db, emp, entries, _rules(db, emp, entries), approved_portal)
    )
    for te in entries:
        if te.id in got:
            te.hours_regular, te.hours_overtime, te.hours_doubletime = got[te.id]
    db.flush()


def preview_split(
    db: Session,
    emp: Employee,
    day: date,
    classification_id,
    hours: Decimal,
    entry_id: Optional[int] = None,
) -> Optional[dict]:
    """The split the rule gives a day's hours typed on the form (an entry
    being edited is left out of its week and stands in at its place), or
    None when no rule applies."""
    rule = rule_of(work_sheet(db, emp, day, classification_id))
    if rule is None:
        return None
    start, end = _window(db, emp, day, classification_id)
    entries = [te for te in _week_entries(db, emp, start, end) if te.id != entry_id]
    items = _items(db, emp, entries, _rules(db, emp, entries))
    # every other entry as the split stands now
    for it, te in zip(items, entries):
        it.fixed = True
    later = max((te.id for te in entries), default=0) + 1
    items.append(
        Item(
            key="new",
            day=day,
            order=entry_id if entry_id is not None else later,
            hours=_d(hours),
            rule=rule,
        )
    )
    reg, ot, dt = split_items(items)["new"]
    return {
        "regular": float(reg),
        "overtime": float(ot),
        "doubletime": float(dt),
        "rule": rule.words(),
    }


# ---------------------------------------------------------------------------
# A time entry's extras and the no-contribution box
# ---------------------------------------------------------------------------


def entry_extra_ids(te) -> list[int]:
    raw = getattr(te, "union_extras_json", None)
    if not raw:
        return []
    try:
        got = json.loads(raw)
    except ValueError:
        return []
    return [int(x) for x in got if isinstance(x, int)] if isinstance(got, list) else []


def extras_json(ids) -> Optional[str]:
    ids = sorted({int(i) for i in ids or []})
    return json.dumps(ids) if ids else None


def check_entry_options(
    db: Session,
    emp: Employee,
    day: date,
    classification_id,
    extra_ids: list[int],
    no_contribution: bool,
) -> Optional[str]:
    """The sentence a time entry's extras or no-contribution box is refused
    with, or None. An extra must be one of the sheet of the work local in
    force that day; the box needs the home local's sheet that day to have
    "hours that carry deductions but no employer contributions" on."""
    if extra_ids:
        if emp.union_local_id is None:
            return (
                f"{emp.full_name} has no home local, so a time entry can't "
                "carry a union premium or allowance."
            )
        sheet = work_sheet(db, emp, day, classification_id)
        mine = {x.id for x in sheet.extras} if sheet else set()
        for xid in extra_ids:
            if xid not in mine:
                x = db.get(UnionSheetExtra, xid)
                what = f'"{x.name}"' if x else f"Extra {xid}"
                where = f'the sheet "{sheet.label}"' if sheet else "no sheet"
                return (
                    f"{what} is not on the sheet in force on {day.isoformat()} "
                    f"for this work ({where}). Choose one of that sheet's "
                    "premiums and allowances."
                )
    if no_contribution:
        home = (
            union_sheets.sheet_in_force(db, emp.union_local_id, day)
            if emp.union_local_id
            else None
        )
        if home is None or not union_sheets.sheet_options(home).get(
            "no_contribution_hours"
        ):
            return (
                "Hours with deductions and no employer contributions need the "
                "home local's sheet in force that day to have that option on."
            )
    return None


def entry_context(
    db: Session,
    emp: Employee,
    day: date,
    classification_id=None,
    hours=None,
    entry_id: Optional[int] = None,
) -> dict:
    """What the time entry form shows for a union employee on a day: the
    sheets, the options that put fields on the form, the extras and the
    split a rule gives `hours`."""
    out = {
        "work_sheet": None,
        "home_sheet": None,
        "overtime_rule": None,
        "daily_minimum_hours": None,
        "no_contribution_hours": False,
        "extras": [],
        "split": None,
    }
    if emp.union_local_id is None:
        return out
    ws = work_sheet(db, emp, day, classification_id)
    home = union_sheets.sheet_in_force(db, emp.union_local_id, day)
    if ws is not None:
        out["work_sheet"] = {"id": ws.id, "label": ws.label, "local_id": ws.local_id}
        rule = rule_of(ws)
        out["overtime_rule"] = rule.words() if rule else None
        out["daily_minimum_hours"] = union_sheets.sheet_options(ws).get(
            "daily_minimum_hours"
        )
        out["extras"] = [
            {
                "id": x.id,
                "name": x.name,
                "kind": x.kind,
                "amount": float(x.amount or 0),
                "taxable": bool(x.taxable),
            }
            for x in ws.extras
        ]
    if home is not None:
        out["home_sheet"] = {"id": home.id, "label": home.label}
        out["no_contribution_hours"] = bool(
            union_sheets.sheet_options(home).get("no_contribution_hours")
        )
    if hours is not None and out["overtime_rule"]:
        out["split"] = preview_split(
            db, emp, day, classification_id, _d(hours), entry_id
        )
    return out


# ---------------------------------------------------------------------------
# Member-chosen funds
# ---------------------------------------------------------------------------


def home_union(db: Session, emp: Employee) -> Optional[UnionLocal]:
    """The employee's home local when it is a union local. A wage
    determination (kind prevailing_wage) is never a home local (the
    employee and local screens refuse it); should one be on file all the
    same, it is treated as no home local here: it has no members, no
    apprentice steps and no funds a member chooses."""
    if emp.union_local_id is None:
        return None
    local = db.get(UnionLocal, emp.union_local_id)
    if local is None or local.kind == "prevailing_wage":
        return None
    return local


def opted_in(db: Session, employee_id: int) -> set:
    return {
        c.fund_id
        for c in db.query(EmployeeUnionFundChoice).filter(
            EmployeeUnionFundChoice.employee_id == employee_id
        )
    }


def set_choices(db: Session, emp: Employee, fund_ids: list[int]) -> None:
    """Turn on exactly these member-chosen funds of the employee's home
    local (every other off). A fund of the home local that is not the
    member's choice is refused; one of another local (the form was drawn
    for the local the employee just left) is passed over."""
    want = set()
    home = home_union(db, emp)
    for fid in set(fund_ids or []):
        f = db.get(UnionFund, fid)
        if f is not None and (home is None or f.local_id != home.id):
            # a fund of the local the employee just left: nothing to choose
            continue
        if f is None or not f.member_chooses:
            raise ValueError(
                f"Fund {fid} is not one of the home local's funds the member "
                "chooses."
            )
        want.add(fid)
    have = {
        c.fund_id: c
        for c in db.query(EmployeeUnionFundChoice).filter(
            EmployeeUnionFundChoice.employee_id == emp.id
        )
    }
    for fid, row in have.items():
        if fid not in want:
            db.delete(row)
    for fid in want - set(have):
        db.add(EmployeeUnionFundChoice(employee_id=emp.id, fund_id=fid))
    db.flush()


def employee_union(db: Session, emp: Employee) -> dict:
    """The employee's union section beyond the home local: the hours toward
    the next step (and where the step leads, from the home sheet in force
    today), and the member-chosen funds with each on or off."""
    from datetime import date as _date

    on = opted_in(db, emp.id)
    funds = []
    local = home_union(db, emp)
    if local is not None:
        funds = [
            {"id": f.id, "name": f.name, "on": f.id in on}
            for f in local.funds
            if f.member_chooses and f.is_active
        ]
    step = None
    if local is not None and emp.union_classification_id:
        sheet = union_sheets.sheet_in_force(db, local.id, _date.today())
        if sheet is not None and union_sheets.sheet_options(sheet).get(
            "apprentice_advance_by_hours"
        ):
            row = next(
                (
                    w
                    for w in sheet.wages
                    if w.classification_id == emp.union_classification_id
                ),
                None,
            )
            if row is not None and row.advance_after_hours is not None:
                to = db.get(UnionClassification, row.advance_to_classification_id)
                step = {
                    "advance_after_hours": float(row.advance_after_hours),
                    "advance_to": to.name if to else None,
                }
    return {
        "step_hours": (
            float(emp.union_step_hours) if emp.union_step_hours is not None else None
        ),
        "step": step,
        "choosable_funds": funds,
    }


# ---------------------------------------------------------------------------
# Apprentice steps that advance by hours
# ---------------------------------------------------------------------------


def _step_row(sheet: UnionRateSheet, cid: int):
    for w in sheet.wages:
        if w.classification_id == cid:
            return w
    return None


def advance_steps(db: Session, run: PayRun) -> list[str]:
    """Processing a run: each union stub's hours worked in the employee's
    home classification (wage lines of the home local in that
    classification, worked hours only) are added to the hours toward the
    next step, when the home sheet in force on the run's period end has
    "apprentice steps advance by hours" on. Reaching the wage row's
    `advance_after_hours` moves the employee to `advance_to_classification_id`
    and carries the remainder (more than one step when the hours reach
    them). The new step's wage starts with the next pay period: this run
    was figured, and stays, at the old one. Returns the sentences naming
    who advanced."""
    notes = []
    for stub in run.stubs:
        emp = stub.employee
        if emp is None or not stub.union_wages or home_union(db, emp) is None:
            continue
        home_class = emp.union_classification_id
        if home_class is None:
            continue
        sheet = union_sheets.sheet_in_force(db, emp.union_local_id, run.period_end)
        if sheet is None or not union_sheets.sheet_options(sheet).get(
            "apprentice_advance_by_hours"
        ):
            continue
        credited = sum(
            (
                _d(w.hours_regular) + _d(w.hours_overtime) + _d(w.hours_doubletime)
                for w in stub.union_wages
                if w.line_kind is None
                and w.classification_id == home_class
                and w.local_id == emp.union_local_id
            ),
            ZERO,
        )
        if credited <= 0:
            continue
        before = _d(emp.union_step_hours)
        total = before + credited
        cid = home_class
        seen = {cid}
        while True:
            row = _step_row(sheet, cid)
            if (
                row is None
                or row.advance_after_hours is None
                or row.advance_to_classification_id is None
                or total < _d(row.advance_after_hours)
                or row.advance_to_classification_id in seen
            ):
                break
            total -= _d(row.advance_after_hours)
            cid = row.advance_to_classification_id
            seen.add(cid)
        from_cls = db.get(UnionClassification, home_class)
        to_cls = db.get(UnionClassification, cid) if cid != home_class else None
        db.add(
            PayStubUnionStep(
                pay_stub_id=stub.id,
                employee_id=emp.id,
                hours_before=_q(before),
                hours_credited=_q(credited),
                hours_after=_q(total),
                from_classification_id=home_class,
                to_classification_id=cid if to_cls else None,
                from_name=from_cls.name if from_cls else None,
                to_name=to_cls.name if to_cls else None,
            )
        )
        emp.union_step_hours = _q(total)
        if to_cls is not None:
            emp.union_classification_id = cid
            notes.append(step_sentence(emp.full_name, from_cls, to_cls))
    db.flush()
    return notes


def step_sentence(name: str, from_cls, to_cls) -> str:
    a = getattr(from_cls, "name", from_cls)
    b = getattr(to_cls, "name", to_cls)
    return (
        f"{name} reached the hours for the next step and moves from {a} to "
        f"{b}. This run paid {a}'s wage; {b}'s starts with the next pay period."
    )


def run_steps(db: Session, run: PayRun) -> list:
    ids = [s.id for s in run.stubs]
    if not ids:
        return []
    return (
        db.query(PayStubUnionStep)
        .filter(PayStubUnionStep.pay_stub_id.in_(ids))
        .order_by(PayStubUnionStep.id)
        .all()
    )


def step_notes(db: Session, run: PayRun) -> list[str]:
    """What a processed run's page says about steps: who advanced. A void
    run says nothing here; its void answered what it put back."""
    if getattr(run.status, "value", run.status) == "void":
        return []
    out = []
    for st in run_steps(db, run):
        if not st.to_classification_id:
            continue
        emp = db.get(Employee, st.employee_id)
        name = emp.full_name if emp else f"Employee {st.employee_id}"
        out.append(step_sentence(name, st.from_name, st.to_name))
    return out


def undo_steps(db: Session, run: PayRun) -> list[str]:
    """Voiding a run puts back the hours toward the next step and the step
    it moved the employee to, when the employee is still where this run
    left them. When a later run or a person changed the step or the hours
    since, nothing is guessed: the void says so and the employee is left as
    they are."""
    notes = []
    for st in reversed(run_steps(db, run)):
        emp = db.get(Employee, st.employee_id)
        if emp is None:
            continue
        where = st.to_classification_id or st.from_classification_id
        if emp.union_classification_id == where and _q(_d(emp.union_step_hours)) == _q(
            _d(st.hours_after)
        ):
            emp.union_step_hours = st.hours_before
            emp.union_classification_id = st.from_classification_id
        else:
            notes.append(
                f"{emp.full_name}'s apprentice step or hours changed after this "
                f"run, so the void left them as they are; this run had credited "
                f"{_q(st.hours_credited)} hours. Check the step on the employee."
            )
    db.flush()
    return notes


# ---------------------------------------------------------------------------
# A void whose fund lines are already on a bill
# ---------------------------------------------------------------------------


def billed_notes(db: Session, run: PayRun) -> list[str]:
    """For a void run: the standing bills that remitted any of its benefit
    or fund lines, which now include pay that was voided."""
    from app.models.benefits import PayStubBenefit
    from app.services.benefits_engine import live_bills

    ids = [s.id for s in run.stubs]
    if not ids:
        return []
    lines = (
        db.query(PayStubBenefit)
        .filter(
            PayStubBenefit.pay_stub_id.in_(ids),
            PayStubBenefit.remittance_bill_id.isnot(None),
        )
        .all()
    )
    if not lines:
        return []
    live = live_bills(db, {b.remittance_bill_id for b in lines})
    bills = {}
    for b in lines:
        bill = live.get(b.remittance_bill_id)
        if bill is None:
            continue
        got = bills.setdefault(bill.id, [bill, ZERO])
        got[1] += _d(b.employee_amount) + _d(b.employer_amount)
    if not bills:
        return []
    named = ", ".join(
        f"bill {bill.bill_number or bill.id} (${_q(amount):,.2f} of this run's pay)"
        for bill, amount in bills.values()
    )
    one = len(bills) == 1
    return [
        f"This run is void, and its fund lines were already put on "
        f"{'a bill' if one else 'bills'}: {named}. "
        f"{'That bill still includes' if one else 'Those bills still include'} "
        "the voided pay: void or adjust "
        f"{'it' if one else 'them'} under Bills."
    ]


def stub_lines_of_kind(stub: PayStub, kind: str) -> list[PayStubUnionWage]:
    return [w for w in (stub.union_wages or []) if w.line_kind == kind]
