"""Union payroll, piece 5 (#1654): the weekly certified payroll report.

The federal weekly certified payroll report for a covered project (the U.S.
Department of Labor's form WH-347 is the public reference for what it
carries), in SlowBooks Pro's own document layout, never a facsimile of the
government form.

One report is ONE job marked "certified payroll required" and ONE week. The
job's first payroll's week-ending date fixes the pay week (the report weeks
end on that weekday, seven days apart) and the payroll numbers (the first
week is 1, each week after one more; a number typed on a saved week carries
on to the weeks after it).

What it reads, never estimating:

- The TIME ENTRIES on the job dated in the week, each as a processed pay
  run (not draft, not void) froze it: PayStubCertifiedEntry, written when
  the run was figured with Union Payroll on. An entry on no run, on a draft
  run, or paid by a run that kept no such record is listed by name and date
  and left off, with the reason.
- The pay stubs those entries were paid on, for gross pay for all work, the
  deductions and the net pay. A pay period need not be the report week (a
  biweekly payroll): the report then shows the pay period's figures, labeled
  with the pay period, on the employee's first row, and says so. Hours and
  the gross earned on this project are always the week's own.

A row is one employee, one classification and one rate: the frozen entry's
classification (a union's or a determination's), else the one typed on the
report for that employee on that job (remembered), else blank and flagged.
Straight time per day is regular hours; overtime per day is overtime plus
double time (the overtime rate column shows both multipliers when there is
double time). The gross earned on this project is each entry's hours at the
rate paid (overtime 1.5x, double time 2x) plus any cash in lieu of fringes
at straight time for every hour, rounded to the cent once per row.

Fringe benefits per hour: a union row shows what the stub paid the employer
funds for that classification, per hour charged (employer amounts over
hours, flat monthly funds left out); a prevailing-wage row shows the plan
credit as paid to plans and the cash in lieu as cash; a row paid at the
employee's own rate shows none (benefit codes are not read in this piece).

Social Security numbers are the last four unless the caller passes
``ssn_for``, the route's door to employee_ssn.full_ssn_for_document (an
administrator signed in, audited per employee per document).
"""

from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable, Optional

from sqlalchemy.orm import Session

from app.models.benefits import PayStubBenefit
from app.models.certified_payroll import (
    FRINGE_CHOICES,
    CertifiedPayrollClass,
    CertifiedPayrollJob,
    CertifiedPayrollReport,
    PayStubCertifiedEntry,
)
from app.models.jobs import Job
from app.models.payroll import Employee, PayRun, PayRunStatus, PayStub
from app.models.time_entries import TimeEntry
from app.models.union_payroll import PayStubUnionFund, UnionLocal
from app.services.accounting import _q
from app.services.local_tax import stub_total
from app.services.prevailing import union_fringe_per_hour

ZERO = Decimal("0")
OT = Decimal("1.5")
DT = Decimal("2")
DAY_NAMES = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
FRINGE_WORDS = {
    "plans": "Fringe benefits paid to approved plans, funds or programs",
    "cash": "Fringe benefits paid in cash",
    "exceptions": "Exceptions (listed below)",
}
ROLE_WORDS = {"prime": "Prime contractor", "sub": "Subcontractor"}
NO_CLASS = "Classification needed"


class ReportProblem(ValueError):
    """A sentence saying why the report can't be made as asked."""


def _d(v) -> Decimal:
    if v is None:
        return ZERO
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _name(emp: Optional[Employee]) -> str:
    if emp is None:
        return ""
    return ", ".join(x for x in (emp.last_name, emp.first_name) if x)


def masked(last_four: Optional[str]) -> str:
    """The last four as a printed report shows them: XXX-XX-1234."""
    return f"XXX-XX-{last_four}" if last_four else ""


def parse_week(value) -> date:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        raise ReportProblem(
            "Choose the week-ending date as YYYY-MM-DD, like 2026-07-11."
        ) from None


# ---------------------------------------------------------------------------
# A job's settings
# ---------------------------------------------------------------------------


def settings_row(db: Session, job_id: int) -> Optional[CertifiedPayrollJob]:
    return db.query(CertifiedPayrollJob).filter_by(job_id=job_id).first()


def _next_weekday(d: date, weekday: int) -> date:
    """The day on or after ``d`` that falls on ``weekday`` (Mon=0)."""
    return d + timedelta(days=(weekday - d.weekday()) % 7)


def settings_json(db: Session, job: Job) -> dict:
    """A job's certified payroll settings, or the defaults from the job when
    it is not marked yet (the project's name, site and number; the first
    week ending on the Saturday on or after the job's start)."""
    cj = settings_row(db, job.id)
    det = (
        db.get(UnionLocal, cj.determination_local_id)
        if cj and cj.determination_local_id
        else None
    )
    start = job.start_date or date.today()
    return {
        "job_id": job.id,
        "job_name": job.name,
        "job_full_name": job.full_name,
        "marked": cj is not None,
        "required": bool(cj.required) if cj else False,
        "project_name": (cj.project_name if cj else None) or job.name,
        "project_location": (cj.project_location if cj else None)
        or (job.site_address or ""),
        "project_number": (cj.project_number if cj else None) or (job.job_number or ""),
        "awarding_party": (cj.awarding_party if cj else None) or "",
        "role": cj.role if cj else "prime",
        "first_week_ending": (
            cj.first_week_ending if cj else _next_weekday(start, 5)
        ).isoformat(),
        "determination_local_id": cj.determination_local_id if cj else None,
        "determination_name": det.name if det else None,
        "signer_name": (cj.signer_name if cj else None) or "",
        "signer_title": (cj.signer_title if cj else None) or "",
    }


def save_settings(db: Session, job: Job, data: dict) -> CertifiedPayrollJob:
    cj = settings_row(db, job.id)
    if cj is None:
        cj = CertifiedPayrollJob(job_id=job.id)
        db.add(cj)
    det_id = data.get("determination_local_id")
    if det_id is not None:
        det = db.get(UnionLocal, det_id)
        if det is None or det.kind != "prevailing_wage":
            raise ReportProblem(
                "The determination chosen is not a wage determination on file. "
                "Add it on the Union Payroll page as a local of the kind "
                "Prevailing wage determination."
            )
    for k in (
        "required",
        "project_name",
        "project_location",
        "project_number",
        "awarding_party",
        "role",
        "first_week_ending",
        "determination_local_id",
        "signer_name",
        "signer_title",
    ):
        if k in data:
            setattr(cj, k, data[k])
    if cj.required is None:
        cj.required = True
    if cj.first_week_ending is None:
        raise ReportProblem("Enter the first payroll's week-ending date.")
    db.flush()
    return cj


# ---------------------------------------------------------------------------
# Weeks and numbers
# ---------------------------------------------------------------------------


def _check_week(cj: CertifiedPayrollJob, we: date, job: Job) -> int:
    """The week's place counting from the first (0 for the first week)."""
    first = cj.first_week_ending
    days = (we - first).days
    if days < 0:
        raise ReportProblem(
            f"{job.name}'s first certified payroll week ends "
            f"{first.strftime('%m/%d/%Y')}: choose that week or a later one."
        )
    if days % 7:
        raise ReportProblem(
            f"{job.name}'s pay weeks end on a {first.strftime('%A')}: "
            f"{we.strftime('%m/%d/%Y')} is a {we.strftime('%A')}."
        )
    return days // 7


def default_number(db: Session, cj: CertifiedPayrollJob, we: date, place: int) -> int:
    """The week's payroll number: one more per week after the latest saved
    week before it (so a corrected number carries on), else its place
    counting from the first week as 1."""
    prior = (
        db.query(CertifiedPayrollReport)
        .filter(
            CertifiedPayrollReport.job_id == cj.job_id,
            CertifiedPayrollReport.week_ending < we,
        )
        .order_by(CertifiedPayrollReport.week_ending.desc())
        .first()
    )
    if prior is not None:
        return prior.payroll_number + (we - prior.week_ending).days // 7
    return place + 1


def weeks(db: Session, job: Job) -> list[dict]:
    """The weeks of a job to choose from: each saved week, and each week
    with time on the job, newest first."""
    cj = settings_row(db, job.id)
    if cj is None:
        return []
    first = cj.first_week_ending
    found: dict = {}
    for r in db.query(CertifiedPayrollReport).filter_by(job_id=job.id):
        found[r.week_ending] = {"saved": True, "number": r.payroll_number}
    dates = (
        db.query(TimeEntry.date)
        .filter(TimeEntry.job_id == job.id, TimeEntry.date > first - timedelta(days=7))
        .distinct()
        .all()
    )
    for (d,) in dates:
        we = d + timedelta(days=(first - d).days % 7)
        found.setdefault(we, {"saved": False, "number": None})
    out = []
    for we in sorted(found, reverse=True):
        place = (we - first).days // 7
        info = found[we]
        out.append(
            {
                "week_ending": we.isoformat(),
                "payroll_number": info["number"] or default_number(db, cj, we, place),
                "saved": info["saved"],
            }
        )
    return out


# ---------------------------------------------------------------------------
# The report
# ---------------------------------------------------------------------------


@dataclass
class _Row:
    employee: Employee
    classification: str
    kind: str
    rate: Decimal
    cash_rate: Decimal
    plan_fringe: Optional[Decimal]
    needs_classification: bool = False
    # a union row: the per-hour premium paid on its hours (named), the
    # hours paid to reach the daily minimum, the day's allowances
    premium: Decimal = ZERO
    premium_names: str = ""
    minimum_hours: Decimal = ZERO
    allowance_taxable: Decimal = ZERO
    allowance_other: Decimal = ZERO
    st: list = field(default_factory=lambda: [ZERO] * 7)
    ot: list = field(default_factory=lambda: [ZERO] * 7)
    dt_hours: Decimal = ZERO
    money: Decimal = ZERO  # unrounded gross on the project

    @property
    def total_st(self) -> Decimal:
        return sum(self.st, ZERO)

    @property
    def rate_paid(self) -> Decimal:
        """The straight-time rate actually paid: the wage and any premium."""
        return self.rate + self.premium

    @property
    def total_ot(self) -> Decimal:
        return sum(self.ot, ZERO)


def _unpaid_reason(db: Session, te: TimeEntry, runs: dict) -> str:
    if te.pay_run_id is None:
        status = getattr(te.status, "value", te.status) or "draft"
        return f"not on a pay run yet ({status})"
    run = runs.get(te.pay_run_id) or db.get(PayRun, te.pay_run_id)
    runs[te.pay_run_id] = run
    st = getattr(run.status, "value", run.status) if run else ""
    if st == "draft":
        return f"on pay run #{run.id}, a draft not processed yet"
    return (
        f"paid on pay run #{run.id}, which kept no certified payroll record "
        "(made before this report existed or with Union Payroll off)"
    )


def _stub_money(db: Session, stubs: list[PayStub], week_start: date, we: date) -> dict:
    gross = fica = fed = state = total = net = reimb = ZERO
    other: dict = {}
    periods = []
    covers_more = False
    for s in sorted(stubs, key=lambda x: (x.pay_run.period_start, x.id)):
        run = s.pay_run
        gross += _d(s.gross_pay)
        fica += _d(s.ss_tax) + _d(s.medicare_tax)
        fed += _d(s.federal_tax)
        state += _d(s.state_tax)
        named = ZERO
        for b in db.query(PayStubBenefit).filter_by(pay_stub_id=s.id):
            amt = _d(b.employee_amount)
            if amt:
                other[b.name] = other.get(b.name, ZERO) + amt
                named += amt
        for label, amt in (
            ("Other state withholding", _d(s.state_other_employee) - stub_total(s)),
            ("Local taxes", stub_total(s)),  # from jurisdictions (#1691)
            ("Garnishments", _d(s.garnishments)),
            (
                "Other deductions",
                _d(s.pretax_deductions) + _d(s.posttax_deductions) - named,
            ),
        ):
            if _q(amt):
                other[label] = other.get(label, ZERO) + amt
        total += (
            _d(s.ss_tax)
            + _d(s.medicare_tax)
            + _d(s.federal_tax)
            + _d(s.state_tax)
            + _d(s.state_other_employee)
            + _d(s.pretax_deductions)
            + _d(s.posttax_deductions)
            + _d(s.garnishments)
        )
        net += _d(s.net_pay)
        reimb += _d(s.reimbursements)
        periods.append(
            {
                "pay_run_id": run.id,
                "period_start": run.period_start,
                "period_end": run.period_end,
                "pay_date": run.pay_date,
            }
        )
        if run.period_start < week_start or run.period_end > we:
            covers_more = True
    return {
        "gross_all_work": _q(gross),
        "fica": _q(fica),
        "federal": _q(fed),
        "state": _q(state),
        "other": [{"name": k, "amount": _q(v)} for k, v in other.items() if _q(v)],
        "total_deductions": _q(total),
        "net": _q(net),
        "reimbursements": _q(reimb),
        "periods": periods,
        "covers_more_than_week": covers_more,
    }


def _classification(
    db: Session, f: PayStubCertifiedEntry, emp: Employee, job_id: int, cache: dict
) -> tuple[str, bool]:
    if f.classification_name:
        return f.classification_name, False
    key = emp.id
    if key not in cache:
        mem = (
            db.query(CertifiedPayrollClass)
            .filter_by(employee_id=emp.id, job_id=job_id)
            .first()
        )
        cache[key] = (mem.classification or "").strip() if mem else ""
    typed = cache[key]
    return (typed, False) if typed else ("", True)


def build(db: Session, job_id: int, week_ending) -> dict:
    """The week's report as data (Social Security numbers are not in it)."""
    job = db.get(Job, job_id)
    if job is None:
        raise ReportProblem("That job is not on file.")
    cj = settings_row(db, job.id)
    if cj is None:
        raise ReportProblem(
            f"{job.name} is not marked for certified payroll. Mark it first: "
            "Certified Payroll, Mark a Job."
        )
    we = parse_week(week_ending)
    place = _check_week(cj, we, job)
    start = we - timedelta(days=6)
    days = [start + timedelta(days=i) for i in range(7)]

    entries = (
        db.query(TimeEntry)
        .filter(
            TimeEntry.job_id == job.id,
            TimeEntry.date >= start,
            TimeEntry.date <= we,
            TimeEntry.source.is_(None),
        )
        .order_by(TimeEntry.date, TimeEntry.id)
        .all()
    )
    ids = [te.id for te in entries]
    frozen: dict = {}
    if ids:
        q = (
            db.query(PayStubCertifiedEntry)
            .join(PayStub, PayStubCertifiedEntry.pay_stub_id == PayStub.id)
            .join(PayRun, PayStub.pay_run_id == PayRun.id)
            .filter(
                PayStubCertifiedEntry.time_entry_id.in_(ids),
                PayRun.status == PayRunStatus.PROCESSED,
            )
            .order_by(PayStubCertifiedEntry.id)
        )
        for f in q:
            frozen[f.time_entry_id] = f

    runs: dict = {}
    unpaid = []
    for te in entries:
        if te.id in frozen:
            continue
        hours = _d(te.hours_regular) + _d(te.hours_overtime) + _d(te.hours_doubletime)
        if hours <= 0:
            continue
        unpaid.append(
            {
                "time_entry_id": te.id,
                "employee_id": te.employee_id,
                "employee_name": _name(te.employee),
                "date": te.date,
                "hours": _q(hours),
                "reason": _unpaid_reason(db, te, runs),
            }
        )

    rows: dict = {}
    stubs_by_emp: dict = {}
    class_cache: dict = {}
    fringe_cache: dict = {}
    for te in entries:
        f = frozen.get(te.id)
        if f is None:
            continue
        stub = db.get(PayStub, f.pay_stub_id)
        emp = stub.employee
        stubs_by_emp.setdefault(emp.id, {})[stub.id] = stub
        label, needs = _classification(db, f, emp, job.id, class_cache)
        cash = _d(f.cash_fringe_rate)
        if f.kind == "union" and getattr(te, "union_no_contribution", False):
            # hours marked "no employer contributions": no fund got anything
            plan = ZERO
        elif f.kind == "union":
            cid = f.fund_classification_id or f.classification_id
            key = (stub.id, cid)
            if key not in fringe_cache:
                lines = db.query(PayStubUnionFund).filter_by(pay_stub_id=stub.id).all()
                fringe_cache[key] = union_fringe_per_hour(lines, cid)
            plan = fringe_cache[key]
        elif f.kind == "prevailing" and _d(f.plan_credit):
            # the part of the determination's fringes paid to plans
            plan = _q(min(_d(f.plan_credit), _d(f.fringe_rate)))
        else:
            plan = None
        rate = _d(f.rate)
        premium = _d(f.premium_rate)
        pnames = f.premium_names or ""
        rkey = (emp.id, label.lower(), f.kind, rate, premium, pnames, cash, plan)
        r = rows.get(rkey)
        if r is None:
            r = rows[rkey] = _Row(emp, label, f.kind, rate, cash, plan, needs)
            r.premium, r.premium_names = premium, pnames
        i = (f.work_date - start).days
        reg, ot, dt = _d(f.hours_regular), _d(f.hours_overtime), _d(f.hours_doubletime)
        paid = rate + premium
        minimum = _d(f.minimum_hours)
        r.st[i] += reg
        r.ot[i] += ot + dt
        r.dt_hours += dt
        r.minimum_hours += minimum
        r.allowance_taxable += _d(f.allowance_taxable)
        r.allowance_other += _d(f.allowance_other)
        # the hours at the rate paid (a premium weighted as the wage), the
        # minimum's hours at the wage at straight time (no premium: the
        # pay run pays them so), cash in lieu at straight time per hour
        r.money += (
            reg * paid
            + ot * paid * OT
            + dt * paid * DT
            + minimum * rate
            + cash * (reg + ot + dt)
        )

    ordered = sorted(
        rows.values(),
        key=lambda r: (
            (r.employee.last_name or "").lower(),
            (r.employee.first_name or "").lower(),
            r.employee.id,
            r.classification.lower(),
            r.rate_paid,
            r.premium_names,
        ),
    )
    money = {
        emp_id: _stub_money(db, list(stubs.values()), start, we)
        for emp_id, stubs in stubs_by_emp.items()
    }

    saved = (
        db.query(CertifiedPayrollReport)
        .filter_by(job_id=job.id, week_ending=we)
        .first()
    )
    det = (
        db.get(UnionLocal, cj.determination_local_id)
        if cj.determination_local_id
        else None
    )
    any_cash = any(r.cash_rate for r in ordered)
    any_union = any(r.kind == "union" for r in ordered)
    default_choice = "cash" if any_cash and not any_union else "plans"
    exceptions = []
    if saved is not None and saved.exceptions_json:
        try:
            exceptions = [
                {
                    "classification": str(x.get("classification") or ""),
                    "explanation": str(x.get("explanation") or ""),
                }
                for x in json.loads(saved.exceptions_json)
                if isinstance(x, dict)
            ]
        except (TypeError, ValueError):
            exceptions = []
    deduction_names = []
    for m in money.values():
        if m["fica"]:
            deduction_names.append("Social Security and Medicare")
        if m["federal"]:
            deduction_names.append("federal income tax withholding")
        if m["state"]:
            deduction_names.append("state income tax withholding")
        deduction_names.extend(o["name"] for o in m["other"])
    seen = set()
    deduction_names = [
        x for x in deduction_names if not (x.lower() in seen or seen.add(x.lower()))
    ]

    report = {
        "job": job,
        "job_id": job.id,
        "job_name": job.name,
        "settings": settings_json(db, job),
        "determination_name": det.name if det else None,
        "week_ending": we,
        "week_start": start,
        "days": days,
        "payroll_number": (
            saved.payroll_number if saved else default_number(db, cj, we, place)
        ),
        "saved": saved is not None,
        "rows": ordered,
        "money": money,
        "unpaid": unpaid,
        "no_work": not ordered and not unpaid,
        "statement": {
            "signer_name": (saved.signer_name if saved else None)
            or cj.signer_name
            or "",
            "signer_title": (saved.signer_title if saved else None)
            or cj.signer_title
            or "",
            "fringe_choice": (saved.fringe_choice if saved else None) or default_choice,
            "exceptions": exceptions,
            "remarks": (saved.remarks if saved else None) or "",
            "deductions": deduction_names,
        },
        "printed_at": saved.printed_at if saved else None,
        "prepared": date.today(),
        "total_st": _q(sum((r.total_st for r in ordered), ZERO)),
        "total_ot": _q(sum((r.total_ot for r in ordered), ZERO)),
        "total_minimum": _q(sum((r.minimum_hours for r in ordered), ZERO)),
        "total_allowances": _q(
            sum((r.allowance_taxable + r.allowance_other for r in ordered), ZERO)
        ),
        "total_gross_project": _q(sum((_q(r.money) for r in ordered), ZERO)),
        "needs_classification": [
            {"employee_id": r.employee.id, "employee_name": _name(r.employee)}
            for r in ordered
            if r.needs_classification
        ],
    }
    report["digest"] = digest(report)
    report["changed_since_printed"] = bool(
        saved is not None
        and saved.printed_digest
        and saved.printed_digest != report["digest"]
    )
    return report


# ---------------------------------------------------------------------------
# What each output prints
# ---------------------------------------------------------------------------


def _n(v) -> str:
    return f"{_q(_d(v)):.2f}"


def lines(
    report: dict, ssn_for: Optional[Callable[[Employee], Optional[str]]] = None
) -> list[dict]:
    """The rows as printed, in order. The pay period's money (gross for all
    work, deductions, net) is on each employee's first row only."""
    out = []
    shown_ssn: dict = {}
    first_seen: set = set()
    for r in report["rows"]:
        emp = r.employee
        if emp.id not in shown_ssn:
            full = ssn_for(emp) if ssn_for is not None else None
            shown_ssn[emp.id] = full or masked(emp.ssn_last_four)
        first = emp.id not in first_seen
        first_seen.add(emp.id)
        paid = r.rate_paid
        dt_rate = _q(paid * DT) if r.dt_hours else None
        out.append(
            {
                "employee_id": emp.id,
                "name": _name(emp),
                "last_name": emp.last_name or "",
                "first_name": emp.first_name or "",
                # the company's own number (2.33.1), printed under the name
                # when there is one; None prints nothing
                "employee_number": emp.employee_number or None,
                "ssn": shown_ssn[emp.id],
                "classification": r.classification or NO_CLASS,
                "needs_classification": r.needs_classification,
                "kind": r.kind,
                "st": [_q(h) for h in r.st],
                "ot": [_q(h) for h in r.ot],
                "total_st": _q(r.total_st),
                "total_ot": _q(r.total_ot),
                "minimum_hours": _q(r.minimum_hours),
                "total_hours": _q(r.total_st + r.total_ot + r.minimum_hours),
                "rate_st": _q(paid) if paid == _q(paid) else paid,
                "rate_ot": _q(paid * OT),
                "rate_base": _q(r.rate) if r.rate == _q(r.rate) else r.rate,
                "premium": (
                    None
                    if not r.premium
                    else (_q(r.premium) if r.premium == _q(r.premium) else r.premium)
                ),
                "premium_names": r.premium_names,
                "allowance_taxable": _q(r.allowance_taxable),
                "allowance_other": _q(r.allowance_other),
                "rate_dt": dt_rate,
                "cash_fringe": _q(r.cash_rate) if r.cash_rate else None,
                "plan_fringe": None if r.plan_fringe is None else _q(r.plan_fringe),
                "gross_project": _q(r.money),
                "first": first,
                "money": report["money"].get(emp.id) if first else None,
            }
        )
    return out


def digest(report: dict) -> str:
    """A fingerprint of the week's figures (never a Social Security
    number), to tell a printed week has changed since."""
    body = {
        "rows": [
            # an identifier, not a figure: a number typed on an employee
            # later is no change to a printed week
            {
                k: v
                for k, v in ln.items()
                if k not in ("ssn", "first", "employee_number")
            }
            for ln in lines(report)
        ],
        "unpaid": [(u["time_entry_id"], str(u["hours"])) for u in report["unpaid"]],
        "number": report["payroll_number"],
    }
    raw = json.dumps(body, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _money_json(m: Optional[dict]) -> Optional[dict]:
    if m is None:
        return None
    return {
        **{k: float(v) for k, v in m.items() if isinstance(v, Decimal)},
        "other": [
            {"name": o["name"], "amount": float(o["amount"])} for o in m["other"]
        ],
        "periods": [
            {k: (v.isoformat() if isinstance(v, date) else v) for k, v in p.items()}
            for p in m["periods"]
        ],
        "covers_more_than_week": m["covers_more_than_week"],
    }


def as_json(report: dict) -> dict:
    """The report for the screen: Social Security numbers masked to the
    last four, always."""
    from app.services import employee_ssn

    num = lambda v: None if v is None else float(v)  # noqa: E731
    out_lines = []
    for ln in lines(report):
        emp_masked = employee_ssn.masked(
            next(
                r.employee.ssn_last_four
                for r in report["rows"]
                if r.employee.id == ln["employee_id"]
            )
        )
        out_lines.append(
            {
                "employee_id": ln["employee_id"],
                "name": ln["name"],
                "employee_number": ln["employee_number"],
                "ssn_masked": emp_masked,
                "classification": ln["classification"],
                "needs_classification": ln["needs_classification"],
                "kind": ln["kind"],
                "st": [float(h) for h in ln["st"]],
                "ot": [float(h) for h in ln["ot"]],
                "total_st": float(ln["total_st"]),
                "total_ot": float(ln["total_ot"]),
                "total_hours": float(ln["total_hours"]),
                "minimum_hours": float(ln["minimum_hours"]),
                "rate_st": float(ln["rate_st"]),
                "rate_ot": float(ln["rate_ot"]),
                "rate_base": float(ln["rate_base"]),
                "premium": num(ln["premium"]),
                "premium_names": ln["premium_names"],
                "allowance_taxable": float(ln["allowance_taxable"]),
                "allowance_other": float(ln["allowance_other"]),
                "rate_dt": num(ln["rate_dt"]),
                "cash_fringe": num(ln["cash_fringe"]),
                "plan_fringe": num(ln["plan_fringe"]),
                "gross_project": float(ln["gross_project"]),
                "first": ln["first"],
                "money": _money_json(ln["money"]),
            }
        )
    st = report["statement"]
    return {
        "job_id": report["job_id"],
        "job_name": report["job_name"],
        "settings": report["settings"],
        "determination_name": report["determination_name"],
        "week_ending": report["week_ending"].isoformat(),
        "week_start": report["week_start"].isoformat(),
        "days": [
            {"date": d.isoformat(), "name": DAY_NAMES[(d.weekday() + 1) % 7]}
            for d in report["days"]
        ],
        "payroll_number": report["payroll_number"],
        "saved": report["saved"],
        "lines": out_lines,
        "unpaid": [
            {**u, "date": u["date"].isoformat(), "hours": float(u["hours"])}
            for u in report["unpaid"]
        ],
        "no_work": report["no_work"],
        "statement": {**st, "fringe_words": FRINGE_WORDS},
        "printed_at": (
            report["printed_at"].isoformat() if report["printed_at"] else None
        ),
        "changed_since_printed": report["changed_since_printed"],
        "prepared": report["prepared"].isoformat(),
        "total_st": float(report["total_st"]),
        "total_ot": float(report["total_ot"]),
        "total_minimum": float(report["total_minimum"]),
        "total_allowances": float(report["total_allowances"]),
        "total_gross_project": float(report["total_gross_project"]),
        "needs_classification": report["needs_classification"],
        "role_words": ROLE_WORDS.get(report["settings"]["role"], ""),
    }


CSV_HEAD = (
    ["payroll_number", "week_ending", "project", "project_number"]
    + ["last_name", "first_name", "id_number", "classification"]
    + [
        f"{d}_{k}"
        for d in ("day1", "day2", "day3", "day4", "day5", "day6", "day7")
        for k in ("st", "ot")
    ]
    + ["total_st", "total_ot", "total_hours", "rate_st", "rate_ot", "rate_dt"]
    + ["cash_in_lieu_per_hour", "plan_fringe_per_hour", "gross_this_project"]
    + ["minimum_pay_hours", "base_rate", "premium_per_hour", "premium"]
    + ["allowances_taxable", "allowances_not_taxable"]
    + [
        "gross_all_work",
        "pay_period",
        "social_security_medicare",
        "federal_withholding",
    ]
    + ["state_withholding", "other_deductions", "total_deductions", "net_pay"]
)


def _rate(v) -> str:
    v = _d(v)
    return f"{v:.2f}" if v == _q(v) else str(v)


def csv_text(
    report: dict, ssn_for: Optional[Callable[[Employee], Optional[str]]] = None
) -> str:
    """One row per employee line (employee, classification, rate), plain
    numbers. day1 is the first day of the week. The pay period's money is on
    each employee's first line only, blank on the others, so a column adds
    up."""
    from app.services.csv_export import _SafeWriter

    buf = io.StringIO()
    w = _SafeWriter(buf)
    w.writerow(CSV_HEAD)
    s = report["settings"]

    def opt(v):
        return "" if v is None else _n(v)

    for ln in lines(report, ssn_for):
        m = ln["money"]
        days = []
        for i in range(7):
            days += [_n(ln["st"][i]), _n(ln["ot"][i])]
        if m is not None:
            period = "; ".join(
                f"{p['period_start'].isoformat()} to {p['period_end'].isoformat()}"
                for p in m["periods"]
            )
            money = [
                _n(m["gross_all_work"]),
                period,
                _n(m["fica"]),
                _n(m["federal"]),
                _n(m["state"]),
                "; ".join(f"{o['name']} {_n(o['amount'])}" for o in m["other"]),
                _n(m["total_deductions"]),
                _n(m["net"]),
            ]
        else:
            money = [""] * 8
        w.writerow(
            [
                report["payroll_number"],
                report["week_ending"].isoformat(),
                s["project_name"],
                s["project_number"],
                ln["last_name"],
                ln["first_name"],
                ln["ssn"],
                ln["classification"],
                *days,
                _n(ln["total_st"]),
                _n(ln["total_ot"]),
                _n(ln["total_hours"]),
                _rate(ln["rate_st"]),
                _n(ln["rate_ot"]),
                opt(ln["rate_dt"]),
                opt(ln["cash_fringe"]),
                opt(ln["plan_fringe"]),
                _n(ln["gross_project"]),
                _n(ln["minimum_hours"]),
                _rate(ln["rate_base"]),
                "" if ln["premium"] is None else _rate(ln["premium"]),
                ln["premium_names"],
                _n(ln["allowance_taxable"]),
                _n(ln["allowance_other"]),
                *money,
            ]
        )
    return buf.getvalue()


def file_stem(report: dict) -> list:
    return [
        "Certified-Payroll",
        report["job_name"],
        f"No-{report['payroll_number']}",
        report["week_ending"].isoformat(),
    ]


def render_html(
    db: Session,
    report: dict,
    ssn_for: Optional[Callable[[Employee], Optional[str]]] = None,
) -> str:
    """The printed report (certified_payroll.html): landscape, the
    Statement of Compliance after the table, the footer once at the end."""
    from app.services.payroll_documents import employer_block
    from app.services.pdf_service import _render
    from app.services.settings_service import get_all_settings

    settings = get_all_settings(db)
    return _render(
        "certified_payroll.html",
        settings,
        report=report,
        rows=lines(report, ssn_for),
        employer=employer_block(db),
        day_names=[DAY_NAMES[(d.weekday() + 1) % 7] for d in report["days"]],
        fringe_words=FRINGE_WORDS,
        role_words=ROLE_WORDS,
        landscape=True,
    )


# ---------------------------------------------------------------------------
# Saving a week
# ---------------------------------------------------------------------------


def saved_row(db: Session, job_id: int, we: date) -> Optional[CertifiedPayrollReport]:
    return (
        db.query(CertifiedPayrollReport)
        .filter_by(job_id=job_id, week_ending=we)
        .first()
    )


def save_week(db: Session, job_id: int, week_ending, data: dict) -> dict:
    """Save a week's number and Statement of Compliance; the signer is
    remembered on the job for the next week. The figures are never saved:
    they are read again each time."""
    report = build(db, job_id, week_ending)
    we = report["week_ending"]
    row = saved_row(db, job_id, we)
    if row is None:
        row = CertifiedPayrollReport(
            job_id=job_id, week_ending=we, payroll_number=report["payroll_number"]
        )
        db.add(row)
    choice = data.get("fringe_choice")
    if choice is not None and choice not in FRINGE_CHOICES:
        raise ReportProblem(
            "Choose how fringe benefits were paid: plans, cash or exceptions."
        )
    if "payroll_number" in data and data["payroll_number"] is not None:
        n = int(data["payroll_number"])
        if n < 1:
            raise ReportProblem("A payroll number is 1 or more.")
        row.payroll_number = n
    for k in ("signer_name", "signer_title", "remarks"):
        if k in data:
            row.__setattr__(k, (data[k] or "").strip() or None)
    if choice is not None:
        row.fringe_choice = choice
    elif not row.fringe_choice:
        row.fringe_choice = report["statement"]["fringe_choice"]
    if "exceptions" in data and data["exceptions"] is not None:
        kept = [
            {
                "classification": (x.get("classification") or "").strip()[:120],
                "explanation": (x.get("explanation") or "").strip()[:1000],
            }
            for x in data["exceptions"]
            if (x.get("classification") or "").strip()
            or (x.get("explanation") or "").strip()
        ]
        row.exceptions_json = json.dumps(kept) if kept else None
    cj = settings_row(db, job_id)
    if row.signer_name:
        cj.signer_name = row.signer_name
    if row.signer_title:
        cj.signer_title = row.signer_title
    db.flush()
    return build(db, job_id, we)


def mark_printed(db: Session, report: dict) -> None:
    """Keep the digest of what was printed or exported, so a later change
    (a run voided, time paid late) is said on the page."""
    row = saved_row(db, report["job_id"], report["week_ending"])
    if row is None:
        row = CertifiedPayrollReport(
            job_id=report["job_id"],
            week_ending=report["week_ending"],
            payroll_number=report["payroll_number"],
            fringe_choice=report["statement"]["fringe_choice"],
            signer_name=report["statement"]["signer_name"] or None,
            signer_title=report["statement"]["signer_title"] or None,
        )
        db.add(row)
    row.printed_digest = report["digest"]
    row.printed_at = datetime.now(timezone.utc)
    db.flush()


def remember_class(
    db: Session, employee_id: int, job_id: int, data: dict
) -> CertifiedPayrollClass:
    """Remember, for one employee on one job, the classification typed on
    the report and/or the determination classification a union employee is
    compared with; only the keys sent change."""
    row = (
        db.query(CertifiedPayrollClass)
        .filter_by(employee_id=employee_id, job_id=job_id)
        .first()
    )
    if row is None:
        row = CertifiedPayrollClass(employee_id=employee_id, job_id=job_id)
        db.add(row)
    if "classification" in data:
        row.classification = (data["classification"] or "").strip()[:120] or None
    if "determination_classification_id" in data:
        row.determination_classification_id = data["determination_classification_id"]
    db.flush()
    return row
