"""The developer sandbox: a made-up company's books for calendar year 2026,
for someone writing a program that works with SlowBooks Pro (#1792).

The year is built around the awkward but valid cases a tax-forms filler, a
payroll service or a receipt scanner meets. What each case should come to is
worked out beside it in app/seed/sandbox_answers.py.

Two parts. The plan (PEOPLE, paychecks(), VENDORS, VENDOR_PAYMENTS, ...) says
what happened and holds no figure the app works out. build() then enters the
plan through the app's own API functions, one call per form a person would
fill in, so the ledger is the one the app itself would have made.

Every date is written down, and nothing here reads the clock or a random
number: two builds give the same books. Every name, address and number is
made up; no tax ID or Social Security number here is one that is ever issued.

One source for both ways in: Companies -> Make a developer sandbox
(app/services/company_service.py) and scripts/build_sandbox.py.
"""

from __future__ import annotations

import inspect
import logging
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

YEAR = 2026
BOOKS_BEGAN = date(YEAR, 1, 1)
YEAR_END = date(YEAR, 12, 31)

COMPANY_SETTINGS = {
    "company_address1": "1 Sandbox Way",
    "company_city": "Anytown",
    "company_state": "IL",
    "company_zip": "60000",
    "company_phone": "555-0100",
    "company_tax_id": "00-0000001",
    "entity_type": "s_corp",
}

# What marks a company as a sandbox, in its own settings: the reset looks for
# it before it replaces anything, and every page says so. It is not in
# DEFAULT_SETTINGS, so Save Settings cannot put it on a real company.
SANDBOX_KEY = "developer_sandbox"
SANDBOX_VERSION = "2026.1"

ZERO = Decimal("0")


def cents(value) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), ROUND_HALF_UP)


# ---------------------------------------------------------------------------
# Payroll
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Person:
    key: str
    first_name: str
    last_name: str
    ssn_last_four: str
    pay_type: str
    pay_rate: Decimal
    pay_frequency: str
    hired: date
    case: str
    left: date | None = None
    work_state: str = "IL"
    residence_state: str = "IL"
    # a second work state, and the first day worked there
    moves_to: tuple[str, date] | None = None
    # percent of gross; the company matches dollar for dollar up to 3%
    deferral_pct: Decimal = ZERO
    # a more than 2% S corporation shareholder's health premium, a paycheck
    shareholder_premium: Decimal = ZERO

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"


MATCH_LIMIT_PCT = Decimal("3")

PEOPLE = (
    Person(
        "overbase",
        "Olive",
        "Overbase",
        "0001",
        "salary",
        Decimal("240000"),
        "monthly",
        date(YEAR, 1, 1),
        "Paid over the Social Security wage base and over the $200,000 where "
        "Additional Medicare Tax starts. Paid monthly, the month after, so "
        "March, June and September are each paid in the next quarter. 401(k) "
        "with a company match. Owns more than 2% of the S corporation, whose "
        "health premium for the owner is wages in box 1 but not for Social "
        "Security, Medicare or FUTA.",
        deferral_pct=Decimal("5"),
        shareholder_premium=Decimal("600"),
    ),
    Person(
        "hourly",
        "Harold",
        "Hourly",
        "0002",
        "hourly",
        Decimal("26.50"),
        "biweekly",
        date(YEAR, 1, 1),
        "Hourly, the whole year, with overtime in two pay periods. Over the "
        "FUTA wage base.",
    ),
    Person(
        "midyear",
        "Sylvia",
        "Startjuly",
        "0003",
        "salary",
        Decimal("65000"),
        "biweekly",
        date(YEAR, 7, 5),
        "Salaried, hired mid-year. 401(k) with a company match.",
        deferral_pct=Decimal("4"),
    ),
    Person(
        "left",
        "Lee",
        "Leftinmay",
        "0004",
        "hourly",
        Decimal("17.25"),
        "biweekly",
        date(YEAR, 1, 1),
        "Part-time, left on May 15. Paid less than the FUTA wage base.",
        left=date(YEAR, 5, 15),
    ),
    Person(
        "twostates",
        "Tess",
        "Twostates",
        "0005",
        "hourly",
        Decimal("24.00"),
        "biweekly",
        date(YEAR, 1, 1),
        "Lives in Indiana. Worked there until July 4, then in Illinois: one "
        "W-2 with two state lines.",
        work_state="IN",
        residence_state="IN",
        moves_to=("IL", date(YEAR, 7, 5)),
    ),
)

# Overtime hours, by person and the day the pay period ends
OVERTIME = {
    ("hourly", date(YEAR, 3, 14)): Decimal("6"),
    ("hourly", date(YEAR, 10, 24)): Decimal("4.5"),
}

# The monthly paydays: each month is paid on the next month's first days,
# but December on the 31st, so the year holds twelve.
MONTHLY_PAYDAYS = (
    date(YEAR, 2, 3),
    date(YEAR, 3, 3),
    date(YEAR, 4, 3),
    date(YEAR, 5, 4),
    date(YEAR, 6, 3),
    date(YEAR, 7, 3),
    date(YEAR, 8, 3),
    date(YEAR, 9, 3),
    date(YEAR, 10, 5),
    date(YEAR, 11, 3),
    date(YEAR, 12, 3),
    date(YEAR, 12, 31),
)
FIRST_BIWEEKLY_START = date(YEAR, 1, 4)
BIWEEKLY_PERIODS = 25


@dataclass(frozen=True)
class Paycheck:
    """One planned paycheck: what goes in, never a tax."""

    person: Person
    start: date
    end: date
    payday: date
    hours: Decimal
    overtime: Decimal
    gross: Decimal
    state: str

    @property
    def deferral(self) -> Decimal:
        return cents(self.gross * self.person.deferral_pct / 100)

    @property
    def match(self) -> Decimal:
        pct = min(self.person.deferral_pct, MATCH_LIMIT_PCT)
        return cents(self.gross * pct / 100)

    @property
    def premium(self) -> Decimal:
        return self.person.shareholder_premium


def _paycheck(p: Person, start: date, end: date, payday: date) -> Paycheck | None:
    if p.hired > end or (p.left and p.left < start):
        return None
    state = p.moves_to[0] if p.moves_to and start >= p.moves_to[1] else p.work_state
    hours = overtime = ZERO
    if p.pay_type == "salary":
        gross = p.pay_rate / (12 if p.pay_frequency == "monthly" else 26)
    else:
        hours = Decimal("36") if p.key == "left" else Decimal("80")
        if p.left and p.left < end:
            hours = hours / 2  # one of the period's two weeks
        overtime = OVERTIME.get((p.key, end), ZERO)
        gross = (hours + overtime * Decimal("1.5")) * p.pay_rate
    return Paycheck(p, start, end, payday, hours, overtime, cents(gross), state)


def pay_periods() -> list[tuple[date, date, date, str]]:
    """(first day, last day, payday, frequency) of the year's pay runs, in
    the order they were paid."""
    out = []
    for month, payday in enumerate(MONTHLY_PAYDAYS, 1):
        start = date(YEAR, month, 1)
        after = date(YEAR, month + 1, 1) if month < 12 else date(YEAR + 1, 1, 1)
        out.append((start, after - timedelta(days=1), payday, "monthly"))
    for n in range(BIWEEKLY_PERIODS):
        start = FIRST_BIWEEKLY_START + timedelta(days=14 * n)
        end = start + timedelta(days=13)
        out.append((start, end, end + timedelta(days=5), "biweekly"))
    return sorted(out, key=lambda run: (run[2], run[3]))


def paychecks() -> list[list[Paycheck]]:
    """The year's planned paychecks, one list a pay run."""
    runs = []
    for start, end, payday, frequency in pay_periods():
        checks = [
            _paycheck(p, start, end, payday)
            for p in PEOPLE
            if p.pay_frequency == frequency
        ]
        runs.append([c for c in checks if c])
    return runs


# ---------------------------------------------------------------------------
# Rental properties (the classes), and what each took in and cost
# ---------------------------------------------------------------------------

MAPLE, HARBOR, CEDAR = "Maple Court", "Harbor Street Duplex", "Cedar Lane"
CLASSES = (MAPLE, HARBOR, CEDAR)

# account number: (name, type, detail type or None) added to the seeded chart
EXTRA_ACCOUNTS = {
    "4050": ("Rental Income", "income"),
    "6310": ("Property Taxes", "expense"),
}

# Rent by class and the months it was received in: Cedar Lane stood empty
# after March, and ends the year at a loss.
RENTS = {
    MAPLE: (Decimal("9000.00"), range(1, 13)),
    HARBOR: (Decimal("6500.00"), range(1, 13)),
    CEDAR: (Decimal("1800.00"), range(1, 4)),
}

# ---------------------------------------------------------------------------
# Vendors
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Supplier:
    key: str
    name: str
    tax_id: str | None
    case: str
    form: str | None = "NEC"  # NEC, MISC or None (not a 1099 vendor)
    w9: bool = True
    extra: dict = field(default_factory=dict)


VENDORS = (
    Supplier(
        "part_card",
        "Partly By Card Repairs",
        "00-0000011",
        "Paid partly by card. A card payment is left off the 1099.",
    ),
    Supplier(
        "expense",
        "Entered As Expense Cleaning",
        "00-0000012",
        "Paid through Enter Expenses, never a bill; one of them by card.",
    ),
    Supplier(
        "under",
        "Just Under Landscaping",
        "00-0000013",
        "One cent under the 1099-NEC threshold.",
    ),
    Supplier(
        "exactly",
        "Exactly At Painting",
        "00-0000014",
        "Exactly at the 1099-NEC threshold, which is reportable.",
    ),
    Supplier(
        "over",
        "Just Over Plumbing",
        "00-0000015",
        "One cent over the 1099-NEC threshold.",
    ),
    Supplier(
        "landlord",
        "Office Landlord Holdings",
        "00-0000016",
        "Office rent: a 1099-MISC, box 1.",
        form="MISC",
    ),
    Supplier(
        "same_1",
        "Same Number Electric",
        "00-0000017",
        "Two vendors with one tax ID, each under the threshold and over it together.",
    ),
    Supplier(
        "same_2",
        "Same Number Lighting",
        "00-0000017",
        "The second vendor with that tax ID.",
    ),
    Supplier(
        "no_w9",
        "No Form On File Roofing",
        None,
        "Over the threshold with no W-9 on file and no tax ID.",
        w9=False,
    ),
    Supplier(
        "corporation",
        "Incorporated Insurance Corp",
        "00-0000018",
        "Not a 1099 vendor: on no 1099, however much it was paid.",
        form=None,
    ),
    Supplier(
        "supply",
        "Placeholder Hardware Store",
        None,
        "A store, for coding receipts to.",
        form=None,
        w9=False,
    ),
)


@dataclass(frozen=True)
class Paid:
    """Money paid to a vendor. `how` is "bill" (entered, then paid) or
    "expense" (Enter Expense); `lines` are (account number, class or None,
    amount)."""

    vendor: str
    day: date
    how: str
    paid_from: str
    lines: tuple[tuple[str, str | None, Decimal], ...]

    @property
    def amount(self) -> Decimal:
        return sum((amount for _a, _c, amount in self.lines), ZERO)

    @property
    def by_card(self) -> bool:
        return self.paid_from == CARD


CHECKING, SAVINGS, CARD = "1000", "1010", "2100"


def _paid(vendor, month, day, how, paid_from, *lines) -> Paid:
    return Paid(
        vendor,
        date(YEAR, month, day),
        how,
        paid_from,
        tuple((account, klass, Decimal(amount)) for account, klass, amount in lines),
    )


VENDOR_PAYMENTS = (
    _paid("part_card", 2, 12, "bill", CHECKING, ("6600", MAPLE, "3000.00")),
    _paid("part_card", 8, 20, "bill", CARD, ("6600", MAPLE, "1500.00")),
    _paid("expense", 4, 8, "expense", CHECKING, ("6600", HARBOR, "1250.00")),
    _paid("expense", 9, 16, "expense", CHECKING, ("6600", HARBOR, "1200.00")),
    _paid("expense", 11, 4, "expense", CARD, ("6600", HARBOR, "400.00")),
    _paid("under", 5, 21, "bill", CHECKING, ("6600", MAPLE, "1999.99")),
    _paid("exactly", 6, 11, "bill", CHECKING, ("6600", HARBOR, "2000.00")),
    _paid("over", 7, 9, "bill", CHECKING, ("6600", CEDAR, "2000.01")),
    *(
        _paid("landlord", m, 2, "bill", CHECKING, ("6500", None, "1500.00"))
        for m in range(1, 13)
    ),
    _paid("same_1", 3, 19, "bill", CHECKING, ("6600", MAPLE, "1200.00")),
    _paid("same_2", 10, 15, "bill", CHECKING, ("6600", CEDAR, "1100.00")),
    _paid("no_w9", 4, 23, "bill", CHECKING, ("6600", CEDAR, "2600.00")),
    # one payment split over the properties
    _paid(
        "corporation",
        1,
        15,
        "expense",
        CHECKING,
        ("6300", MAPLE, "2400.00"),
        ("6300", HARBOR, "1800.00"),
        ("6300", CEDAR, "900.00"),
    ),
    _paid("supply", 3, 6, "expense", CARD, ("6400", None, "84.37")),
    _paid(
        "supply",
        9,
        24,
        "expense",
        CARD,
        ("6600", MAPLE, "61.15"),
        ("6600", CEDAR, "38.85"),
    ),
)

# Property taxes, paid to the county: an expense with a payee and no vendor
PROPERTY_TAXES = (
    (date(YEAR, 6, 1), MAPLE, Decimal("4200.00")),
    (date(YEAR, 6, 1), HARBOR, Decimal("3100.00")),
    (date(YEAR, 6, 1), CEDAR, Decimal("1650.00")),
)

# ---------------------------------------------------------------------------
# Customers, jobs and cost codes
# ---------------------------------------------------------------------------

TENANT = "Made-Up Tenants"
CLIENT = "Example Client Homes"
JOBS = ("Kitchen refresh", "Porch repair")
COST_CODES = (("L-100", "Labor", "labor"), ("M-200", "Materials", "material"))
FEE = Decimal("95000.00")
# (invoice date, job or None, amount, day it was paid or None)
FEES = (
    (date(YEAR, 3, 31), None, FEE, date(YEAR, 4, 14)),
    (date(YEAR, 6, 30), None, FEE, date(YEAR, 7, 14)),
    (date(YEAR, 9, 30), None, FEE, date(YEAR, 10, 14)),
    (date(YEAR, 11, 16), JOBS[0], Decimal("12400.00"), date(YEAR, 12, 1)),
    # still open at the year's end
    (date(YEAR, 12, 15), JOBS[1], Decimal("5600.00"), None),
)
# a receipt already coded to a job and a cost code: (day, job, code, amount)
JOB_RECEIPT = (date(YEAR, 11, 9), JOBS[0], "M-200", Decimal("312.48"))

OWNER_PUT_IN = Decimal("250000.00")

# ---------------------------------------------------------------------------
# Fixed assets
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Asset:
    name: str
    type_name: str
    bought: date
    cost: Decimal
    salvage: Decimal
    life_years: int
    # months of depreciation in the year, counted by hand
    months: int
    case: str
    taken_before: Decimal = ZERO


ASSETS = (
    Asset(
        "Made-up work van",
        "Vehicles",
        date(YEAR - 3, 12, 31),
        Decimal("30000.00"),
        ZERO,
        5,
        12,
        "Owned before the books began, two years' depreciation taken: a full "
        "year of straight-line depreciation.",
        taken_before=Decimal("12000.00"),
    ),
    Asset(
        "Made-up copier",
        "Equipment",
        date(YEAR, 3, 31),
        Decimal("6000.00"),
        Decimal("600.00"),
        5,
        9,
        "Bought during the year from Checking, with a salvage value.",
    ),
)


# ---------------------------------------------------------------------------
# Building it, through the app's own API functions
# ---------------------------------------------------------------------------


def _request():
    """What an API function that asks who is calling is given: a signed-in
    administrator, as + New Company's own person is."""
    from starlette.requests import Request

    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/",
            "query_string": b"",
            "headers": [],
            "session": {"authenticated": True, "role": "admin"},
        }
    )


def call(function, db: Session, **given):
    """Call an API function as FastAPI would: the session, a request where it
    takes one, and its own default for every query field left out."""
    kwargs = {}
    for name, param in inspect.signature(function).parameters.items():
        if name in given:
            kwargs[name] = given.pop(name)
        elif name == "db":
            kwargs[name] = db
        elif name == "request":
            kwargs[name] = _request()
        elif param.default is not inspect.Parameter.empty:
            default = param.default
            # Query(False) and the like carry the default inside them
            kwargs[name] = (
                default.default if hasattr(default, "json_schema_extra") else default
            )
    if given:
        raise TypeError(f"{function.__name__} takes no {', '.join(sorted(given))}")
    return function(**kwargs)


def _id(answer) -> int:
    return answer["id"] if isinstance(answer, dict) else answer.id


class _Builder:
    def __init__(self, db: Session):
        self.db = db
        self.classes: dict[str, int] = {}
        self.vendors: dict[str, int] = {}
        self.people: dict[str, int] = {}
        self.jobs: dict[str, int] = {}
        self.codes: dict[str, int] = {}

    def account(self, number: str) -> int:
        from app.models.accounts import Account

        return (
            self.db.query(Account.id).filter(Account.account_number == number).scalar()
        )

    # -- the lists -------------------------------------------------------

    def lists(self) -> None:
        from app.routes.accounts import create_account
        from app.routes.classes import create_class
        from app.routes.cost_codes import create_cost_code
        from app.routes.customers import create_customer
        from app.routes.items import create_item
        from app.routes.jobs import create_job
        from app.routes.vendors import create_vendor
        from app.schemas.accounts import AccountCreate
        from app.schemas.classes import ClassCreate
        from app.schemas.contacts import CustomerCreate, VendorCreate
        from app.schemas.cost_codes import CostCodeCreate
        from app.schemas.items import ItemCreate
        from app.schemas.jobs import JobCreate

        db = self.db
        for number, (name, kind) in EXTRA_ACCOUNTS.items():
            data = AccountCreate(name=name, account_number=number, account_type=kind)
            call(create_account, db, data=data)
        for name in CLASSES:
            data = ClassCreate(name=name)
            self.classes[name] = _id(call(create_class, db, data=data))
        for n, v in enumerate(VENDORS, 1):
            data = VendorCreate(
                name=v.name,
                address1=f"{n} Placeholder Street",
                city="Anytown",
                state="IL",
                zip="60000",
                phone="555-0100",
                tax_id=v.tax_id,
                is_1099_vendor=v.form is not None,
                vendor_1099_type=v.form,
                vendor_1099_misc_box="1" if v.form == "MISC" else None,
                w9_on_file=v.w9,
            )
            # force: names chosen to say what they are can look alike
            made = call(create_vendor, db, data=data, force=True)
            self.vendors[v.key] = _id(made)
        address = dict(
            bill_address1="2 Sandbox Way",
            bill_city="Anytown",
            bill_state="IL",
            bill_zip="60000",
            is_taxable=False,
        )
        self.tenant, self.client = (
            _id(call(create_customer, db, data=CustomerCreate(name=name, **address)))
            for name in (TENANT, CLIENT)
        )
        for name in JOBS:
            data = JobCreate(
                customer_id=self.client, name=name, start_date=date(YEAR, 10, 1)
            )
            self.jobs[name] = _id(call(create_job, db, data=data))
        for code, name, kind in COST_CODES:
            data = CostCodeCreate(code=code, name=name, cost_type=kind)
            self.codes[code] = _id(call(create_cost_code, db, data=data))
        self.rent_item, self.fee_item = (
            _id(
                call(
                    create_item,
                    db,
                    data=ItemCreate(
                        name=name,
                        item_type="service",
                        income_account_id=self.account(number),
                        is_taxable=False,
                    ),
                )
            )
            for name, number in (("Monthly rent", "4050"), ("Services", "4000"))
        )

    def people_and_benefits(self) -> None:
        from app.routes.benefits import create_code, create_enrollment
        from app.routes.employees import create_employee
        from app.routes.payroll.earnings_types import create_earnings_type
        from app.schemas.benefits import (
            BenefitCodeCreate,
            BenefitRateIn,
            EmployeeBenefitCreate,
        )
        from app.schemas.earnings_types import EarningsTypeCreate
        from app.schemas.payroll import EmployeeCreate

        db = self.db
        plan = BenefitCodeCreate(
            code="401K",
            name="401(k) Traditional",
            kind="both",
            category="pretax",
            calc_method="percent_of_gross",
            employer_calc_method="match_percent",
            reduces_federal=True,
            reduces_state=True,
            w2_box12_employee="D",
            expense_account_id=self.account("6150"),
            liability_account_id=self.account("2380"),
            effective_from=BOOKS_BEGAN,
            rate=BenefitRateIn(
                effective_from=BOOKS_BEGAN,
                employer_rate=100,
                employer_match_limit_pct=float(MATCH_LIMIT_PCT),
            ),
        )
        plan_id = _id(call(create_code, db, data=plan))
        premium = EarningsTypeCreate(
            name="Shareholder health insurance",
            calc_method="typed",
            subject_ss=False,
            subject_medicare=False,
            subject_futa=False,
            subject_suta=False,
            non_cash=True,
            shareholders_only=True,
            w2_box14_label="S CORP HEALTH",
        )
        self.premium_type = _id(call(create_earnings_type, db, data=premium))
        for n, p in enumerate(PEOPLE, 1):
            data = EmployeeCreate(
                first_name=p.first_name,
                last_name=p.last_name,
                ssn_last_four=p.ssn_last_four,
                pay_type=p.pay_type,
                pay_rate=float(p.pay_rate),
                pay_frequency=p.pay_frequency,
                address1=f"{n} Example Avenue",
                city="Anytown",
                state=p.residence_state,
                zip="46000" if p.residence_state == "IN" else "60000",
                work_state=p.work_state,
                residence_state=p.residence_state,
                scorp_shareholder=bool(p.shareholder_premium),
                hire_date=p.hired,
            )
            self.people[p.key] = _id(call(create_employee, db, data=data))
            if p.deferral_pct:
                enrolled = EmployeeBenefitCreate(
                    employee_id=self.people[p.key],
                    benefit_code_id=plan_id,
                    employee_rate=float(p.deferral_pct),
                    start_date=p.hired,
                )
                call(create_enrollment, db, data=enrolled)

    # -- the year --------------------------------------------------------

    def opening(self) -> None:
        from app.routes.journal import create_manual_journal_entry
        from app.schemas.journal import JournalEntryCreate, JournalLineCreate

        data = JournalEntryCreate(
            date=BOOKS_BEGAN,
            description="Owner's investment",
            lines=[
                JournalLineCreate(
                    account_id=self.account(CHECKING), debit=OWNER_PUT_IN
                ),
                JournalLineCreate(account_id=self.account("3000"), credit=OWNER_PUT_IN),
            ],
        )
        call(create_manual_journal_entry, self.db, data=data)

    def pay_run(self, checks: list[Paycheck]) -> None:
        from app.routes.employees import update_employee
        from app.routes.payroll.runs import create_pay_run, process_pay_run
        from app.schemas.earnings_types import EarningsLineInput
        from app.schemas.payroll import EmployeeUpdate, PayRunCreate, PayStubInput

        stubs = []
        for c in checks:
            employee_id = self.people[c.person.key]
            if c.person.moves_to and c.start == c.person.moves_to[1]:
                data = EmployeeUpdate(work_state=c.person.moves_to[0])
                call(update_employee, self.db, emp_id=employee_id, data=data)
            stubs.append(
                PayStubInput(
                    employee_id=employee_id,
                    regular_hours=float(c.hours),
                    overtime_hours=float(c.overtime),
                    earnings=(
                        [
                            EarningsLineInput(
                                earnings_type_id=self.premium_type, amount=c.premium
                            )
                        ]
                        if c.premium
                        else []
                    ),
                )
            )
        first = checks[0]
        data = PayRunCreate(
            period_start=first.start,
            period_end=first.end,
            pay_date=first.payday,
            stubs=stubs,
        )
        run = call(create_pay_run, self.db, data=data)
        call(process_pay_run, self.db, run_id=run.id)
        for c in checks:
            if c.person.left and c.start <= c.person.left <= c.end:
                call(
                    update_employee,
                    self.db,
                    emp_id=self.people[c.person.key],
                    data=EmployeeUpdate(is_active=False),
                )

    def rent(self, klass: str, day: date, amount: Decimal) -> None:
        from app.routes.sales_receipts import create_sales_receipt
        from app.schemas.invoices import InvoiceLineCreate
        from app.schemas.sales_receipts import SalesReceiptCreate

        data = SalesReceiptCreate(
            customer_id=self.tenant,
            date=day,
            method="check",
            deposit_to_account_id=self.account(CHECKING),
            class_id=self.classes[klass],
            lines=[
                InvoiceLineCreate(
                    item_id=self.rent_item,
                    description=f"Rent, {klass}",
                    rate=amount,
                    class_id=self.classes[klass],
                )
            ],
        )
        call(create_sales_receipt, self.db, data=data)

    def fee(self, day: date, job: str | None, amount: Decimal, paid: date | None):
        from app.routes.invoices.crud import create_invoice
        from app.routes.payments import create_payment
        from app.schemas.invoices import InvoiceCreate, InvoiceLineCreate
        from app.schemas.payments import PaymentAllocationCreate, PaymentCreate

        job_id = self.jobs[job] if job else None
        data = InvoiceCreate(
            customer_id=self.client,
            date=day,
            job_id=job_id,
            lines=[
                InvoiceLineCreate(
                    item_id=self.fee_item,
                    description=job or "Management services for the quarter",
                    rate=amount,
                    job_id=job_id,
                )
            ],
        )
        invoice = _id(call(create_invoice, self.db, data=data))
        if paid is None:
            return
        data = PaymentCreate(
            customer_id=self.client,
            date=paid,
            amount=amount,
            method="check",
            deposit_to_account_id=self.account(CHECKING),
            allocations=[PaymentAllocationCreate(invoice_id=invoice, amount=amount)],
        )
        call(create_payment, self.db, data=data)

    def pay_vendor(self, p: Paid) -> None:
        from app.routes.bill_payments import create_bill_payment
        from app.routes.bills import create_bill
        from app.schemas.bills import (
            BillCreate,
            BillLineCreate,
            BillPaymentAllocationCreate,
            BillPaymentCreate,
        )

        if p.how == "expense":
            self.expense(p.day, p.paid_from, p.lines, vendor_id=self.vendors[p.vendor])
            return
        vendor_id = self.vendors[p.vendor]
        data = BillCreate(
            vendor_id=vendor_id,
            bill_number=f"{p.vendor.upper()}-{p.day:%m%d}",
            date=p.day,
            lines=[
                BillLineCreate(
                    account_id=self.account(number),
                    class_id=self.classes.get(klass),
                    amount=float(amount),
                )
                for number, klass, amount in p.lines
            ],
        )
        bill = _id(call(create_bill, self.db, data=data))
        data = BillPaymentCreate(
            vendor_id=vendor_id,
            date=p.day,
            amount=p.amount,
            method="credit_card" if p.by_card else "ach",
            pay_from_account_id=self.account(p.paid_from),
            allocations=[BillPaymentAllocationCreate(bill_id=bill, amount=p.amount)],
        )
        call(create_bill_payment, self.db, data=data)

    def expense(self, day: date, paid_from: str, lines, **header) -> None:
        from app.routes.expenses import create_expense
        from app.schemas.expenses import ExpenseCreate, ExpenseLineIn

        data = ExpenseCreate(
            date=day,
            paid_from_account_id=self.account(paid_from),
            lines=[
                ExpenseLineIn(
                    account_id=self.account(number),
                    class_id=self.classes.get(klass),
                    amount=amount,
                    **coding,
                )
                for number, klass, amount, coding in ((*line, {})[:4] for line in lines)
            ],
            **header,
        )
        call(create_expense, self.db, data=data)

    def assets(self) -> None:
        from app.routes.fixed_assets import (
            AssetAcquisition,
            AssetCreate,
            AssetTypeCreate,
            create_asset,
            create_type,
        )
        from app.models.fixed_assets import FixedAssetType

        db = self.db
        vehicles = AssetTypeCreate(
            name="Vehicles",
            asset_account_id=self.account("1600"),
            accumulated_depreciation_account_id=self.account("1510"),
            depreciation_expense_account_id=self.account("6810"),
            effective_life_years=Decimal("5"),
        )
        call(create_type, db, data=vehicles)
        types = {t.name: t.id for t in db.query(FixedAssetType).all()}
        for a in ASSETS:
            before = a.bought < BOOKS_BEGAN
            data = AssetCreate(
                name=a.name,
                asset_type_id=types[a.type_name],
                purchase_date=a.bought,
                purchase_price=a.cost,
                salvage_value=a.salvage,
                acquisition=(
                    AssetAcquisition(
                        method="opening_balance",
                        as_of=BOOKS_BEGAN - timedelta(days=1),
                        accumulated_depreciation=a.taken_before,
                    )
                    if before
                    else AssetAcquisition(
                        method="paid_from", account_id=self.account(CHECKING)
                    )
                ),
            )
            call(create_asset, db, data=data)

    def depreciation(self) -> None:
        from app.routes.fixed_assets import DepreciationRunRequest, depreciation_run

        data = DepreciationRunRequest(run_date=YEAR_END)
        call(depreciation_run, self.db, data=data)

    def year(self) -> None:
        """The year's documents, entered in the order they happened."""
        events: list[tuple[date, int, object]] = []

        def on(day: date, enter) -> None:
            events.append((day, len(events), enter))

        for klass, (amount, months) in RENTS.items():
            for month in months:
                day = date(YEAR, month, 5)
                on(day, lambda k=klass, d=day, a=amount: self.rent(k, d, a))
        for fee in FEES:
            on(fee[0], lambda f=fee: self.fee(*f))
        for paid in VENDOR_PAYMENTS:
            on(paid.day, lambda p=paid: self.pay_vendor(p))
        for day, klass, amount in PROPERTY_TAXES:
            lines = (("6310", klass, amount),)
            on(
                day,
                lambda d=day, ln=lines: self.expense(
                    d, CHECKING, ln, payee="Made-Up County Treasurer"
                ),
            )
        day, job, code, amount = JOB_RECEIPT
        coding = {"job_id": self.jobs[job], "cost_code_id": self.codes[code]}
        on(
            day,
            lambda: self.expense(
                JOB_RECEIPT[0],
                CARD,
                (("5100", None, amount, coding),),
                vendor_id=self.vendors["supply"],
            ),
        )
        for checks in paychecks():
            on(checks[0].payday, lambda c=checks: self.pay_run(c))
        for _day, _order, enter in sorted(events, key=lambda e: e[:2]):
            enter()


def build(db: Session) -> dict:
    """Enter the whole year into ``db``, a new company with the seeded chart
    of accounts and nothing else in it. Each entry commits, as it does in the
    app, so a build that fails leaves books to throw away: the caller builds
    into a new file or database. Returns how much it made."""
    from app.models.transactions import Transaction
    from app.services.settings_service import set_setting

    if db.query(Transaction.id).first() is not None:
        raise ValueError("The sandbox is built only into a new, empty company.")
    db.info["acting_username"] = "sandbox"  # the audit trail's own name for it
    for key, value in COMPANY_SETTINGS.items():
        set_setting(db, key, value)
    set_setting(db, SANDBOX_KEY, SANDBOX_VERSION)
    db.commit()
    books = _Builder(db)
    books.lists()
    books.people_and_benefits()
    books.opening()
    books.assets()
    books.year()
    books.depreciation()
    made = {
        "employees": len(PEOPLE),
        "pay_runs": len(paychecks()),
        "vendors": len(VENDORS),
        "transactions": db.query(Transaction).count(),
    }
    logger.info("Built the developer sandbox: %s", made)
    return made


def is_sandbox(db: Session) -> bool:
    """Whether these books say they are a developer sandbox."""
    from app.services.settings_service import get_setting_raw

    return bool(get_setting_raw(db, SANDBOX_KEY))
