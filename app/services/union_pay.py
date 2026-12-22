"""Union payroll, piece 2 (#1654): a pay run that takes wages, fund
contributions and deductions from the union rate sheets.

Who it applies to: an hourly employee with a home local, in a company with
the Union Payroll switch on (`pays_union`). Every other stub, and every
stub of a company with the switch off, is figured by the pay run exactly as
before; nothing here is called for it.

Wages. Each time entry is paid at the wage of its classification on the
sheet of that classification's local in force on the ENTRY'S date (a sheet
that changes mid-period splits the period by date): regular hours at 1x,
overtime and double time at the pay run's multipliers (1.5 and 2, the ones
it has always used). An entry with no classification is the employee's own
classification; the second-wage flag pays the row's second wage. Hours
typed on the stub (no time entries) are one piece of work in the
employee's own classification on the period's last day. The employee's own
pay rate is not used. The hours paid at one wage are one wage line,
rounded to the cent; the gross is the wage lines plus every taxed-then-
deducted fund.

Funds. Always the HOME local's, from the home sheet in force on the
entry's date. The cell is the entry's classification's when it is one of
the home local's, else the employee's home classification's. Entries are
grouped by (home sheet, cell classification); each fund is figured once
per group and rounded to the cent there (`_fund_amount`), then totalled
per fund for the benefits engine. A flat monthly fund is charged once per
employee per calendar month of the pay date: on the first run (not void)
whose pay date is in a month it has not charged, recorded as the line's
charge_month, so a void gives the month back.

Who pays. Each fund owns a managed benefit code (`sync_fund_code`) and its
total enters the benefits engine as a resolved line of that code with the
amount as its fixed rate, so the GL posting, the year-to-date
accumulators, the stub snapshot (PayStubBenefit), job burden routing and
the remittance bill work as they do for any code:
  employer             an employer contribution: DR the fund's expense
                       account, CR its liability (the engine's fallbacks
                       when unset: 6150 and the run's other-deductions
                       payable);
  member               a deduction after tax: CR the liability;
  taxed_then_deducted  added to gross (wage expense, taxed by every tax),
                       then deducted in full after tax: CR the liability.

When the check has not enough left after taxes and garnishments, the
engine takes less of the after-tax funds; `reconcile` brings the stub's
fund lines down to what was withheld and keeps what each figured, so a
fund report ties to the stub and the liability (piece 3).

Refusals are sentences naming the employee, the date and the local; the
pay run says them all at once and writes nothing.

The sheet's options (each off unless the sheet turns it on; a sheet with
none pays exactly as above; app/services/union_options.py has the rest):

  daily_minimum_hours   a day worked with fewer hours (every entry of the
                        day) is paid up to the minimum at straight time, in
                        the classification with the most hours that day
                        (the first entry's on a tie) at its wage, as its own
                        wage line ("minimum"). Those hours are paid hours:
                        they count for hours_paid funds and both percent
                        bases, never for hours_worked funds. The minimum is
                        that classification's work sheet's.
  round_partial_hours   (home sheet) for an hours_worked or hours_paid fund
                        each day's hours of the group are rounded up to the
                        whole hour before the rate (and a flat part) is
                        applied; hours_reported holds the rounded figure.
  no_contribution_hours (home sheet) an entry marked so is paid and carries
                        member and taxed-then-deducted funds; no employer
                        fund is charged on its hours.
  member_chooses        (a fund) taken only for an employee who turned it on.
  extras                a premium per hour chosen on an entry is paid on its
                        hours (overtime and double time weighted as the
                        wage), taxable, in gross and in both percent bases,
                        as its own wage line ("premium"); a daily allowance
                        chosen is paid once per day per allowance, a wage
                        line ("allowance") that is taxable gross or, with the
                        extra not taxable, a non-taxable reimbursement on the
                        stub. Allowances are in no fund's base.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_CEILING, Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.models.benefits import BenefitCode, BenefitRate
from app.models.payroll import Employee, PayRun, PayRunStatus, PayStub
from app.models.union_payroll import (
    PayStubUnionFund,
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
HUNDRED = Decimal("100")
# The pay run's overtime and double-time multipliers (routes/payroll/runs.py
# pays hourly overtime at 1.5x and double time at 2x; job costing weights
# hours the same). A union's own overtime rule is a later piece.
OVERTIME_MULTIPLIER = Decimal("1.5")
DOUBLETIME_MULTIPLIER = Decimal("2")
FOREMAN_KINDS = ("foreman", "general_foreman")
# Managed codes come first among post-tax deductions: the money owed to a
# fund under the agreement is taken before a voluntary deduction.
CODE_SEQUENCE = {"taxed_then_deducted": 1, "member": 2, "employer": 900}
CODE_PREFIX = "UNION-F"


class UnionPayProblem(ValueError):
    """A sentence saying why a union employee's pay can't be figured."""


def _d(v) -> Decimal:
    if v is None:
        return ZERO
    return v if isinstance(v, Decimal) else Decimal(str(v))


def _day(d: date) -> str:
    return d.isoformat()


# ---------------------------------------------------------------------------
# Who it applies to
# ---------------------------------------------------------------------------


def union_on(db: Session) -> bool:
    """The Union Payroll switch, as the window shows it."""
    from app.services import features
    from app.services.settings_service import get_all_settings

    settings = get_all_settings(db)
    return features.is_on(
        settings,
        features.BY_KEY["union_payroll"],
        settings.get("company_type") or "business",
    )


def pays_union(on: bool, emp: Employee) -> bool:
    """Whether this employee's hours are paid from the union sheets."""
    return bool(on and emp.union_local_id is not None)


# ---------------------------------------------------------------------------
# Each fund's managed benefit code
# ---------------------------------------------------------------------------


def _free_code(db: Session, fund: UnionFund) -> str:
    base = f"{CODE_PREFIX}{fund.id}"
    code, n = base, 1
    while db.query(BenefitCode.id).filter(BenefitCode.code == code).first():
        n += 1
        code = f"{base}-{n}"
    return code


def sync_fund_code(db: Session, fund: UnionFund) -> BenefitCode:
    """The fund's benefit code, made when missing and brought in step with
    the fund: its name, who pays, the accounts, the fund office (the
    remittance vendor), the burden routing and whether it is active. Its
    amounts come from the sheet at run time, so it has no dated rate."""
    code = db.get(BenefitCode, fund.benefit_code_id) if fund.benefit_code_id else None
    if code is None:
        code = BenefitCode(code=_free_code(db, fund), name=fund.name[:120])
        db.add(code)
        db.flush()
        fund.benefit_code_id = code.id
    employer = fund.paid_by == "employer"
    code.name = fund.name[:120]
    code.kind = "benefit" if employer else "deduction"
    code.category = "posttax"
    code.calc_method = "fixed_amount"
    code.employer_calc_method = None
    code.reduces_federal = code.reduces_state = code.reduces_fica = False
    code.employer_taxable = False
    code.tracks_balance = False
    code.sequence = CODE_SEQUENCE.get(fund.paid_by, 900)
    code.expense_account_id = fund.expense_account_id
    code.liability_account_id = fund.liability_account_id
    code.remittance_vendor_id = fund.vendor_id
    code.burden_routing = fund.burden_routing or "fringe_pool"
    code.is_active = bool(fund.is_active)
    code.notes = (
        "Kept in step with a union fund: change it on the Union Payroll page. "
        "Its amounts come from the rate sheet in force."
    )
    db.flush()
    return code


def managed_fund(db: Session, code_id: int) -> Optional[UnionFund]:
    """The union fund that owns a benefit code, or None."""
    return db.query(UnionFund).filter(UnionFund.benefit_code_id == code_id).first()


def managed_refusal(db: Session, code_id: int) -> Optional[str]:
    """The sentence a change to a fund's managed code is refused with."""
    fund = managed_fund(db, code_id)
    if fund is None:
        return None
    local = db.get(UnionLocal, fund.local_id)
    where = f" of {local.name}" if local else ""
    return (
        f"This code belongs to the union fund {fund.name}{where}: its amounts "
        "come from the rate sheet. Change the fund on the Union Payroll page."
    )


# ---------------------------------------------------------------------------
# Figuring one employee's union pay
# ---------------------------------------------------------------------------


@dataclass
class Work:
    """Hours to pay: one time entry, or the hours typed on the stub."""

    day: date
    classification_id: Optional[int]
    second: bool
    regular: Decimal
    overtime: Decimal
    doubletime: Decimal
    # the sheet's options: no employer fund on these hours, and the sheet
    # extras chosen (union_sheet_extras ids)
    no_contribution: bool = False
    extra_ids: list = field(default_factory=list)
    # the time entry these hours are (None for hours typed on the stub)
    entry_id: Optional[int] = None

    @property
    def worked(self) -> Decimal:
        return self.regular + self.overtime + self.doubletime

    @property
    def weighted(self) -> Decimal:
        return (
            self.regular
            + self.overtime * OVERTIME_MULTIPLIER
            + self.doubletime * DOUBLETIME_MULTIPLIER
        )


@dataclass
class UnionPay:
    gross: Decimal = ZERO
    wage_total: Decimal = ZERO
    taxed_funds: Decimal = ZERO
    # daily allowances: taxable ones are in gross, the others are added to
    # the stub's non-taxable reimbursements
    taxable_allowances: Decimal = ZERO
    reimbursements: Decimal = ZERO
    wages: list = field(default_factory=list)
    funds: list = field(default_factory=list)
    # one benefits_engine.Resolved per fund with an amount
    resolved: list = field(default_factory=list)
    # time entry id -> what the sheet's options added for that entry (the
    # weekly certified payroll report reads it; never a figure of the pay):
    # premium_rate (the per-hour premiums on its hours), premium_names,
    # minimum_hours (paid to reach the daily minimum, when the day's main
    # work was this entry), allowance_taxable and allowance_other (its
    # day's allowances, when this entry was the first that day to choose
    # them)
    by_entry: dict = field(default_factory=dict)


def _entry_part(pay: "UnionPay", entry_id) -> Optional[dict]:
    if entry_id is None:
        return None
    return pay.by_entry.setdefault(
        entry_id,
        {
            "premium_rate": ZERO,
            "premium_names": [],
            "minimum_hours": ZERO,
            "allowance_taxable": ZERO,
            "allowance_other": ZERO,
        },
    )


@dataclass
class _Piece:
    """One entry inside a fund group: what a percent fund needs."""

    day: date
    worked: Decimal
    weighted: Decimal
    wage: Decimal
    foreman: bool
    second: bool
    # the options: straight-time hours added to reach the daily minimum
    # (paid, not worked), a premium per hour on these hours, no employer fund
    minimum: Decimal = ZERO
    premium: Decimal = ZERO
    no_contribution: bool = False


def _ceil(v: Decimal) -> Decimal:
    return v.to_integral_value(rounding=ROUND_CEILING)


@dataclass
class _Group:
    sheet: UnionRateSheet
    cell_class: UnionClassification
    pieces: list = field(default_factory=list)

    @property
    def worked(self) -> Decimal:
        return sum((p.worked for p in self.pieces), ZERO)

    @property
    def weighted(self) -> Decimal:
        return sum((p.weighted for p in self.pieces), ZERO)

    @property
    def minimum(self) -> Decimal:
        return sum((p.minimum for p in self.pieces), ZERO)

    def by_day(self, attr: str, round_up: bool) -> Decimal:
        """The hours summed, each day's rounded up to the whole hour when
        the sheet counts a partial hour as a full one."""
        if not round_up:
            return sum((getattr(p, attr) for p in self.pieces), ZERO)
        days: dict = {}
        for p in self.pieces:
            days[p.day] = days.get(p.day, ZERO) + getattr(p, attr)
        return sum((_ceil(h) for h in days.values()), ZERO)

    def contributing(self) -> "_Group":
        """The pieces an employer fund is charged on (not marked "no
        employer contributions")."""
        return _Group(
            self.sheet,
            self.cell_class,
            [p for p in self.pieces if not p.no_contribution],
        )


def _day_sums(group: "_Group", *attrs: str) -> dict:
    days: dict = {}
    for p in group.pieces:
        days[p.day] = days.get(p.day, ZERO) + sum((getattr(p, a) for a in attrs), ZERO)
    return days


class _Figuring:
    def __init__(self, db: Session, emp: Employee, pay_date: date):
        self.db = db
        self.emp = emp
        self.name = emp.full_name
        self.pay_date = pay_date
        self.home = db.get(UnionLocal, emp.union_local_id)
        self._sheets: dict = {}
        self._wages: dict = {}
        self._classes: dict = {}
        self._journeyman = None
        from app.services.union_options import opted_in

        self._opted = opted_in(db, emp.id)

    # --- lookups -----------------------------------------------------------
    def cls(self, cid: int) -> UnionClassification:
        if cid not in self._classes:
            self._classes[cid] = self.db.get(UnionClassification, cid)
        return self._classes[cid]

    def sheet(self, local_id: int, day: date) -> Optional[UnionRateSheet]:
        key = (local_id, day)
        if key not in self._sheets:
            self._sheets[key] = union_sheets.sheet_in_force(self.db, local_id, day)
        return self._sheets[key]

    def wages(self, sheet: UnionRateSheet, local: UnionLocal, day: date) -> dict:
        if sheet.id not in self._wages:
            try:
                self._wages[sheet.id] = union_sheets.resolve_wages(self.db, sheet)
            except union_sheets.SheetProblem as exc:
                raise UnionPayProblem(
                    f"{self.name}'s time on {_day(day)} can't be paid: "
                    f"{local.name}'s sheet \"{sheet.label}\" can't be read. {exc}"
                ) from None
        return self._wages[sheet.id]

    def journeyman_wage(self, sheet: UnionRateSheet, day: date, second: bool, fund):
        home = self.home
        if self._journeyman is None:
            found = [
                c
                for c in home.classifications
                if c.kind == "journeyman" and c.is_active
            ]
            if len(found) != 1:
                has = "none" if not found else f"{len(found)}"
                raise UnionPayProblem(
                    f"{self.name}'s time on {_day(day)} can't be figured: the "
                    f"{fund.name} fund of {home.name} is a percent taken on the "
                    f"journeyman wage (foreman premium left out), and {home.name} "
                    f"has {has} classifications of the kind journeyman. Mark "
                    "exactly one as journeyman, or count the foreman premium "
                    "in the fund."
                )
            self._journeyman = found[0]
        jm = self._journeyman
        row = self.wages(sheet, home, day).get(jm.id)
        if row is None:
            raise UnionPayProblem(
                f"{self.name}'s time on {_day(day)} can't be figured: the "
                f"{fund.name} fund is taken on the journeyman wage, and "
                f'{jm.name} has no wage on {home.name}\'s sheet "{sheet.label}".'
            )
        if second and row["second_wage"] is not None:
            return row["second_wage"]
        return row["wage"]

    # --- wages -------------------------------------------------------------
    def _extra(self, sheet: UnionRateSheet, local: UnionLocal, xid: int, day):
        """A chosen extra as the sheet in force that day has it: the one
        chosen when it is that sheet's, else the sheet's extra of the same
        name (the sheet was copied forward since)."""
        x = self.db.get(UnionSheetExtra, xid)
        if x is not None and x.sheet_id == sheet.id:
            return x
        if x is not None:
            for y in sheet.extras:
                if y.name == x.name and y.kind == x.kind:
                    return y
        what = f'"{x.name}"' if x is not None else "A premium or allowance"
        raise UnionPayProblem(
            f"{self.name}'s time on {_day(day)} can't be paid: {what} chosen on "
            f'the entry is not on {local.name}\'s sheet "{sheet.label}", in force '
            "that day. Choose one of that sheet's premiums and allowances on "
            "the entry, or clear it."
        )

    def _line_for(self, lines, key, local, sheet, cls, second, wage, **extra):
        line = lines.get(key)
        if line is None:
            line = lines[key] = {
                "local_id": local.id,
                "local_name": local.name,
                "sheet_id": sheet.id,
                "sheet_label": sheet.label,
                "classification_id": cls.id,
                "classification_name": cls.name,
                "second_wage": bool(second),
                "wage": wage,
                "hours_regular": ZERO,
                "hours_overtime": ZERO,
                "hours_doubletime": ZERO,
                "line_kind": None,
                "extra_name": None,
                "taxable": None,
                "days": None,
                **extra,
            }
        return line

    def figure(self, works: list[Work]) -> UnionPay:
        pay = UnionPay()
        if self.home is None:
            raise UnionPayProblem(
                f"{self.name}'s home local is no longer on file. Choose it again "
                "on the employee."
            )
        home_class = self.emp.union_classification_id
        wage_lines: dict = {}
        groups: dict = {}
        # the options: each day's work (for the daily minimum), and the
        # allowances chosen, once per day each
        days: dict = {}
        allowances: dict = {}
        for w in sorted(works, key=lambda x: x.day):
            if w.worked <= 0:
                continue
            cid = w.classification_id or home_class
            if cid is None:
                raise UnionPayProblem(
                    f"{self.name}'s time on {_day(w.day)} can't be paid: "
                    f"{self.name} has no union classification on file and the "
                    "entry names none. Set the classification on the employee, "
                    "or choose one on the time entry."
                )
            cls = self.cls(cid)
            local = self.db.get(UnionLocal, cls.local_id)
            sheet = self.sheet(local.id, w.day)
            if sheet is None:
                raise UnionPayProblem(
                    f"{self.name}'s time on {_day(w.day)} can't be paid: "
                    f"{local.name} has no rate sheet in force that day. Enter "
                    "or extend its sheet under Union Payroll, or change the "
                    "entry's classification."
                )
            row = self.wages(sheet, local, w.day).get(cid)
            if row is None:
                raise UnionPayProblem(
                    f"{self.name}'s time on {_day(w.day)} can't be paid: "
                    f"{cls.name} has no wage on {local.name}'s sheet "
                    f'"{sheet.label}", in force that day.'
                )
            wage = row["second_wage"] if w.second else row["wage"]
            if wage is None:
                raise UnionPayProblem(
                    f"{self.name}'s time on {_day(w.day)} is marked shift or "
                    f"off-hours work, but {cls.name} has no second wage on "
                    f'{local.name}\'s sheet "{sheet.label}". Enter one on the '
                    "sheet, or clear the mark on the entry."
                )
            key = (local.id, sheet.id, cls.id, bool(w.second), wage)
            line = self._line_for(wage_lines, key, local, sheet, cls, w.second, wage)
            line["hours_regular"] += w.regular
            line["hours_overtime"] += w.overtime
            line["hours_doubletime"] += w.doubletime

            # the extras chosen: a premium on these hours, an allowance once
            # for the day
            premium = ZERO
            premium_lines = []
            for xid in w.extra_ids or ():
                x = self._extra(sheet, local, xid, w.day)
                amount = _d(x.amount)
                if x.kind == "premium_per_hour":
                    premium += amount
                    pkey = ("premium", local.id, sheet.id, cls.id, x.name, amount)
                    pl = self._line_for(
                        wage_lines,
                        pkey,
                        local,
                        sheet,
                        cls,
                        False,
                        amount,
                        line_kind="premium",
                        extra_name=x.name,
                        taxable=True,
                    )
                    pl["hours_regular"] += w.regular
                    pl["hours_overtime"] += w.overtime
                    pl["hours_doubletime"] += w.doubletime
                    premium_lines.append(pl)
                    part = _entry_part(pay, w.entry_id)
                    if part is not None:
                        part["premium_rate"] += amount
                        part["premium_names"].append(x.name)
                else:
                    akey = ("allowance", local.id, sheet.id, x.name, amount)
                    got = allowances.setdefault(
                        akey,
                        {
                            "x": x,
                            "local": local,
                            "sheet": sheet,
                            "cls": cls,
                            "days": set(),
                            "first": {},
                        },
                    )
                    got["days"].add(w.day)
                    # the first entry of the day to choose it carries it
                    got["first"].setdefault(w.day, w.entry_id)

            # the funds: always the home local's, from its sheet that day
            # (the wage line's key holds the local and classification, so
            # every piece of one line is charged at the same cell class)
            if local.id == self.home.id:
                home_sheet = sheet
                cell_class = cls
            else:
                home_sheet = self.sheet(self.home.id, w.day)
                if home_sheet is None:
                    raise UnionPayProblem(
                        f"{self.name}'s time on {_day(w.day)} can't be figured: "
                        f"the funds go to the home local, {self.home.name}, "
                        "which has no rate sheet in force that day."
                    )
                if home_class is None:
                    raise UnionPayProblem(
                        f"{self.name}'s time on {_day(w.day)} in {local.name}'s "
                        f"area can't be figured: the funds go to {self.home.name}"
                        f" by {self.name}'s own classification there, and none "
                        "is on file. Set it on the employee."
                    )
                cell_class = self.cls(home_class)
            if w.no_contribution and not union_sheets.sheet_options(home_sheet).get(
                "no_contribution_hours"
            ):
                raise UnionPayProblem(
                    f"{self.name}'s time on {_day(w.day)} is marked hours with no "
                    f"employer contributions, but {self.home.name}'s sheet "
                    f'"{home_sheet.label}", in force that day, does not have that '
                    "option on. Turn it on for the sheet, or clear the mark on "
                    "the entry."
                )
            line["fund_classification_id"] = cell_class.id
            gkey = (home_sheet.id, cell_class.id)
            group = groups.get(gkey)
            if group is None:
                group = groups[gkey] = _Group(home_sheet, cell_class)
            piece = _Piece(
                w.day,
                w.worked,
                w.weighted,
                wage,
                cls.kind in FOREMAN_KINDS,
                bool(w.second),
                premium=premium,
                no_contribution=bool(w.no_contribution),
            )
            group.pieces.append(piece)
            for pl in premium_lines:
                pl["fund_classification_id"] = cell_class.id
            days.setdefault(w.day, []).append(
                (w, cls, local, sheet, wage, group, cell_class)
            )

        self._minimum(days, wage_lines, pay)
        self._allowances(allowances, wage_lines, pay)

        for i, line in enumerate(wage_lines.values()):
            w = line["wage"]
            if line["line_kind"] == "allowance":
                line["amount"] = _q(w * line["days"])
            else:
                line["amount"] = _q(
                    line["hours_regular"] * w
                    + line["hours_overtime"] * w * OVERTIME_MULTIPLIER
                    + line["hours_doubletime"] * w * DOUBLETIME_MULTIPLIER
                )
            line["sort_order"] = i
            pay.wages.append(line)
        pay.wage_total = _q(
            sum(
                (ln["amount"] for ln in pay.wages if ln["line_kind"] != "allowance"),
                ZERO,
            )
        )
        for ln in pay.wages:
            if ln["line_kind"] == "allowance":
                if ln["taxable"]:
                    pay.taxable_allowances += ln["amount"]
                else:
                    pay.reimbursements += ln["amount"]

        self._funds(pay, list(groups.values()), works)
        pay.taxed_funds = _q(
            sum(
                (
                    _d(f["employee_amount"])
                    for f in pay.funds
                    if f["paid_by"] == "taxed_then_deducted"
                ),
                ZERO,
            )
        )
        pay.gross = _q(pay.wage_total + pay.taxable_allowances + pay.taxed_funds)
        return pay

    def _minimum(self, days: dict, wage_lines: dict, pay: UnionPay) -> None:
        """The daily minimum: a day worked with fewer hours than the sheet's
        minimum is paid up to it at straight time, in the classification
        with the most hours that day (the first on a tie), on that work's
        sheet."""
        for day, worked in days.items():
            by_class: dict = {}
            for item in worked:
                k = (item[1].id, item[2].id, item[3].id, item[0].second)
                got = by_class.setdefault(k, [ZERO, item])
                got[0] += item[0].worked
            main = max(by_class.values(), key=lambda g: g[0])[1]
            w, cls, local, sheet, wage, group, cell_class = main
            minimum = union_sheets.sheet_options(sheet).get("daily_minimum_hours")
            if not minimum:
                continue
            total = sum((it[0].worked for it in worked), ZERO)
            add = _d(minimum) - total
            if add <= 0:
                continue
            key = ("minimum", local.id, sheet.id, cls.id, bool(w.second), wage)
            line = self._line_for(
                wage_lines,
                key,
                local,
                sheet,
                cls,
                w.second,
                wage,
                line_kind="minimum",
            )
            line["hours_regular"] += add
            line["fund_classification_id"] = cell_class.id
            # the minimum belongs to the main work's first entry that day
            part = _entry_part(pay, w.entry_id)
            if part is not None:
                part["minimum_hours"] += add
            group.pieces.append(
                _Piece(
                    day,
                    ZERO,
                    ZERO,
                    wage,
                    cls.kind in FOREMAN_KINDS,
                    bool(w.second),
                    minimum=add,
                    no_contribution=bool(w.no_contribution),
                )
            )

    def _allowances(self, allowances: dict, wage_lines: dict, pay: UnionPay) -> None:
        for akey, got in allowances.items():
            x = got["x"]
            amount = _d(x.amount)
            for eid in got["first"].values():
                part = _entry_part(pay, eid)
                if part is not None:
                    which = "allowance_taxable" if x.taxable else "allowance_other"
                    part[which] += amount
            line = self._line_for(
                wage_lines,
                akey,
                got["local"],
                got["sheet"],
                got["cls"],
                False,
                amount,
                line_kind="allowance",
                extra_name=x.name,
                taxable=bool(x.taxable),
            )
            line["days"] = len(got["days"])

    # --- funds -------------------------------------------------------------
    def _active_funds(self) -> list[UnionFund]:
        out = []
        for f in self.home.funds:
            if not f.is_active:
                continue
            if f.association_only and not self.home.association_member:
                continue
            if f.member_chooses and f.id not in self._opted:
                # a member-chosen fund the employee has not turned on
                continue
            out.append(f)
        return out

    def _fund_amount(self, fund: UnionFund, cell, group: _Group, vacation: Decimal):
        rate = _d(cell.rate)
        flat = _d(cell.flat_amount)
        at_ot = bool(cell.at_overtime_multiplier)
        hourly = fund.basis in ("hours_worked", "hours_paid")
        # the sheet's "count a partial hour as a full hour": each day's
        # hours rounded up, for a fund charged on hours
        round_up = hourly and bool(
            union_sheets.sheet_options(group.sheet).get("round_partial_hours")
        )
        worked = group.by_day("worked", round_up)
        weighted = group.by_day("weighted", round_up)
        cell_hours = weighted if at_ot else worked
        reported = cell_hours
        if fund.basis == "hours_worked":
            base = cell_hours
            part = rate * base
        elif fund.basis == "hours_paid":
            # hours paid: the worked hours weighted, plus the hours added to
            # reach the daily minimum (paid at straight time)
            if group.minimum:
                paid = sum(
                    (
                        _ceil(h) if round_up else h
                        for h in _day_sums(group, "weighted", "minimum").values()
                    ),
                    ZERO,
                )
            else:
                paid = weighted
            base = reported = paid
            part = rate * base
        else:  # percent_gross, percent_straight_rate
            base = ZERO
            for p in group.pieces:
                wage = p.wage
                if p.foreman and not fund.percent_includes_foreman_premium:
                    wage = self.journeyman_wage(group.sheet, p.day, p.second, fund)
                hours = p.weighted if fund.basis == "percent_gross" else p.worked
                base += (wage + p.premium) * hours + wage * p.minimum
            if fund.percent_includes_vacation and fund.paid_by != "taxed_then_deducted":
                base += vacation
            part = base * rate / HUNDRED
        amount = _q(part + flat * cell_hours)
        return amount, base, reported, rate, (flat if cell.flat_amount else None)

    def _line(self, fund, sheet, cls, worked, reported, base, rate, flat, amount):
        employer = fund.paid_by == "employer"
        return {
            "fund": fund,
            "fund_id": fund.id,
            "fund_name": fund.name,
            "local_id": self.home.id,
            "local_name": self.home.name,
            "sheet_id": sheet.id,
            "sheet_label": sheet.label,
            "sheet_from": sheet.effective_from,
            "classification_id": cls.id,
            "classification_name": cls.name,
            "paid_by": fund.paid_by,
            "basis": fund.basis,
            "hours_worked": _q(worked),
            "hours_reported": _q(reported),
            "base": _q(base),
            "rate": rate,
            "flat_amount": flat,
            "employee_amount": ZERO if employer else amount,
            "employer_amount": amount if employer else ZERO,
            "charge_month": None,
        }

    def _funds(self, pay: UnionPay, groups: list[_Group], works: list[Work]):
        funds = self._active_funds()
        hourly = [f for f in funds if f.basis != "flat_monthly"]
        # taxed-then-deducted funds first: a percent fund that counts
        # vacation takes them into its base
        order = sorted(
            hourly, key=lambda f: (f.paid_by != "taxed_then_deducted", f.sort_order)
        )
        lines = []
        for whole in groups:
            vacation = ZERO
            contributing = whole.contributing()
            for fund in order:
                # hours marked "no employer contributions" carry no employer fund
                group = contributing if fund.paid_by == "employer" else whole
                if not group.pieces:
                    continue
                cell = union_sheets.fund_cell(group.sheet, fund.id, group.cell_class.id)
                if cell is None:
                    continue
                amount, base, reported, rate, flat = self._fund_amount(
                    fund, cell, group, vacation
                )
                if fund.paid_by == "taxed_then_deducted":
                    vacation += amount
                if not amount:
                    continue
                lines.append(
                    self._line(
                        fund,
                        group.sheet,
                        group.cell_class,
                        group.worked,
                        reported,
                        base,
                        rate,
                        flat,
                        amount,
                    )
                )
        monthly = [f for f in funds if f.basis == "flat_monthly"]
        if monthly and groups:
            lines.extend(self._monthly(monthly, groups))
        lines.sort(
            key=lambda ln: (ln["fund"].sort_order, ln["fund_id"], ln["sheet_from"])
        )
        for i, ln in enumerate(lines):
            ln["sort_order"] = i
        pay.funds = lines
        self._resolved(pay)

    def _monthly(self, monthly: list[UnionFund], groups: list[_Group]) -> list:
        """A flat monthly fund: once per calendar month of the pay date, on
        the home sheet in force on the last day worked, by the employee's
        home classification (else the last group's); its per-hour flat part
        is charged on every run's hours."""
        last = max(groups, key=lambda g: max(p.day for p in g.pieces))
        sheet = last.sheet
        cls = (
            self.cls(self.emp.union_classification_id)
            if self.emp.union_classification_id
            else last.cell_class
        )
        month = self.pay_date.strftime("%Y-%m")
        out = []
        for fund in monthly:
            cell = union_sheets.fund_cell(sheet, fund.id, cls.id)
            if cell is None:
                continue
            counted = (
                [g.contributing() for g in groups]
                if fund.paid_by == "employer"
                else groups
            )
            if not any(g.pieces for g in counted):
                # only hours with no employer contributions this run
                continue
            worked = sum((g.worked for g in counted), ZERO)
            weighted = sum((g.weighted for g in counted), ZERO)
            charged = monthly_charged(self.db, self.emp.id, fund.id, month)
            hours = weighted if cell.at_overtime_multiplier else worked
            flat = _d(cell.flat_amount)
            monthly_part = ZERO if charged else _d(cell.rate)
            amount = _q(monthly_part + flat * hours)
            if not amount:
                continue
            ln = self._line(
                fund,
                sheet,
                cls,
                worked,
                hours,
                Decimal("1") if monthly_part else ZERO,
                _d(cell.rate),
                flat if cell.flat_amount else None,
                amount,
            )
            if monthly_part:
                ln["charge_month"] = month
            out.append(ln)
        return out

    def _resolved(self, pay: UnionPay) -> None:
        from app.services.benefits_engine import Resolved

        totals: dict = {}
        for ln in pay.funds:
            t = totals.setdefault(
                ln["fund_id"],
                {"fund": ln["fund"], "ee": ZERO, "er": ZERO, "from": ln["sheet_from"]},
            )
            t["ee"] += ln["employee_amount"]
            t["er"] += ln["employer_amount"]
            t["from"] = min(t["from"], ln["sheet_from"])
        for fund_id, t in totals.items():
            fund = t["fund"]
            code = sync_fund_code(self.db, fund)
            for ln in pay.funds:
                if ln["fund_id"] == fund_id:
                    ln["benefit_code_id"] = code.id
            # the amount is the code's fixed rate for this stub; the dated
            # row is the sheet's start, never saved (the snapshot's
            # rate_effective_from)
            rate_row = BenefitRate(
                effective_from=t["from"], employee_rate=ZERO, employer_rate=ZERO
            )
            pay.resolved.append(
                Resolved(
                    code=code,
                    rate=rate_row,
                    source="union",
                    employee_rate=_q(t["ee"]),
                    employer_rate=_q(t["er"]),
                    extra={
                        "fund_id": fund.id,
                        "local_id": self.home.id,
                        "paid_by": fund.paid_by,
                        "basis": fund.basis,
                    },
                )
            )


def monthly_charged(db: Session, employee_id: int, fund_id: int, month: str) -> bool:
    """Whether a run that is not void already charged this flat monthly
    fund to the employee for the month ("YYYY-MM" of its pay date)."""
    return (
        db.query(PayStubUnionFund.id)
        .join(PayStub, PayStubUnionFund.pay_stub_id == PayStub.id)
        .join(PayRun, PayStub.pay_run_id == PayRun.id)
        .filter(
            PayStub.employee_id == employee_id,
            PayStubUnionFund.fund_id == fund_id,
            PayStubUnionFund.charge_month == month,
            PayRun.status != PayRunStatus.VOID,
        )
        .first()
        is not None
    )


def figure(db: Session, emp: Employee, works: list[Work], pay_date: date) -> UnionPay:
    """One union employee's wages and funds for a stub. Raises
    UnionPayProblem with the sentence when a piece can't be figured."""
    return _Figuring(db, emp, pay_date).figure(works)


def works_from_entries(entries) -> list[Work]:
    return [
        Work(
            day=te.date,
            classification_id=te.union_classification_id,
            second=bool(te.union_second_wage),
            regular=_d(te.hours_regular),
            overtime=_d(te.hours_overtime),
            doubletime=_d(te.hours_doubletime),
            no_contribution=bool(getattr(te, "union_no_contribution", False)),
            extra_ids=_entry_extras(te),
            entry_id=getattr(te, "id", None),
        )
        for te in entries
    ]


def _entry_extras(te) -> list:
    from app.services.union_options import entry_extra_ids

    return entry_extra_ids(te)


def reconcile(pay: UnionPay, ben) -> list[str]:
    """Bring each fund's member lines down to what the pay run withheld.

    A member or taxed-then-deducted fund is an after-tax line of the
    benefits engine, and when the check has not enough left after taxes and
    garnishments the run's second pass takes less (the engine's "reduced
    from ... not enough net pay"). The stub's fund lines were figured before
    that; left as they were, a fund report would claim more than was
    withheld and more than the liability holds. Here each such fund's lines
    are brought down to the engine's amount, in proportion to what each
    line figured (cent exact, the last line taking the remainder), and each
    line keeps what it figured in ``employee_amount_figured``. A fund taken
    in full is left as it is. Returns the funds' names that came up short.

    ``ben`` is the final benefits_engine.CalcResult of the stub."""
    taken: dict = {}
    for ln in ben.lines:
        r = ln.resolved
        fund_id = (r.extra or {}).get("fund_id") if r.source == "union" else None
        if fund_id is not None:
            taken[fund_id] = taken.get(fund_id, ZERO) + _d(ln.employee_amount)
    by_fund: dict = {}
    for ln in pay.funds:
        if _d(ln["employee_amount"]) > 0:
            by_fund.setdefault(ln["fund_id"], []).append(ln)
    short = []
    for fund_id, lines in by_fund.items():
        figured = _q(sum((_d(ln["employee_amount"]) for ln in lines), ZERO))
        got = _q(max(ZERO, taken.get(fund_id, ZERO)))
        if got >= figured:
            continue
        short.append(lines[0]["fund_name"])
        for ln, amount in zip(
            lines, _spread(got, [ln["employee_amount"] for ln in lines])
        ):
            ln["employee_amount_figured"] = _q(_d(ln["employee_amount"]))
            ln["employee_amount"] = amount
    return short


def _spread(total: Decimal, parts: list) -> list:
    """`total` (less than the parts' sum) shared among the parts in
    proportion, in whole cents, each at most its part; what rounding leaves
    goes to the last part with room, from the end."""
    cents = [int((_d(p) * 100).to_integral_value()) for p in parts]
    whole = sum(cents)
    want = int((_d(total) * 100).to_integral_value())
    shares = [want * c // whole if whole else 0 for c in cents]
    left = want - sum(shares)
    for i in range(len(shares) - 1, -1, -1):
        if left <= 0:
            break
        room = cents[i] - shares[i]
        add = min(room, left)
        shares[i] += add
        left -= add
    return [_q(Decimal(n) / 100) for n in shares]


def record(db: Session, stub: PayStub, pay: UnionPay) -> None:
    """Freeze the wage and fund lines on the stub."""
    for ln in pay.wages:
        db.add(
            PayStubUnionWage(
                pay_stub_id=stub.id,
                **{
                    k: ln[k]
                    for k in (
                        "local_id",
                        "local_name",
                        "sheet_id",
                        "sheet_label",
                        "classification_id",
                        "classification_name",
                        "second_wage",
                        "wage",
                        "hours_regular",
                        "hours_overtime",
                        "hours_doubletime",
                        "amount",
                        "sort_order",
                    )
                },
                fund_classification_id=ln.get("fund_classification_id"),
                line_kind=ln.get("line_kind"),
                extra_name=ln.get("extra_name"),
                taxable=ln.get("taxable"),
                days=ln.get("days"),
            )
        )
    for ln in pay.funds:
        db.add(
            PayStubUnionFund(
                pay_stub_id=stub.id,
                **{
                    k: ln.get(k)
                    for k in (
                        "fund_id",
                        "fund_name",
                        "benefit_code_id",
                        "local_id",
                        "local_name",
                        "sheet_id",
                        "sheet_label",
                        "classification_id",
                        "classification_name",
                        "paid_by",
                        "basis",
                        "hours_worked",
                        "hours_reported",
                        "base",
                        "rate",
                        "flat_amount",
                        "employee_amount",
                        "employer_amount",
                        "employee_amount_figured",
                        "charge_month",
                        "sort_order",
                    )
                },
            )
        )
    db.flush()


# ---------------------------------------------------------------------------
# Time entries
# ---------------------------------------------------------------------------


def check_entry_classification(
    db: Session, emp: Employee, classification_id: Optional[int]
) -> Optional[str]:
    """The sentence a time entry's classification is refused with, or None:
    it must be on file, and the employee must have a home local (the funds
    go there)."""
    if classification_id is None:
        return None
    cls = db.get(UnionClassification, classification_id)
    if cls is None:
        return f"Union classification {classification_id} is not on file."
    if emp.union_local_id is None:
        return (
            f"{emp.full_name} has no home local, so a time entry can't carry a "
            "union classification. Set the home local on the employee first."
        )
    return None
