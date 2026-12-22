"""Union payroll, piece 5 (#1654): prevailing-wage jobs, on the same sheets.

A wage determination is entered as a rate sheet like any other: a "local" of
the kind ``prevailing_wage`` stands for the determination, its
classifications and wages are the sheet's, and its fringe amounts are its
funds. A job marked "certified payroll required" can name the determination
that governs it (CertifiedPayrollJob.determination_local_id).

Who this reaches, with Union Payroll on:

- An hourly employee with NO home local who has time on a determination job
  (``figure``). For those hours the employee is paid at least the
  determination's wage for the classification chosen on the time entry
  (else the one remembered for the employee on that job): the larger of
  the employee's own pay rate and the determination's wage, overtime at
  1.5x and double time at 2x of it. The determination's fringes per hour
  (every fund's cell for the classification: an amount per hour, or a
  percent of the determination's straight-time wage) are owed as cash in
  lieu of fringes, added to taxable wages, less the employee's plan credit
  (what the company already pays per hour toward bona fide plans for the
  employee, typed on the Union Payroll page). The cash is paid at straight
  time for every hour worked, overtime and double time included: the
  federal rule is that the overtime premium is figured on the basic rate,
  never on the fringe. The employee's other hours are paid as always.
  Wages and cash are rounded to the cent once per group of hours (job,
  sheet, classification, rate paid, cash rate); the gross is the other
  hours at the own rate (as the pay run figures them) plus the groups.
- A union employee (has a home local) on a determination job is paid by
  the home sheet as today; the run WARNS when the determination's wage plus
  fringes for the comparable classification is higher than the home sheet
  paid, and names the gap (``after_stub``). Pay is not changed.
- Everyone else: nothing here is called, or it returns None and nothing is
  written that changes a figure.

Every stub of a run made with the switch on keeps each of its time entries
that has a job as a PayStubCertifiedEntry (the weekly certified payroll
report reads them): union entries with the wage the sheet paid, prevailing
entries with the determination's wage, fringes, credit and cash, others at
the employee's own rate.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.models.certified_payroll import (
    CertifiedPayrollClass,
    CertifiedPayrollJob,
    PayStubCertifiedEntry,
    PrevailingPlanCredit,
)
from app.models.jobs import Job
from app.models.union_payroll import UnionClassification, UnionLocal
from app.services import earnings_types, union_sheets
from app.services.accounting import _q

ZERO = Decimal("0")
HUNDRED = Decimal("100")
OVERTIME_MULTIPLIER = Decimal("1.5")
DOUBLETIME_MULTIPLIER = Decimal("2")
PER_HOUR_BASES = ("hours_worked", "hours_paid")
# the stub detail keys of this piece's sentences (shown under the run and on
# the stub as notes) and of its cash line
NOTE_PREFIX = "note:prevailing"
# the run's warnings for the employer (a union employee whose home sheet
# pays less than the determination): on the pay run, never on the stub PDF
CHECK_PREFIX = "note:prevailing_check"


class PrevailingProblem(ValueError):
    """A sentence saying why a prevailing-wage stub can't be figured."""


def _d(v) -> Decimal:
    if v is None:
        return ZERO
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _money(v) -> str:
    return f"${_q(_d(v)):,.2f}"


def _rate_words(v) -> str:
    v = _d(v)
    two = _q(v)
    return f"${two:,.2f}" if v == two else f"${v.normalize():,f}"


def _hours(v) -> str:
    return f"{_q(_d(v)):,.2f}"


# ---------------------------------------------------------------------------
# Jobs and determinations
# ---------------------------------------------------------------------------


def certified_job(db: Session, job_id: Optional[int]) -> Optional[CertifiedPayrollJob]:
    """The job's certified payroll settings while it is marked required."""
    if job_id is None:
        return None
    cj = db.query(CertifiedPayrollJob).filter_by(job_id=job_id).first()
    return cj if cj is not None and cj.required else None


def determination(db: Session, job_id: Optional[int]) -> Optional[UnionLocal]:
    """The wage determination that governs a job, or None."""
    cj = certified_job(db, job_id)
    if cj is None or cj.determination_local_id is None:
        return None
    local = db.get(UnionLocal, cj.determination_local_id)
    if local is None or local.kind != "prevailing_wage":
        return None
    return local


def remembered(db: Session, employee_id: int, job_id: int):
    return (
        db.query(CertifiedPayrollClass)
        .filter_by(employee_id=employee_id, job_id=job_id)
        .first()
    )


def plan_credit(db: Session, employee_id: int) -> Decimal:
    row = db.query(PrevailingPlanCredit).filter_by(employee_id=employee_id).first()
    return _d(row.hourly_credit) if row is not None else ZERO


def fringe_per_hour(
    db: Session, det: UnionLocal, sheet, cls: UnionClassification, wage: Decimal
) -> Decimal:
    """The determination's fringes per hour for a classification: each
    active fund's cell, an amount per hour (with its flat part) or a percent
    of the straight-time wage. PrevailingProblem for a fund charged another
    way or paid by the worker: a determination's fringes are the
    employer's, per hour."""
    total = ZERO
    for fund in det.funds:
        if not fund.is_active:
            continue
        cell = union_sheets.fund_cell(sheet, fund.id, cls.id)
        if cell is None:
            continue
        if fund.paid_by != "employer":
            raise PrevailingProblem(
                f"The fringe {fund.name} of the wage determination {det.name} is "
                "marked as paid by the worker. A determination's fringes are "
                "the employer's: mark it paid by the employer on the Union "
                "Payroll page."
            )
        if fund.basis in PER_HOUR_BASES:
            part = _d(cell.rate)
        elif fund.basis == "percent_straight_rate":
            part = wage * _d(cell.rate) / HUNDRED
        else:
            raise PrevailingProblem(
                f"The fringe {fund.name} of the wage determination {det.name} is "
                "charged on a percent of gross or by the month. A "
                "determination's fringe is an amount per hour or a percent of "
                "the straight-time rate: change how it is charged on the "
                "Union Payroll page."
            )
        total += part + _d(cell.flat_amount)
    return total


class _Sheets:
    """The determination sheets and their wages, read once per run."""

    def __init__(self, db: Session):
        self.db = db
        self._sheets: dict = {}
        self._wages: dict = {}

    def sheet(self, local_id: int, day: date):
        key = (local_id, day)
        if key not in self._sheets:
            self._sheets[key] = union_sheets.sheet_in_force(self.db, local_id, day)
        return self._sheets[key]

    def wages(self, sheet) -> dict:
        if sheet.id not in self._wages:
            self._wages[sheet.id] = union_sheets.resolve_wages(self.db, sheet)
        return self._wages[sheet.id]


# ---------------------------------------------------------------------------
# An employee with no home local on a determination job
# ---------------------------------------------------------------------------


@dataclass
class PrevailingPay:
    gross: Decimal = ZERO
    own_part: Decimal = ZERO
    # (job_id, sheet_id, classification_id, second, paid, cash_rate) -> group
    groups: list = field(default_factory=list)
    # time entry id -> what froze for it
    by_entry: dict = field(default_factory=dict)
    cash_total: Decimal = ZERO
    notes: list = field(default_factory=list)


def group_amounts(rows) -> list[dict]:
    """Prevailing-wage hours grouped as the pay run pays them (job, sheet,
    classification, shift wage, rate paid, cash rate), each group's wage and
    cash in lieu rounded to the cent once. ``rows`` are dicts or frozen
    entries with job_id, sheet_id, classification_id, second_wage, rate,
    cash_fringe_rate and the three hours. Used by the run and by the stub,
    so the two always agree."""

    def get(r, k):
        return r[k] if isinstance(r, dict) else getattr(r, k)

    groups: dict = {}
    for r in rows:
        key = (
            get(r, "job_id"),
            get(r, "sheet_id"),
            get(r, "classification_id"),
            bool(get(r, "second_wage")),
            _d(get(r, "rate")),
            _d(get(r, "cash_fringe_rate")),
        )
        g = groups.get(key)
        if g is None:
            g = groups[key] = {
                "job_id": key[0],
                "sheet_id": key[1],
                "classification_id": key[2],
                "classification_name": get(r, "classification_name"),
                "local_name": get(r, "local_name"),
                "second_wage": key[3],
                "rate": key[4],
                "cash_fringe_rate": key[5],
                "determination_wage": _d(get(r, "determination_wage")),
                "fringe_rate": _d(get(r, "fringe_rate")),
                "plan_credit": _d(get(r, "plan_credit")),
                "regular": ZERO,
                "overtime": ZERO,
                "doubletime": ZERO,
            }
        g["regular"] += _d(get(r, "hours_regular"))
        g["overtime"] += _d(get(r, "hours_overtime"))
        g["doubletime"] += _d(get(r, "hours_doubletime"))
    out = []
    for g in groups.values():
        w = g["rate"]
        hours = g["regular"] + g["overtime"] + g["doubletime"]
        g["hours"] = hours
        g["wage_amount"] = _q(
            g["regular"] * w
            + g["overtime"] * w * OVERTIME_MULTIPLIER
            + g["doubletime"] * w * DOUBLETIME_MULTIPLIER
        )
        # straight time for every hour: the premium is on the wage only
        g["cash_amount"] = _q(g["cash_fringe_rate"] * hours)
        out.append(g)
    return out


def figure(db: Session, emp, entries, own_rate) -> Optional[PrevailingPay]:
    """The stub of an hourly employee with no home local whose entries
    include time on a job a wage determination governs; None when none
    does (the run then pays as always). PrevailingProblem with the
    sentence when an entry can't be paid."""
    if emp.union_local_id is not None or not entries:
        return None
    dets = {}
    for te in entries:
        if te.job_id is not None and te.job_id not in dets:
            dets[te.job_id] = determination(db, te.job_id)
    if not any(dets.values()):
        return None
    own = _d(own_rate)
    credit = plan_credit(db, emp.id)
    sheets = _Sheets(db)
    pay = PrevailingPay()
    rows = []
    name = emp.full_name
    for te in sorted(entries, key=lambda x: (x.date, x.id or 0)):
        reg = _d(te.hours_regular)
        ot = _d(te.hours_overtime)
        dt = _d(te.hours_doubletime)
        det = dets.get(te.job_id) if te.job_id is not None else None
        if det is None:
            pay.own_part += reg * own + ot * own * OVERTIME_MULTIPLIER + dt * own * 2
            continue
        if reg + ot + dt <= 0:
            continue
        job = db.get(Job, te.job_id)
        where = f"{name}'s time on {te.date.isoformat()} on {job.name}"
        cid = te.union_classification_id
        if cid is None:
            mem = remembered(db, emp.id, te.job_id)
            cid = mem.determination_classification_id if mem else None
        if cid is None:
            raise PrevailingProblem(
                f"{where} can't be paid: the job follows the wage determination "
                f"{det.name}, and the entry names none of its classifications. "
                "Choose the classification on the time entry."
            )
        cls = db.get(UnionClassification, cid)
        if cls is None or cls.local_id != det.id:
            raise PrevailingProblem(
                f"{where} can't be paid: the job follows the wage determination "
                f"{det.name}, and the entry's classification is not one of its "
                "classifications. Choose one of the determination's on the time "
                "entry."
            )
        sheet = sheets.sheet(det.id, te.date)
        if sheet is None:
            raise PrevailingProblem(
                f"{where} can't be paid: the wage determination {det.name} has no "
                "rate sheet in force that day. Enter or extend it under Union "
                "Payroll."
            )
        try:
            wages = sheets.wages(sheet)
        except union_sheets.SheetProblem as exc:
            raise PrevailingProblem(
                f"{where} can't be paid: the wage determination {det.name}'s "
                f'sheet "{sheet.label}" can\'t be read. {exc}'
            ) from None
        row = wages.get(cls.id)
        if row is None:
            raise PrevailingProblem(
                f"{where} can't be paid: {cls.name} has no wage on the wage "
                f'determination {det.name}\'s sheet "{sheet.label}".'
            )
        second = bool(te.union_second_wage) and row["second_wage"] is not None
        det_wage = _d(row["second_wage"] if second else row["wage"])
        fringe = fringe_per_hour(db, det, sheet, cls, det_wage)
        paid = max(own, det_wage)
        cash_rate = max(ZERO, fringe - credit)
        item = {
            "time_entry_id": te.id,
            "job_id": te.job_id,
            "job_name": job.name,
            "work_date": te.date,
            "local_id": det.id,
            "local_name": det.name,
            "sheet_id": sheet.id,
            "sheet_label": sheet.label,
            "classification_id": cls.id,
            "classification_name": cls.name,
            "second_wage": second,
            "hours_regular": reg,
            "hours_overtime": ot,
            "hours_doubletime": dt,
            "rate": paid,
            "own_rate": own,
            "determination_wage": det_wage,
            "fringe_rate": fringe,
            "plan_credit": credit,
            "cash_fringe_rate": cash_rate,
        }
        pay.by_entry[te.id] = item
        rows.append(item)
    pay.groups = group_amounts(rows)
    names = {r["job_id"]: r["job_name"] for r in rows}
    for g in pay.groups:
        g["job_name"] = names.get(g["job_id"], "")
    wage_total = sum((g["wage_amount"] for g in pay.groups), ZERO)
    pay.cash_total = sum((g["cash_amount"] for g in pay.groups), ZERO)
    pay.gross = pay.own_part + wage_total + pay.cash_total
    pay.notes = _notes(pay.groups)
    return pay


def _notes(groups: list) -> list[str]:
    out = []
    for g in groups:
        parts = [f"{_hours(g['regular'])} regular"]
        if g["overtime"]:
            parts.append(f"{_hours(g['overtime'])} overtime")
        if g["doubletime"]:
            parts.append(f"{_hours(g['doubletime'])} double time")
        if g["rate"] > g["determination_wage"]:
            why = (
                f"the employee's own rate, above the determination's "
                f"{_rate_words(g['determination_wage'])}"
            )
        else:
            why = "the determination's wage"
        line = (
            f"Prevailing wage on {g['job_name']} ({g['local_name']}): "
            f"{', '.join(parts)} hours as {g['classification_name']} at "
            f"{_rate_words(g['rate'])} ({why}) = {_money(g['wage_amount'])}."
        )
        if g["fringe_rate"]:
            credit = (
                f" less the plan credit of {_rate_words(g['plan_credit'])}"
                if g["plan_credit"]
                else ""
            )
            line += (
                f" Fringes {_rate_words(g['fringe_rate'])} an hour{credit}: cash "
                f"in lieu of fringes {_rate_words(g['cash_fringe_rate'])} for each "
                f"of {_hours(g['hours'])} hours, at straight time = "
                f"{_money(g['cash_amount'])}, taxed as wages."
            )
        out.append(line)
    return out


# ---------------------------------------------------------------------------
# After the stub: what freezes, and the union employee's comparison
# ---------------------------------------------------------------------------


def _union_wage_for(union, emp, te, sheets: _Sheets):
    """The union wage line an entry was paid on: its classification (the
    employee's own when it names none) on that classification's local's
    sheet in force on its date, the shift wage when marked. Always the
    ordinary wage line: never a premium, daily minimum or allowance line of
    the sheet's options, which share the classification and the sheet."""
    cid = te.union_classification_id or emp.union_classification_id
    if cid is None:
        return None, None
    cls = sheets.db.get(UnionClassification, cid)
    if cls is None:
        return None, None
    sheet = sheets.sheet(cls.local_id, te.date)
    for ln in union.wages:
        if (
            ln.get("line_kind") is None
            and ln["classification_id"] == cid
            and (sheet is None or ln["sheet_id"] == sheet.id)
            and bool(ln["second_wage"]) == bool(te.union_second_wage)
        ):
            return ln, cls
    return None, cls


def union_fringe_per_hour(fund_lines, classification_id) -> Decimal:
    """What a union stub paid per hour to the employer funds for one cell
    classification: the employer amounts over the hours they were charged
    for (flat monthly funds left out). ``fund_lines`` are dicts or frozen
    PayStubUnionFund rows."""

    def get(r, k):
        return r[k] if isinstance(r, dict) else getattr(r, k)

    amount = ZERO
    hours: dict = {}
    for ln in fund_lines:
        if get(ln, "classification_id") != classification_id:
            continue
        if get(ln, "basis") == "flat_monthly":
            continue
        if get(ln, "paid_by") != "employer":
            continue
        amount += _d(get(ln, "employer_amount"))
        key = get(ln, "sheet_id")
        hours[key] = max(hours.get(key, ZERO), _d(get(ln, "hours_worked")))
    total = sum(hours.values(), ZERO)
    if not total:
        return ZERO
    return (amount / total).quantize(Decimal("0.0001"))


def _comparable(db, emp, te, det, union_cls):
    """The determination classification a union employee's entry compares
    with: the one remembered for the employee on the job, else the one of
    the same name."""
    mem = remembered(db, emp.id, te.job_id)
    if mem is not None and mem.determination_classification_id:
        c = db.get(UnionClassification, mem.determination_classification_id)
        if c is not None and c.local_id == det.id:
            return c
    if union_cls is None:
        return None
    for c in det.classifications:
        if c.name.strip().lower() == union_cls.name.strip().lower():
            return c
    return None


def _gaps(db, emp, entries, union, sheets: _Sheets) -> list[str]:
    out: list[str] = []
    seen = set()
    for te in sorted(entries, key=lambda x: (x.date, x.id or 0)):
        det = determination(db, te.job_id)
        if det is None:
            continue
        line, ucls = _union_wage_for(union, emp, te, sheets)
        if line is None:
            continue
        job = db.get(Job, te.job_id)
        dcls = _comparable(db, emp, te, det, ucls)
        if dcls is None:
            key = ("none", te.job_id, ucls.id if ucls else None)
            if key not in seen:
                seen.add(key)
                out.append(
                    f"{emp.full_name}: {job.name} follows the wage determination "
                    f"{det.name}, which has no classification named "
                    f"{ucls.name if ucls else 'as the entry'}, so the home "
                    "sheet's pay was not compared with it. Choose the "
                    "determination's classification for this employee on the "
                    "job's certified payroll report."
                )
            continue
        sheet = sheets.sheet(det.id, te.date)
        if sheet is None:
            continue
        try:
            row = sheets.wages(sheet).get(dcls.id)
        except union_sheets.SheetProblem:
            row = None
        if row is None:
            continue
        det_wage = _d(row["wage"])
        try:
            det_fringe = fringe_per_hour(db, det, sheet, dcls, det_wage)
        except PrevailingProblem as exc:
            out.append(f"{emp.full_name}: {exc}")
            continue
        u_wage = _d(line["wage"])
        # what the employer funds got per hour for these hours: nothing on
        # hours marked "no employer contributions"; else the stub's
        # employer amounts per hour charged (a member-chosen fund only when
        # the employee turned it on; member and taxed funds never count)
        u_fringe = (
            ZERO
            if getattr(te, "union_no_contribution", False)
            else union_fringe_per_hour(
                union.funds,
                line.get("fund_classification_id") or line["classification_id"],
            )
        )
        gap = _q((det_wage + det_fringe) - (u_wage + u_fringe))
        key = (te.job_id, dcls.id, line["classification_id"], u_wage, u_fringe, gap)
        if gap <= 0 or key in seen:
            continue
        seen.add(key)
        out.append(
            f"{emp.full_name}: on {job.name} the wage determination {det.name} "
            f"pays {dcls.name} {_rate_words(det_wage)} plus "
            f"{_rate_words(det_fringe)} fringes, {_rate_words(det_wage + det_fringe)}"
            f" an hour; the home sheet paid {line['classification_name']} "
            f"{_rate_words(u_wage)} plus {_rate_words(u_fringe)} to the employer "
            f"funds, {_rate_words(u_wage + u_fringe)} an hour, "
            f"{_rate_words(gap)} an hour less. Pay was not changed: check the "
            "agreement against the determination."
        )
    return out


def _freeze(db, stub, te, kind, rate, own, extra=None) -> None:
    row = PayStubCertifiedEntry(
        pay_stub_id=stub.id,
        time_entry_id=te.id,
        job_id=te.job_id,
        work_date=te.date,
        kind=kind,
        second_wage=bool(te.union_second_wage),
        hours_regular=_d(te.hours_regular),
        hours_overtime=_d(te.hours_overtime),
        hours_doubletime=_d(te.hours_doubletime),
        rate=_d(rate),
        own_rate=_d(own),
    )
    for k, v in (extra or {}).items():
        setattr(row, k, v)
    db.add(row)


def _add_notes(stub, notes: list[str], prefix: str = NOTE_PREFIX) -> None:
    if not notes:
        return
    try:
        detail = json.loads(stub.detail_json or "{}")
    except (TypeError, ValueError):
        detail = {}
    if not isinstance(detail, dict):
        detail = {}
    for i, n in enumerate(notes):
        detail[f"{prefix}:{i + 1}"] = n
    stub.detail_json = json.dumps(detail)


def after_stub(db: Session, stub, emp, entries, union, pay, own_rate) -> list[str]:
    """Freeze the stub's time entries for the weekly certified payroll
    report and say what this piece did: the prevailing-wage sentences on the
    stub, and for a union employee on a determination job the warning when
    the determination pays more. Returns the run's warnings. Called with
    Union Payroll on only."""
    if not entries:
        return []
    sheets = _Sheets(db)
    warnings: list[str] = []
    for te in entries:
        if pay is not None:
            item = pay.by_entry.get(te.id)
            if item is not None:
                _freeze(
                    db,
                    stub,
                    te,
                    "prevailing",
                    item["rate"],
                    own_rate,
                    {
                        k: item[k]
                        for k in (
                            "local_id",
                            "local_name",
                            "sheet_id",
                            "sheet_label",
                            "classification_id",
                            "classification_name",
                            "determination_wage",
                            "fringe_rate",
                            "plan_credit",
                            "cash_fringe_rate",
                        )
                    },
                )
                continue
        if te.job_id is None:
            continue
        if union is not None:
            line, _cls = _union_wage_for(union, emp, te, sheets)
            if line is None:
                continue
            part = union.by_entry.get(te.id) or {}
            names = ", ".join(dict.fromkeys(part.get("premium_names") or ()))
            _freeze(
                db,
                stub,
                te,
                "union",
                line["wage"],
                own_rate,
                {
                    "local_id": line["local_id"],
                    "local_name": line["local_name"],
                    "sheet_id": line["sheet_id"],
                    "sheet_label": line["sheet_label"],
                    "classification_id": line["classification_id"],
                    "classification_name": line["classification_name"],
                    "fund_classification_id": line.get("fund_classification_id"),
                    "premium_rate": part.get("premium_rate") or None,
                    "premium_names": names[:200] or None,
                    "minimum_hours": part.get("minimum_hours") or None,
                    "allowance_taxable": part.get("allowance_taxable") or None,
                    "allowance_other": part.get("allowance_other") or None,
                },
            )
        else:
            _freeze(db, stub, te, "own_rate", own_rate, own_rate)
    if pay is not None:
        _add_notes(stub, list(pay.notes))
    elif union is not None:
        warnings = _gaps(db, emp, entries, union, sheets)
        _add_notes(stub, list(warnings), CHECK_PREFIX)
    db.flush()
    return warnings


# ---------------------------------------------------------------------------
# The stub's earnings
# ---------------------------------------------------------------------------


def earning_lines(stub) -> list[dict]:
    """A prevailing-wage stub's earnings: a line per group of hours at the
    determination (job, classification, rate), a line per cash in lieu of
    fringes, and the rest of the gross as hours at the employee's own rate.
    Empty for every other stub."""
    from sqlalchemy.orm import object_session

    db = object_session(stub)
    if db is None or stub.id is None:
        return []
    rows = (
        db.query(PayStubCertifiedEntry)
        .filter_by(pay_stub_id=stub.id, kind="prevailing")
        .order_by(PayStubCertifiedEntry.id)
        .all()
    )
    if not rows:
        return []
    lines = []
    total = ZERO
    for g in group_amounts(rows):
        job = db.get(Job, g["job_id"]) if g["job_id"] else None
        parts = [f"{_hours(g['regular'])} reg"]
        if g["overtime"]:
            parts.append(f"{_hours(g['overtime'])} OT")
        if g["doubletime"]:
            parts.append(f"{_hours(g['doubletime'])} DT")
        on = f", {job.name}" if job else ""
        lines.append(
            {
                "label": (
                    f"{g['classification_name']} (prevailing wage{on}): "
                    f"{', '.join(parts)} hrs at {_rate_words(g['rate'])}"
                ),
                "amount": g["wage_amount"],
            }
        )
        total += g["wage_amount"]
        if g["cash_amount"]:
            lines.append(
                {
                    "label": (
                        f"Cash in lieu of fringes ({g['classification_name']}): "
                        f"{_hours(g['hours'])} hrs at "
                        f"{_rate_words(g['cash_fringe_rate'])}"
                    ),
                    "amount": g["cash_amount"],
                }
            )
            total += g["cash_amount"]
    # its earnings type lines are printed as their own (#1690)
    rest = _q(_d(stub.gross_pay) - total - earnings_types.total_of(stub))
    if rest:
        lines.insert(0, {"label": "Hours at own pay rate", "amount": rest})
    return lines


# ---------------------------------------------------------------------------
# A time entry's classification
# ---------------------------------------------------------------------------


def entry_classification(
    db: Session, emp, classification_id: Optional[int], job_id: Optional[int]
) -> tuple[bool, Optional[str]]:
    """Whether a time entry's classification is a wage determination's
    (this piece decides it), and the sentence it is refused with, if any.
    (False, None) for every other classification: the union rules decide.

    A determination's classification is for an employee with no home local
    (a union employee is paid from the home sheet; the run compares), on a
    job that determination governs."""
    if classification_id is None:
        return False, None
    cls = db.get(UnionClassification, classification_id)
    if cls is None:
        return False, None
    local = db.get(UnionLocal, cls.local_id)
    if local is None or local.kind != "prevailing_wage":
        return False, None
    if emp.union_local_id is not None:
        return True, (
            f"{emp.full_name} has a home local and is paid from its sheet, so a "
            f"time entry can't name a classification of the wage determination "
            f"{local.name}. Choose a classification of the home local; on a "
            "prevailing-wage job the pay run compares the two."
        )
    det = determination(db, job_id)
    if det is None or det.id != local.id:
        return True, (
            f"{cls.name} is a classification of the wage determination "
            f"{local.name}: choose the job that determination governs on the "
            "entry (the job's certified payroll settings name it)."
        )
    return True, None
