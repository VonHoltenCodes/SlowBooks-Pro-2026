"""Local payroll taxes (#1691): the earned income tax and the Local Services
Tax of the jurisdictions a company sets up (app/models/local_tax.py).

Used only for an employee with a resident or a work-location jurisdiction.
Everyone else keeps the flat Employee.local_tax_rate, figured by the state
engines as before.

The rules are Pennsylvania's, read from:

- Act 32 (53 Pa.C.S. / Act 511 of 1965 as amended, Section 512(a)):
  https://www.legis.state.pa.us/WU01/LI/LI/US/HTM/1965/0/0511..HTM
  and DCED's Act 32 questions and answers:
  https://dced.pa.gov/local-government/local-income-tax-information/act32-faq/
    * withhold the greater of the employee's resident tax and the work
      location's nonresident tax (Section 512(a)(3));
    * all of it is owed to the work location's collector, whose quarterly
      return names each employee's resident jurisdiction (Section 512(a)(4)).
- The Local Services Tax (Act 511 Section 301.1), from the same act and
  https://dced.pa.gov/local-government/local-income-tax-information/local-services-tax/
    * over $10 a year: the year's amount divided by the pay periods the
      employer has in the calendar year, rounded DOWN to the cent, for each
      pay period; $10 or less: at once, on the first pay;
    * one share per pay period however many places the employee worked in it,
      and never more than $52 in a calendar year over every municipality;
    * an employee expected to earn less than $12,000 in the municipality may
      file an exemption certificate, good for one calendar year. Once the
      employer has paid them $12,000 there in the year, withholding starts:
      what was left out, in one sum, and the regular share from then on.
- The state's own register (DCED Municipal Statistics, EIT / PIT / LST Tax
  Registers) lists what each municipality set, and not every one is at those
  two figures: the 2027 register has two municipalities at $156 a year, and
  low-income amounts from $0 to $24,500. So a jurisdiction's rates carry its
  own low-income amount (blank: $12,000), and the year's limit is the
  jurisdiction's own amount where the register lists more than $52.

Another state's jurisdictions are figured the same way (the higher of the
two rates, the same per-period share) without the two Pennsylvania figures,
$52 and $12,000. A city under its own law, Philadelphia among them, is not
special-cased: the employer enters its resident and nonresident rates.

One value feeds the earned income tax: `local_taxable_wages`, which
payroll_service.calculate_withholdings hands to LocalTaxPlan.figure.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_DOWN, Decimal
from typing import Optional

from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.local_tax import (
    EIT,
    LST,
    LocalTaxJurisdiction,
    LocalTaxRate,
    PayStubLocalTax,
)
from app.models.payroll import (
    Employee,
    PayRun,
    PayRunStatus,
    PayStub,
    periods_per_year,
)
from app.services.accounting import _q

ZERO = Decimal("0")
CENT = Decimal("0.01")

# Pennsylvania's figures (the sources are in the module's docstring)
PA_LST_LUMP_SUM_AT_MOST = Decimal("10")
PA_LST_YEAR_MAXIMUM = Decimal("52")
PA_LST_LOW_INCOME = Decimal("12000")

KIND_WORDS = {EIT: "Earned Income Tax", LST: "Local Services Tax"}
KEY = "localtax:"  # a stub's detail lines: localtax:<kind>:<jurisdiction id>

DEFAULT_ACCOUNT_NAME = "Local Income Tax Payable"
# beside the seeded 2370 Other Payroll Deductions Payable
DEFAULT_ACCOUNT_NUMBERS = ("2375", "2376", "2377", "2378", "2379")


class LocalTaxProblem(ValueError):
    """Why something can't be figured, saved or posted, as a sentence."""


def _d(v) -> Decimal:
    return v if isinstance(v, Decimal) else Decimal(str(v or 0))


def money(v) -> str:
    return f"${_q(_d(v)):,.2f}"


# ---------------------------------------------------------------------------
# Figuring
# ---------------------------------------------------------------------------


def rate_in_force(j: LocalTaxJurisdiction, on: date) -> Optional[LocalTaxRate]:
    """The jurisdiction's latest rates dated on or before the day."""
    dated = [r for r in j.rates if r.effective_date <= on]
    return max(dated, key=lambda r: r.effective_date) if dated else None


def uses_jurisdictions(emp: Employee) -> bool:
    return bool(emp.resident_tax_jurisdiction_id or emp.work_tax_jurisdiction_id)


@dataclass
class LocalTaxResult:
    """One stub's local taxes: `rows` are PayStubLocalTax's fields."""

    rows: list = field(default_factory=list)
    detail: dict = field(default_factory=dict)
    warnings: list = field(default_factory=list)

    @property
    def total(self) -> Decimal:
        return sum((r["amount"] for r in self.rows), ZERO)


@dataclass
class _Lst:
    """The Local Services Tax position before this stub."""

    annual: Decimal
    share: Decimal  # this pay period's, before the year's limits
    withheld_here: Decimal = ZERO
    withheld_state: Decimal = ZERO  # every jurisdiction of the state
    left_out: Decimal = ZERO  # by a low-income exemption, not made up yet
    paid_here: Decimal = ZERO  # the year's wages in the jurisdiction
    low_income_exempt: bool = False
    # the year's pay there at which a low-income exemption ends
    exempt_under: Decimal = PA_LST_LOW_INCOME


@dataclass
class LocalTaxPlan:
    """What a stub's local taxes are figured from, whatever its wages:
    figure() can be asked for any wages (the gross-up asks many times)."""

    name: str  # the employee's
    owed_to: Optional[LocalTaxJurisdiction] = None
    work: Optional[LocalTaxJurisdiction] = None
    resident: Optional[LocalTaxJurisdiction] = None
    rate: Decimal = ZERO
    rate_basis: str = "resident"
    resident_rate: Optional[Decimal] = None
    nonresident_rate: Optional[Decimal] = None
    lst: Optional[_Lst] = None
    warnings: list = field(default_factory=list)

    def figure(self, local_taxable_wages, room) -> LocalTaxResult:
        """The taxes on `local_taxable_wages`; the Local Services Tax takes
        no more than `room`, the pay left after every other tax."""
        out = LocalTaxResult(warnings=list(self.warnings))
        if self.owed_to is None:
            return out
        wages = max(ZERO, _q(_d(local_taxable_wages)))
        eit = _q(wages * self.rate / Decimal("100"))
        self._add(
            out,
            EIT,
            eit,
            wages,
            rate=self.rate,
            rate_basis=self.rate_basis,
            resident_rate=self.resident_rate,
            nonresident_rate=self.nonresident_rate,
        )
        if self.lst is not None:
            self._figure_lst(out, wages, max(ZERO, _d(room) - eit))
        return out

    def _figure_lst(self, out: LocalTaxResult, wages: Decimal, room: Decimal) -> None:
        lst, state = self.lst, self.work.state
        year_left = max(ZERO, lst.annual - lst.withheld_here - lst.left_out)
        share = min(lst.share, year_left)
        exempt = lst.low_income_exempt
        if exempt and state == "PA" and lst.exempt_under <= 0:
            exempt = False
            out.warnings.append(
                f"{self.work.name} has no low-income exemption from the Local "
                f"Services Tax, so {self.name} pays it. To change that, set the "
                "exemption amount in its rates under Local Taxes."
            )
        elif exempt and state == "PA" and lst.paid_here + wages >= lst.exempt_under:
            exempt = False
            out.warnings.append(
                f"{self.name} has been paid {money(lst.exempt_under)} or more in "
                f"{self.work.name} this year, so the low-income exemption from the "
                "Local Services Tax has ended: this pay takes what was left out "
                "and the regular share."
            )
        if exempt:
            if share:
                self._add(
                    out, LST, ZERO, wages, annual_amount=lst.annual, waived_amount=share
                )
            return
        amount = share + lst.left_out
        if state == "PA":
            # $52 over every municipality, or this one's own amount where
            # the state's register lists more
            limit = max(PA_LST_YEAR_MAXIMUM, lst.annual)
            amount = min(amount, limit - lst.withheld_state)
        amount = max(ZERO, min(amount, _q(room)))
        if amount:
            self._add(
                out,
                LST,
                amount,
                wages,
                annual_amount=lst.annual,
                catch_up_amount=max(ZERO, amount - share),
            )

    def _add(self, out: LocalTaxResult, kind: str, amount, wages, **more) -> None:
        j = self.owed_to if kind == EIT else self.work
        out.rows.append(
            {
                "kind": kind,
                "jurisdiction_id": j.id,
                "jurisdiction_name": j.name,
                "state": j.state,
                "work_jurisdiction_id": self.work.id if self.work else None,
                "work_name": self.work.name if self.work else None,
                "work_code": self.work.code if self.work else None,
                "resident_jurisdiction_id": self.resident.id if self.resident else None,
                "resident_name": self.resident.name if self.resident else None,
                "resident_code": self.resident.code if self.resident else None,
                "wages": wages,
                "amount": amount,
                **more,
            }
        )
        if amount:
            key = f"{KEY}{kind}:{j.id}"
            out.detail[key] = amount
            out.detail[f"meta:{key}"] = f"{KIND_WORDS[kind]} ({j.name})"


def _year_rows(db: Session, employee_id: int, year: int) -> list[PayStubLocalTax]:
    """The employee's local tax rows on the year's stubs, void runs left out."""
    return (
        db.query(PayStubLocalTax)
        .join(PayStub, PayStubLocalTax.pay_stub_id == PayStub.id)
        .join(PayRun, PayStub.pay_run_id == PayRun.id)
        .filter(
            PayStub.employee_id == employee_id,
            PayRun.status != PayRunStatus.VOID,
            PayRun.pay_date >= date(year, 1, 1),
            PayRun.pay_date <= date(year, 12, 31),
        )
        .all()
    )


def _same_period(a_start: date, a_end: date, b_start: date, b_end: date) -> bool:
    """Two pay runs for one pay period: they share more than half the days
    of the shorter one (an off-cycle run inside a period, a corrected run a
    day off), not the one day two neighboring periods may both name."""
    shared = (min(a_end, b_end) - max(a_start, b_start)).days + 1
    shorter = min((a_end - a_start).days, (b_end - b_start).days) + 1
    return shared * 2 > shorter


def _lst_position(
    db: Session,
    emp: Employee,
    work: LocalTaxJurisdiction,
    annual: Decimal,
    pay_date: date,
    period_start: date,
    period_end: date,
    exempt_under: Optional[Decimal] = None,
) -> Optional[_Lst]:
    """The Local Services Tax before this stub; None when this stub takes
    none (its pay period already had its share, or another place already
    took a once-a-year amount)."""
    rows = _year_rows(db, emp.id, pay_date.year)
    lst_rows = [r for r in rows if r.kind == LST]
    for r in lst_rows:
        run = r.pay_stub.pay_run
        if _same_period(period_start, period_end, run.period_start, run.period_end):
            return None
    here = [r for r in lst_rows if r.jurisdiction_id == work.id]
    in_state = sum((_d(r.amount) for r in lst_rows if r.state == work.state), ZERO)
    withheld_here = sum((_d(r.amount) for r in here), ZERO)
    if annual <= PA_LST_LUMP_SUM_AT_MOST:
        # owed once, where the employee first worked in the year
        if in_state > withheld_here:
            return None
        share = annual
    else:
        share = (annual / periods_per_year(emp.pay_frequency)).quantize(
            CENT, rounding=ROUND_DOWN
        )
    return _Lst(
        annual=annual,
        share=share,
        withheld_here=withheld_here,
        withheld_state=in_state,
        left_out=sum((_d(r.waived_amount) - _d(r.catch_up_amount) for r in here), ZERO),
        paid_here=sum(
            (
                _d(r.wages)
                for r in rows
                if r.kind == EIT and r.work_jurisdiction_id == work.id
            ),
            ZERO,
        ),
        low_income_exempt=bool(emp.lst_exempt),
        exempt_under=PA_LST_LOW_INCOME if exempt_under is None else exempt_under,
    )


def plan_for(
    db: Session,
    emp: Employee,
    work_state: str,
    pay_date: date,
    period_start: date,
    period_end: date,
    takes_lst: bool = True,
) -> Optional[LocalTaxPlan]:
    """How to figure the employee's local taxes on a stub, or None for an
    employee with no jurisdictions (the flat rate's). `takes_lst` is False
    for a bonus: the Local Services Tax goes by the pay period, not the
    check. LocalTaxProblem when a jurisdiction has no rates yet on the pay
    date."""
    if not uses_jurisdictions(emp):
        return None
    work = db.get(LocalTaxJurisdiction, emp.work_tax_jurisdiction_id or 0)
    resident = db.get(LocalTaxJurisdiction, emp.resident_tax_jurisdiction_id or 0)
    plan = LocalTaxPlan(name=emp.full_name, work=work, resident=resident)
    place = work or resident
    if work_state and work_state != place.state:
        plan.warnings.append(
            f"{emp.full_name}: no local tax was figured. This pay is for work in "
            f"{work_state}, and {place.name} is in {place.state}."
        )
        return plan

    def rates(j: LocalTaxJurisdiction) -> LocalTaxRate:
        got = rate_in_force(j, pay_date)
        if got is None:
            raise LocalTaxProblem(
                f"{j.name} has no local tax rates for {pay_date:%Y-%m-%d}, and "
                f"{emp.full_name} is taxed there. Enter its rates under Local "
                "Taxes, then create the run again."
            )
        return got

    if resident is not None and resident.state == place.state:
        plan.resident_rate = _d(rates(resident).resident_rate)
    if work is not None:
        at_work = rates(work)
        plan.nonresident_rate = _d(at_work.nonresident_rate)
    plan.owed_to = place
    # the greater of the two (Act 32, Section 512(a)(3))
    if plan.nonresident_rate is None or (
        plan.resident_rate is not None and plan.resident_rate >= plan.nonresident_rate
    ):
        plan.rate, plan.rate_basis = plan.resident_rate, "resident"
    else:
        plan.rate, plan.rate_basis = plan.nonresident_rate, "nonresident"

    if work is not None and takes_lst and _d(at_work.lst_annual) > 0:
        if not (emp.lst_exempt and emp.lst_exempt_reason == "withheld_elsewhere"):
            plan.lst = _lst_position(
                db,
                emp,
                work,
                _d(at_work.lst_annual),
                pay_date,
                period_start,
                period_end,
                exempt_under=(
                    None
                    if at_work.lst_exempt_under is None
                    else _d(at_work.lst_exempt_under)
                ),
            )
    return plan


def record(stub: PayStub, result: Optional[LocalTaxResult]) -> None:
    """Freeze the taxes on the stub."""
    for row in result.rows if result is not None else ():
        stub.local_taxes.append(PayStubLocalTax(**row))


def stub_total(stub, kind: Optional[str] = None) -> Decimal:
    """What a stub withheld from jurisdictions (part of its
    state_other_employee), or one kind of it. Zero on a flat-rate stub."""
    return sum(
        (
            _d(r.amount)
            for r in getattr(stub, "local_taxes", None) or ()
            if kind is None or r.kind == kind
        ),
        ZERO,
    )


# ---------------------------------------------------------------------------
# Posting
# ---------------------------------------------------------------------------


def default_account(db: Session, create: bool = False) -> Optional[Account]:
    """The liability account local taxes are owed from unless a jurisdiction
    names another: Local Income Tax Payable, made the first time a pay run
    needs it."""
    liabilities = db.query(Account).filter(
        Account.account_type == AccountType.LIABILITY
    )
    found = (
        liabilities.filter(
            Account.is_system.is_(True),
            Account.account_number.in_(DEFAULT_ACCOUNT_NUMBERS),
        )
        .order_by(Account.account_number)
        .first()
    ) or liabilities.filter(Account.name == DEFAULT_ACCOUNT_NAME).first()
    if found is not None or not create:
        return found
    taken = {
        n
        for (n,) in db.query(Account.account_number).filter(
            Account.account_number.in_(DEFAULT_ACCOUNT_NUMBERS)
        )
    }
    number = next((n for n in DEFAULT_ACCOUNT_NUMBERS if n not in taken), None)
    acct = Account(
        account_number=number,
        name=DEFAULT_ACCOUNT_NAME,
        account_type=AccountType.LIABILITY,
        is_system=True,
        balance=ZERO,
    )
    db.add(acct)
    db.flush()
    return acct


def account_ids(db: Session) -> set[int]:
    """Every account local taxes are owed from: the default once it is made,
    and any a jurisdiction names. No customer's deposit is kept in one."""
    default = default_account(db)
    named = db.query(LocalTaxJurisdiction.liability_account_id).filter(
        LocalTaxJurisdiction.liability_account_id.isnot(None)
    )
    return {i for (i,) in named} | ({default.id} if default else set())


def account_problem(db: Session, acct: Optional[Account]) -> str:
    """Why an account can't hold local taxes owed, by the rule the payroll
    accounts in Settings follow; "" when it can."""
    from app.services.payroll_accounts import PostingPiece
    from app.services.payroll_accounts import account_problem as problem_with

    piece = PostingPiece("", "local tax liability", ("liability",), ())
    return problem_with(acct, piece, db)


def post(db: Session, run: PayRun) -> dict[int, Decimal]:
    """The run's local taxes by the liability account each is owed from, and
    the account kept on each row (Make Bill clears the same one)."""
    out: dict[int, Decimal] = {}
    for stub in run.stubs:
        for row in stub.local_taxes:
            amount = _d(row.amount)
            if not amount:
                continue
            acct = row.jurisdiction.liability_account
            if acct is None:
                acct = default_account(db, create=True)
            problem = account_problem(db, acct)
            if problem:
                raise LocalTaxProblem(
                    f"{row.jurisdiction_name}: {problem} Change it under Local "
                    "Taxes, then process the run again."
                )
            row.liability_account_id = acct.id
            out[acct.id] = out.get(acct.id, ZERO) + amount
    return out


def billed_notes(db: Session, run: PayRun) -> list[str]:
    """For a void run, the standing bills that still hold its local taxes."""
    from app.services.benefits_engine import live_bills

    rows = [r for s in run.stubs for r in s.local_taxes if r.bill_id]
    live = live_bills(db, {r.bill_id for r in rows})
    amounts: dict[int, Decimal] = {}
    for r in rows:
        if r.bill_id in live:
            amounts[r.bill_id] = amounts.get(r.bill_id, ZERO) + _d(r.amount)
    return [
        f"This run is void, and {money(amount)} of its local taxes is on bill "
        f"{live[i].bill_number or i}, which still includes it: void or adjust "
        "that bill under Bills."
        for i, amount in sorted(amounts.items())
    ]


# ---------------------------------------------------------------------------
# Jurisdictions
# ---------------------------------------------------------------------------


def usage(db: Session, j: LocalTaxJurisdiction) -> dict:
    """The employees set to the jurisdiction, and whether a stub names it."""
    employees = (
        db.query(Employee)
        .filter(
            (Employee.resident_tax_jurisdiction_id == j.id)
            | (Employee.work_tax_jurisdiction_id == j.id)
        )
        .order_by(Employee.last_name, Employee.first_name)
        .all()
    )
    on_stub = (
        db.query(PayStubLocalTax.id)
        .filter(
            (PayStubLocalTax.jurisdiction_id == j.id)
            | (PayStubLocalTax.work_jurisdiction_id == j.id)
            | (PayStubLocalTax.resident_jurisdiction_id == j.id)
        )
        .first()
        is not None
    )
    return {"employees": employees, "on_stub": on_stub}


def check_employee(db: Session, fields: dict, emp: Optional[Employee] = None) -> None:
    """An employee's local tax fields as sent (`fields` is changed in place):
    each jurisdiction is on file and, when newly chosen, active; the
    exemption has a reason, and the reason goes when the exemption does."""
    for key, words in (
        ("resident_tax_jurisdiction_id", "resident"),
        ("work_tax_jurisdiction_id", "work location"),
    ):
        if fields.get(key) is None:
            continue
        j = db.get(LocalTaxJurisdiction, fields[key])
        if j is None:
            raise LocalTaxProblem(f"The {words} jurisdiction chosen is not on file.")
        if not j.is_active and (emp is None or getattr(emp, key) != j.id):
            raise LocalTaxProblem(
                f"{j.name} is inactive. Choose another {words} jurisdiction, or "
                "make it active under Local Taxes."
            )
    if "lst_exempt" in fields or "lst_exempt_reason" in fields:
        exempt = fields.get("lst_exempt", emp.lst_exempt if emp else False)
        reason = fields.get("lst_exempt_reason", emp.lst_exempt_reason if emp else None)
        fields["lst_exempt"] = bool(exempt)
        fields["lst_exempt_reason"] = (reason or "low_income") if exempt else None
