"""Earnings types (#1690): the pay items a company sets up itself, and the
lines a pay stub is paid of them.

A line is figured here and added to the stub's gross. Everything else about
the stub follows from two facts the line carries:

- which taxes it is subject to. Each tax's wages are the gross less the
  lines that tax does not apply to (`not_subject`), beside the pre-tax
  deductions that already reduce them. The paycheck
  (payroll_service.calculate_withholdings), the year-to-date wage bases and
  every tax form read the same sums (payroll_service.stub_taxable_wages).
- its expense account. The run's entry debits it instead of the gross wages
  account; with none set the amount stays in gross wages.

A line that is not paid in cash (#1729) is the exception: it is added to the
wages of the taxes it is subject to and to nothing else. It is not in the
stub's gross or net pay, and it posts nothing (what it stands for, such as a
health premium, was booked where the company paid it). The employer side of a
benefit code marked taxable to the employee is the same kind of wages; one
stub's of both are read by `non_cash_of`.

Overtime: a pay run figures no overtime of its own. It pays the overtime
hours typed on it, or the ones each time entry already carries. A type whose
hours count toward overtime therefore changes no pay by itself: the run
totals those hours with the stub's own and says when they average more than
40 a week, so whoever runs payroll can move hours to overtime.
"""

from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.models.accounts import Account
from app.models.earnings_types import HOURS_METHODS, EarningsType, PayStubEarning
from app.models.payroll import Employee, PayType
from app.services.accounting import _q
from app.services.payroll_accounts import PIECE_BY_KEY, account_problem

ZERO = Decimal("0")
ANNUAL_HOURS = Decimal("2080")
WEEKLY_HOURS = Decimal("40")

# The taxes a type can be left out of, as the wages of each are named
TAXES = ("federal", "state", "local", "ss", "medicare", "futa", "suta")

# What a line copies from its type and keeps
_FROZEN = tuple(f"subject_{t}" for t in TAXES) + (
    "counts_overtime",
    "expense_account_id",
    "w2_box14_label",
    "non_cash",
)


class EarningsProblem(ValueError):
    """A type or a line that will not do; str() is the sentence."""


def _d(v) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v or 0))


# ---------------------------------------------------------------------------
# The types
# ---------------------------------------------------------------------------


def is_used(db: Session, type_id: int) -> bool:
    return (
        db.query(PayStubEarning.id).filter_by(earnings_type_id=type_id).first()
        is not None
    )


def used_ids(db: Session) -> set[int]:
    return {i for (i,) in db.query(PayStubEarning.earnings_type_id).distinct()}


def check_type(db: Session, row: EarningsType, account_changed: bool = True) -> None:
    """Refuse a type that could not be paid: the figure its calculation
    needs, and an account the gross wages may post to. The figure of
    another calculation is cleared, so the row says one thing."""
    if row.calc_method == "hours_multiplier":
        if row.multiplier is None:
            raise EarningsProblem(
                "Enter the multiplier: 1.5 pays each hour at one and a half "
                "times the employee's rate."
            )
    else:
        row.multiplier = None
    if row.calc_method == "flat":
        if not row.flat_amount or _d(row.flat_amount) <= 0:
            raise EarningsProblem("Enter the flat amount each line of this type pays.")
    else:
        row.flat_amount = None
    if row.non_cash:
        if row.calc_method in HOURS_METHODS:
            raise EarningsProblem(
                "Pay that is not paid in cash is not figured from hours. Choose a "
                "flat amount, or an amount typed on the pay run."
            )
        # it posts nothing, and no hours are worked for it
        row.expense_account_id = None
        row.counts_overtime = False
    if row.expense_account_id is not None and account_changed:
        problem = _account_problem(db, row.expense_account_id)
        if problem:
            raise EarningsProblem(problem)


def _account_problem(db: Session, account_id: int) -> str:
    """Why an account will not do for a type, by the rule the gross wages
    account is chosen by (an active expense or cost of goods sold account)."""
    why = account_problem(
        db.get(Account, account_id), PIECE_BY_KEY["payroll_wages_account_id"], db
    )
    return why.replace("Gross wages account", "earnings type's expense account")


# ---------------------------------------------------------------------------
# Wages not paid in cash (#1729)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NonCash:
    """An amount added to taxable wages and not paid: an earnings line, or
    the employer side of a benefit code taxable to the employee."""

    key: tuple  # ("earnings" | "benefit", the type's or the code's id)
    name: str
    amount: Decimal
    subject: dict[str, bool]
    box14_label: str | None = None


def non_cash_wages(items) -> dict[str, Decimal]:
    """{tax: what `items` (NonCash) add to its wages}."""
    return {t: sum((i.amount for i in items if i.subject[t]), ZERO) for t in TAXES}


def taxable_benefit(row, code_id, amount) -> NonCash | None:
    """The employer `amount` of a benefit code, or of a stub's copy of one
    (`row`), as wages not paid in cash; None when it is not taxable."""
    if not row.employer_taxable or not amount:
        return None
    return NonCash(
        ("benefit", code_id),
        row.name,
        _d(amount),
        {t: bool(getattr(row, f"employer_subject_{t}")) for t in TAXES},
        row.employer_box14_label,
    )


def non_cash_of(stub) -> list[NonCash]:
    """A stub's wages not paid in cash, as they were taxed."""
    out = [
        NonCash(
            ("earnings", ln.earnings_type_id),
            ln.name,
            _d(ln.amount),
            {t: bool(getattr(ln, f"subject_{t}")) for t in TAXES},
            ln.w2_box14_label,
        )
        for ln in lines_of(stub)
        if ln.non_cash
    ]
    for b in getattr(stub, "benefits", None) or ():
        if getattr(b, "employer_taxable", False):
            item = taxable_benefit(b, b.benefit_code_id, b.employer_amount)
            if item is not None:
                out.append(item)
    return out


def non_cash_total(stub) -> Decimal:
    return sum((i.amount for i in non_cash_of(stub)), ZERO)


def non_cash_by_key(stubs) -> "OrderedDict[tuple, dict]":
    """`stubs`' wages not paid in cash, totaled by type or code in the order
    first met: {key: {"name", "amount"}}. The name is the newest one's."""
    out: OrderedDict[tuple, dict] = OrderedDict()
    for stub in stubs:
        for item in non_cash_of(stub):
            row = out.setdefault(item.key, {"name": item.name, "amount": ZERO})
            row["name"] = item.name
            row["amount"] += item.amount
    return out


# ---------------------------------------------------------------------------
# A stub's lines
# ---------------------------------------------------------------------------


@dataclass
class Earnings:
    """One stub's lines, figured: the rows to freeze and their total."""

    lines: list[dict] = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        """What the lines add to the gross: the ones paid in cash."""
        return _q(sum((ln["amount"] for ln in self.lines if not ln["non_cash"]), ZERO))

    @property
    def not_subject(self) -> dict[str, Decimal]:
        """For each tax, the amount of the cash lines it does not apply to."""
        return {
            t: sum(
                (
                    ln["amount"]
                    for ln in self.lines
                    if not ln["non_cash"] and not ln[f"subject_{t}"]
                ),
                ZERO,
            )
            for t in TAXES
        }

    @property
    def non_cash(self) -> list["NonCash"]:
        return [
            NonCash(
                ("earnings", ln["earnings_type_id"]),
                ln["name"],
                ln["amount"],
                {t: bool(ln[f"subject_{t}"]) for t in TAXES},
                ln["w2_box14_label"],
            )
            for ln in self.lines
            if ln["non_cash"]
        ]


def hourly_rate(db: Session, emp: Employee, on: date) -> Decimal:
    """The employee's rate for a line figured by the hour: the pay rate; an
    annual salary over 2,080 hours, as time off and job costing value it;
    for a union member paid from a rate sheet, the home classification's
    wage on the sheet in force on `on` (a pay run does not use a union
    member's own pay rate)."""
    from app.services import union_pay, union_sheets

    if union_pay.pays_union(union_pay.union_on(db), emp):
        sheet = union_sheets.sheet_in_force(db, emp.union_local_id, on)
        row = None
        if sheet is not None and emp.union_classification_id is not None:
            try:
                row = union_sheets.resolve_wages(db, sheet).get(
                    emp.union_classification_id
                )
            except union_sheets.SheetProblem as exc:
                raise EarningsProblem(
                    f"{emp.full_name}'s rate can't be read from the sheet "
                    f'"{sheet.label}": {exc}'
                ) from None
        if row is None:
            raise EarningsProblem(
                f"{emp.full_name} is paid from a union rate sheet, and the home "
                f"classification has no wage in force on {on:%Y-%m-%d}. Enter "
                "it under Union Payroll, or use an earnings type with a typed "
                "amount."
            )
        return _d(row["wage"])
    rate = _d(emp.pay_rate)
    if emp.pay_type == PayType.SALARY:
        return (rate / ANNUAL_HOURS).quantize(Decimal("0.0001"))
    return rate


def figure(db: Session, emp: Employee, inputs, on: date) -> Earnings:
    """The lines asked for on one stub. Raises EarningsProblem, naming the
    employee, for a line that can't be paid as asked."""
    out = Earnings()
    name = emp.full_name
    rate = None
    for item in inputs or ():
        kind = db.get(EarningsType, item.earnings_type_id)
        if kind is None:
            raise EarningsProblem(
                f"{name}: earnings type {item.earnings_type_id} was not found."
            )
        if not kind.is_active:
            raise EarningsProblem(
                f"{name}: {kind.name} is inactive. Make it active under Earnings "
                "Types, or leave the line out."
            )
        if kind.shareholders_only and not emp.scorp_shareholder:
            raise EarningsProblem(
                f"{name}: {kind.name} is only for a more than 2% S corporation "
                "shareholder. Tick that on the employee's record if it is so, or "
                "leave the line out."
            )
        hours = line_rate = None
        if kind.calc_method in HOURS_METHODS:
            if item.amount is not None:
                raise EarningsProblem(
                    f"{name}: {kind.name} is figured from hours. Enter its hours, "
                    "not an amount."
                )
            hours = _d(item.hours)
            if hours <= 0:
                raise EarningsProblem(f"{name}: enter the hours of {kind.name}.")
            if rate is None:
                rate = hourly_rate(db, emp, on)
            line_rate = rate
            amount = _q(hours * rate * _d(kind.multiplier or 1))
        else:
            if item.hours is not None:
                raise EarningsProblem(
                    f"{name}: {kind.name} is an amount, not hours. Leave its hours "
                    "out."
                )
            if kind.calc_method == "flat":
                if item.amount is not None:
                    raise EarningsProblem(
                        f"{name}: {kind.name} pays the flat amount set on the "
                        "earnings type. Leave the amount out."
                    )
                amount = _q(_d(kind.flat_amount))
            else:
                amount = _q(_d(item.amount))
        if amount <= 0:
            raise EarningsProblem(
                f"{name}: {kind.name} would pay $0.00. "
                + (
                    "Set the employee's pay rate, or leave the line out."
                    if hours
                    else "Enter an amount, or leave the line out."
                )
            )
        out.lines.append(
            {
                "earnings_type_id": kind.id,
                "name": kind.name,
                "calc_method": kind.calc_method,
                "hours": hours,
                "rate": line_rate,
                "multiplier": kind.multiplier,
                "amount": amount,
                "sort_order": len(out.lines),
                **{k: getattr(kind, k) for k in _FROZEN},
            }
        )
    return out


def record(db: Session, stub, earned: Earnings) -> None:
    """Freeze the lines on the stub."""
    for ln in earned.lines:
        stub.earnings.append(PayStubEarning(**ln))
    if earned.lines:
        db.flush()


def lines_of(stub) -> list:
    """A stub's earnings lines; none for a stub that has none, or for a
    stand-in that is not a stored row."""
    return list(getattr(stub, "earnings", None) or ())


def cash_lines(stub) -> list:
    """The earnings lines that are part of the stub's gross."""
    return [ln for ln in lines_of(stub) if not ln.non_cash]


def total_of(stub) -> Decimal:
    """The part of a stub's gross that is earnings lines."""
    return _q(sum((_d(ln.amount) for ln in cash_lines(stub)), ZERO))


def not_subject(stub, tax: str) -> Decimal:
    """The part of a stub's gross that is earnings lines `tax` (one of
    TAXES) does not apply to."""
    return sum(
        (_d(ln.amount) for ln in cash_lines(stub) if not getattr(ln, f"subject_{tax}")),
        ZERO,
    )


def wages_added(stub, tax: str) -> Decimal:
    """What the stub's wages not paid in cash (#1729) add to the wages of
    `tax` (one of TAXES), on top of its gross."""
    return non_cash_wages(non_cash_of(stub))[tax]


def by_type(stubs) -> "OrderedDict[int, dict]":
    """The lines of `stubs` paid in cash, totaled by type in the order first
    met: {type id: {"name", "hours" (None when no line has any), "amount"}}.
    The name is the newest line's."""
    out: OrderedDict[int, dict] = OrderedDict()
    for stub in stubs:
        for ln in cash_lines(stub):
            row = out.setdefault(
                ln.earnings_type_id, {"name": ln.name, "hours": None, "amount": ZERO}
            )
            row["name"] = ln.name
            if ln.hours is not None:
                row["hours"] = (row["hours"] or ZERO) + _d(ln.hours)
            row["amount"] += _d(ln.amount)
    return out


def box14(stubs) -> list[dict]:
    """W-2 box 14: the year's total under each label, sorted by label. Empty
    when no line of the stubs has one."""
    totals: dict[str, Decimal] = {}
    for stub in stubs:
        labeled = [(ln.w2_box14_label, _d(ln.amount)) for ln in cash_lines(stub)]
        labeled += [(i.box14_label, i.amount) for i in non_cash_of(stub)]
        for label, amount in labeled:
            if label:
                totals[label] = totals.get(label, ZERO) + amount
    return [{"label": k, "amount": _q(v)} for k, v in sorted(totals.items())]


# ---------------------------------------------------------------------------
# Overtime: what counts, said; nothing is figured (see the module's words)
# ---------------------------------------------------------------------------


def overtime_hours(stub) -> Decimal | None:
    """The stub's own hours and those of its lines that count toward
    overtime, together; None when it has no such line."""
    counted = [ln for ln in lines_of(stub) if ln.counts_overtime and ln.hours]
    if not counted:
        return None
    return _q(_d(stub.hours) + sum((_d(ln.hours) for ln in counted), ZERO))


def overtime_note(stub, period_start: date, period_end: date) -> tuple[str, bool]:
    """(the sentence saying the hours that count toward overtime, whether
    the straight-time ones average more than 40 a week). ("", False) when no
    line counts."""
    total = overtime_hours(stub)
    if total is None:
        return "", False
    premium = _d(stub.overtime_hours) + _d(stub.doubletime_hours)
    names = ", ".join(
        OrderedDict.fromkeys(
            ln.name for ln in lines_of(stub) if ln.counts_overtime and ln.hours
        )
    )
    weeks = Decimal((period_end - period_start).days + 1) / 7
    over = total - premium > WEEKLY_HOURS * max(weeks, Decimal(1))
    said = (
        f"{total} hours count toward overtime this period ({_q(_d(stub.hours))} on "
        f"the stub and the rest from {names}); {_q(premium)} are paid as overtime "
        "or double time."
    )
    if over:
        said += (
            " That is more than 40 straight-time hours a week. SlowBooks Pro does "
            "not move hours to overtime itself: enter them as Overtime Hours on the "
            "employee's time entries, and a run that uses approved time entries "
            "pays them as overtime."
        )
    return said, over


# ---------------------------------------------------------------------------
# Posting
# ---------------------------------------------------------------------------


def expense_groups(db: Session, run) -> list[dict]:
    """What the run's lines debit to an account of their own: one
    {"account_id", "amount", "name"} per account and type, in the order
    met. A line with no account of its own is not here: it stays in gross
    wages, and one not paid in cash posts nothing. Raises EarningsProblem
    when an account no longer works (made inactive, retyped), as the run's
    other accounts do."""
    groups: OrderedDict[tuple, dict] = OrderedDict()
    for stub in run.stubs:
        for ln in cash_lines(stub):
            if ln.expense_account_id is None:
                continue
            row = groups.setdefault(
                (ln.expense_account_id, ln.earnings_type_id),
                {
                    "account_id": ln.expense_account_id,
                    "amount": ZERO,
                    "name": ln.name,
                },
            )
            row["amount"] += _d(ln.amount)
    for row in groups.values():
        problem = _account_problem(db, row["account_id"])
        if problem:
            raise EarningsProblem(
                f"{row['name']}: {problem} Make the account usable again, or "
                "discard this draft, choose another account under Earnings "
                "Types and make the run again."
            )
    return [{**g, "amount": _q(g["amount"])} for g in groups.values()]
