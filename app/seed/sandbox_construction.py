"""The construction developer sandbox: a made-up contractor's books for the
second half of 2026, for someone writing a program that works with a
construction company in SlowBooks Pro (#1897, beside #1792's sandbox).

Two jobs, small enough to follow by hand. The library addition is a lump sum
with a schedule of values, retainage, two pay applications (one approved and
invoiced, one still a draft), an approved and a pending change order, a
subcontract and a purchase order each billed in part, a lien waiver received,
and a week of prevailing-wage time on a processed pay run. The clinic remodel
is cost-plus. An estimate for a third owner is not accepted yet. What each
figure should come to is worked out beside it in
app/seed/sandbox_construction_answers.py.

Built as app/seed/sandbox_books.py is: the plan says what happened and holds
no figure the app works out, and build() enters it through the app's own API
functions, one call per form a person would fill in. Every date is written
down and nothing here reads the clock or a random number. Every name, address
and number is made up; no tax ID or Social Security number here is one that
is ever issued.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.seed.sandbox_books import SANDBOX_KEY, ZERO, _id, call, cents

logger = logging.getLogger(__name__)

YEAR = 2026
BOOKS_BEGAN = date(YEAR, 7, 1)
YEAR_END = date(YEAR, 12, 31)

COMPANY_SETTINGS = {
    "company_address1": "2 Sandbox Way",
    "company_city": "Anytown",
    "company_state": "IL",
    "company_zip": "60000",
    "company_phone": "555-0100",
    "company_tax_id": "00-0000002",
    "entity_type": "s_corp",
}

# The mark's value in a construction sandbox's own settings: the reset reads
# it to know which books to build again.
SANDBOX_VERSION = "construction-2026.1"

CHECKING, CARD = "1000", "2100"
OWNER_PUT_IN = Decimal("150000.00")
TERMS, TERMS_DAYS = "Net 30", 30

# ---------------------------------------------------------------------------
# Owners, and the vendors a subcontractor compliance program reads
# ---------------------------------------------------------------------------

LIBRARY_OWNER = "Made-Up Library District"
CLINIC_OWNER = "Example Clinic Partners"
STOREFRONT_OWNER = "Placeholder Storefront Owner"
OWNERS = (LIBRARY_OWNER, CLINIC_OWNER, STOREFRONT_OWNER)


@dataclass(frozen=True)
class Supplier:
    key: str
    name: str
    tax_id: str | None
    case: str
    sub: bool = False
    w9: bool = False
    license_number: str | None = None
    insurer: str | None = None
    policy: str | None = None
    # the day the certificate of insurance on file runs out
    insured_until: date | None = None


VENDORS = (
    Supplier(
        "concrete",
        "Current Papers Concrete",
        "00-0000021",
        "A subcontractor with a W-9 on file and a certificate of insurance "
        "good past the end of the year.",
        sub=True,
        w9=True,
        license_number="MADE-UP-0021",
        insurer="Placeholder Mutual Insurance",
        policy="SANDBOX-0021",
        insured_until=date(YEAR + 1, 6, 30),
    ),
    Supplier(
        "electric",
        "Lapsed Certificate Electric",
        "00-0000022",
        "A subcontractor with a W-9 on file whose certificate of insurance "
        "ran out on August 31, before its bill of November 10.",
        sub=True,
        w9=True,
        license_number="MADE-UP-0022",
        insurer="Placeholder Mutual Insurance",
        policy="SANDBOX-0022",
        insured_until=date(YEAR, 8, 31),
    ),
    Supplier(
        "lumber",
        "Placeholder Lumber Supply",
        None,
        "A supplier, not a subcontractor: a purchase order billed in part.",
    ),
)

# ---------------------------------------------------------------------------
# Cost codes, from the standard list a construction company starts with
# ---------------------------------------------------------------------------

GENERAL, CONCRETE, CARPENTRY, ELECTRICAL = "01", "03", "06", "26"
COST_CODES = (GENERAL, CONCRETE, CARPENTRY, ELECTRICAL)

# ---------------------------------------------------------------------------
# The library addition: lump sum, retainage, prevailing wage
# ---------------------------------------------------------------------------

LIBRARY = "Library addition"
LIBRARY_NUMBER = "LIB-26"
LIBRARY_STARTED = date(YEAR, 8, 3)
LIBRARY_SUM = Decimal("240000.00")
RETAINAGE_PCT = Decimal("10")
CHANGE_MARKUP_PCT = Decimal("10")

# (description, kind, cost code, scheduled value)
SCHEDULE = (
    ("General conditions", "general_conditions", GENERAL, Decimal("24000.00")),
    ("Sitework and concrete", "work", CONCRETE, Decimal("60000.00")),
    ("Framing and carpentry", "work", CARPENTRY, Decimal("96000.00")),
    ("Electrical", "work", ELECTRICAL, Decimal("60000.00")),
)

# the cost budget, by cost code
BUDGET = {
    GENERAL: Decimal("18000.00"),
    CONCRETE: Decimal("42000.00"),
    CARPENTRY: Decimal("70000.00"),
    ELECTRICAL: Decimal("45000.00"),
}


@dataclass(frozen=True)
class Change:
    """An owner change order: its lines are (description, cost type, cost
    code, quantity, unit cost), each marked up CHANGE_MARKUP_PCT."""

    title: str
    day: date
    lines: tuple[tuple[str, str, str, Decimal, Decimal], ...]
    # the day the owner approved it; None leaves it pending
    approved: date | None

    @property
    def cost(self) -> Decimal:
        return sum((cents(q * unit) for _d, _t, _c, q, unit in self.lines), ZERO)

    @property
    def price(self) -> Decimal:
        return sum(
            (
                cents(cents(q * unit) * (100 + CHANGE_MARKUP_PCT) / 100)
                for _d, _t, _c, q, unit in self.lines
            ),
            ZERO,
        )


CHANGES = (
    Change(
        "Added reading-room outlets",
        date(YEAR, 10, 1),
        (
            (
                "Outlets and wire",
                "material",
                ELECTRICAL,
                Decimal("1"),
                Decimal("3000.00"),
            ),
            ("Electrician hours", "labor", ELECTRICAL, Decimal("40"), Decimal("50.00")),
        ),
        approved=date(YEAR, 10, 5),
    ),
    Change(
        "Upgraded entry doors",
        date(YEAR, 11, 20),
        (("Door set", "material", CARPENTRY, Decimal("1"), Decimal("4000.00")),),
        approved=None,
    ),
)


@dataclass(frozen=True)
class Application:
    """An owner pay application: `this_period` is the work completed this
    period on each line of SCHEDULE, in its order, and `change` the amount
    billed on the approved change order's line."""

    day: date
    this_period: tuple[Decimal, ...]
    change: Decimal
    approved: bool

    @property
    def completed(self) -> Decimal:
        return sum(self.this_period, self.change)


APPLICATIONS = (
    Application(
        date(YEAR, 9, 30),
        (
            Decimal("8000.00"),
            Decimal("45000.00"),
            Decimal("20000.00"),
            ZERO,
        ),
        ZERO,
        approved=True,
    ),
    Application(
        date(YEAR, 12, 15),
        (
            Decimal("8000.00"),
            Decimal("15000.00"),
            Decimal("50000.00"),
            Decimal("20000.00"),
        ),
        Decimal("5500.00"),
        approved=False,
    ),
)
# the owner's one payment on the first application's invoice, which leaves
# part of it open at the year's end
OWNER_PAID = (date(YEAR, 10, 30), Decimal("40000.00"))


@dataclass(frozen=True)
class Commitment:
    """A subcontract or a purchase order on the library addition, and the
    one bill entered against it: `billed` is this period's amount for each
    line, in order."""

    vendor: str
    kind: str  # "subcontract" or "po"
    day: date
    cost_code: str
    cost_type: str
    # (description, quantity, rate)
    lines: tuple[tuple[str, Decimal, Decimal], ...]
    billed_on: date
    billed: tuple[Decimal, ...]
    retainage_pct: Decimal = ZERO
    # the day the bill was paid, less the retainage held; None leaves it open
    paid: date | None = None

    @property
    def total(self) -> Decimal:
        return sum((cents(q * rate) for _d, q, rate in self.lines), ZERO)

    @property
    def billed_total(self) -> Decimal:
        return sum(self.billed, ZERO)

    @property
    def retainage_held(self) -> Decimal:
        return cents(self.billed_total * self.retainage_pct / 100)


SUBCONTRACT = Commitment(
    "concrete",
    "subcontract",
    date(YEAR, 8, 17),
    CONCRETE,
    "subcontract",
    (("Footings, slab and flatwork", Decimal("1"), Decimal("40000.00")),),
    billed_on=date(YEAR, 9, 25),
    billed=(Decimal("30000.00"),),
    retainage_pct=Decimal("10"),
    paid=date(YEAR, 10, 10),
)
PURCHASE_ORDER = Commitment(
    "lumber",
    "po",
    date(YEAR, 8, 24),
    CARPENTRY,
    "material",
    (
        ("Framing lumber", Decimal("400"), Decimal("60.00")),
        ("Sheathing", Decimal("200"), Decimal("30.00")),
    ),
    billed_on=date(YEAR, 10, 15),
    billed=(Decimal("18000.00"), ZERO),
)
COMMITMENTS = (SUBCONTRACT, PURCHASE_ORDER)

# The waiver the concrete subcontractor gave for its first payment:
# (kind, amount, through, received, signed by)
WAIVER = (
    "conditional_progress",
    SUBCONTRACT.billed_total - SUBCONTRACT.retainage_held,
    date(YEAR, 9, 30),
    date(YEAR, 10, 8),
    "Pat Placeholder",
)

# A bill with no commitment behind it, from the subcontractor whose
# certificate has lapsed: (vendor, day, cost code, cost type, amount)
LAPSED_BILL = (
    "electric",
    date(YEAR, 11, 10),
    ELECTRICAL,
    "subcontract",
    Decimal("12000.00"),
)

# ---------------------------------------------------------------------------
# The clinic remodel: cost-plus
# ---------------------------------------------------------------------------

CLINIC = "Clinic remodel"
CLINIC_NUMBER = "CLN-26"
CLINIC_STARTED = date(YEAR, 10, 1)
CLINIC_FEE_PCT = Decimal("10")
# materials on a bill, paid: (vendor, day, cost code, cost type, amount, paid)
CLINIC_BILL = (
    "lumber",
    date(YEAR, 11, 5),
    CARPENTRY,
    "material",
    Decimal("6400.00"),
    date(YEAR, 11, 20),
)
# a card receipt coded to the job: (day, cost code, cost type, amount)
CLINIC_RECEIPT = (date(YEAR, 11, 12), GENERAL, "other", Decimal("350.00"))
# the owner is billed the costs so far (CLINIC_BILLED_COSTS, below the time)
# and the fee on them, and pays: (invoice date, day it was paid)
CLINIC_INVOICED = (date(YEAR, 11, 30), date(YEAR, 12, 15))

# ---------------------------------------------------------------------------
# The estimate nobody has accepted
# ---------------------------------------------------------------------------

ESTIMATE_DAY = date(YEAR, 12, 10)
# (description, cost code, cost type, quantity, unit cost, markup percent)
ESTIMATE_LINES = (
    (
        "Demising wall framing",
        CARPENTRY,
        "material",
        Decimal("1"),
        Decimal("9000.00"),
        Decimal("20"),
    ),
    (
        "Lighting and power",
        ELECTRICAL,
        "subcontract",
        Decimal("1"),
        Decimal("14000.00"),
        Decimal("15"),
    ),
)

# ---------------------------------------------------------------------------
# Prevailing-wage time, and the pay run it was paid on
# ---------------------------------------------------------------------------

DETERMINATION = "Made-Up County Wage Determination 2026"
# classification: (hourly wage, fringe benefits an hour, paid as cash)
WAGES = {
    "Carpenter": (Decimal("45.00"), Decimal("15.00")),
    "Laborer": (Decimal("36.00"), Decimal("12.00")),
}
PROJECT_NUMBER = "MADE-UP-LIB-01"
# the Saturday that ends the job's first certified payroll week
FIRST_WEEK_ENDING = date(YEAR, 10, 3)
WEEK_ENDING = date(YEAR, 10, 10)
NEXT_WEEK_ENDING = date(YEAR, 10, 17)
PAY_PERIOD = (date(YEAR, 10, 4), date(YEAR, 10, 17), date(YEAR, 10, 23))
OVERTIME_AT = Decimal("1.5")


@dataclass(frozen=True)
class Person:
    key: str
    first_name: str
    last_name: str
    ssn_last_four: str
    pay_rate: Decimal
    classification: str
    case: str

    @property
    def name(self) -> str:
        return f"{self.first_name} {self.last_name}"

    @property
    def listed(self) -> str:
        """As a certified payroll report names an employee."""
        return f"{self.last_name}, {self.first_name}"


PEOPLE = (
    Person(
        "carpenter",
        "Carla",
        "Carpenter",
        "0011",
        Decimal("32.00"),
        "Carpenter",
        "Four days on the prevailing-wage job and one on the other job in "
        "the first week, one more day on the prevailing-wage job in the "
        "second: paid the determination's wage and fringes for the first "
        "kind of hours and the employee's own rate for the other.",
    ),
    Person(
        "laborer",
        "Lars",
        "Laborer",
        "0012",
        Decimal("24.00"),
        "Laborer",
        "Five days on the prevailing-wage job with two hours of overtime: "
        "overtime at one and a half times the determination's wage, fringes "
        "at straight time for every hour.",
    ),
)


@dataclass(frozen=True)
class Hours:
    person: str
    day: date
    job: str
    regular: Decimal
    overtime: Decimal = ZERO

    @property
    def prevailing(self) -> bool:
        return self.job == LIBRARY


def _hours() -> tuple[Hours, ...]:
    eight = Decimal("8")
    out = [
        Hours("carpenter", date(YEAR, 10, day), LIBRARY, eight) for day in (5, 6, 7, 8)
    ]
    out.append(Hours("carpenter", date(YEAR, 10, 9), CLINIC, eight))
    out.append(Hours("carpenter", date(YEAR, 10, 12), LIBRARY, eight))
    for day in (5, 6, 7, 8, 9):
        overtime = Decimal("2") if day == 7 else ZERO
        out.append(Hours("laborer", date(YEAR, 10, day), LIBRARY, eight, overtime))
    return tuple(sorted(out, key=lambda h: (h.day, h.person)))


TIME = _hours()


def labor_cost(job: str) -> Decimal:
    """What the hours on a job cost it: each employee's own hourly rate,
    overtime at one and a half times it. The job is charged this, whatever
    wage a determination had the pay run pay."""
    rate = {p.key: p.pay_rate for p in PEOPLE}
    return sum(
        (
            cents((h.regular + h.overtime * OVERTIME_AT) * rate[h.person])
            for h in TIME
            if h.job == job
        ),
        ZERO,
    )


CLINIC_BILLED_COSTS = CLINIC_BILL[4] + CLINIC_RECEIPT[3] + labor_cost(CLINIC)


# ---------------------------------------------------------------------------
# Building it, through the app's own API functions
# ---------------------------------------------------------------------------


class _Builder:
    def __init__(self, db: Session):
        self.db = db
        self.owners: dict[str, int] = {}
        self.vendors: dict[str, int] = {}
        self.people: dict[str, int] = {}
        self.jobs: dict[str, int] = {}
        self.codes: dict[str, int] = {}
        self.classes: dict[str, int] = {}
        self.commitments: dict[str, int] = {}
        self.bills: dict[str, int] = {}
        self.schedule: list[int] = []
        self.entries: list[int] = []

    def account(self, number: str) -> int:
        from app.models.accounts import Account

        return (
            self.db.query(Account.id).filter(Account.account_number == number).scalar()
        )

    # -- the lists -------------------------------------------------------

    def lists(self) -> None:
        from app.models.cost_codes import CostCode
        from app.routes.customers import create_customer
        from app.routes.items import create_item
        from app.routes.vendors import create_vendor
        from app.schemas.contacts import CustomerCreate, VendorCreate
        from app.schemas.items import ItemCreate

        db = self.db
        for code in COST_CODES:
            found = db.query(CostCode.id).filter(CostCode.code == code).scalar()
            if found is None:
                raise ValueError(f"The standard cost codes have no {code}.")
            self.codes[code] = found
        for n, name in enumerate(OWNERS, 1):
            data = CustomerCreate(
                name=name,
                bill_address1=f"{n} Made-Up Avenue",
                bill_city="Anytown",
                bill_state="IL",
                bill_zip="60000",
                terms=TERMS,
                is_taxable=False,
            )
            self.owners[name] = _id(call(create_customer, db, data=data))
        for n, v in enumerate(VENDORS, 1):
            data = VendorCreate(
                name=v.name,
                address1=f"{n} Placeholder Street",
                city="Anytown",
                state="IL",
                zip="60000",
                phone="555-0100",
                tax_id=v.tax_id,
                is_1099_vendor=v.sub,
                vendor_1099_type="NEC" if v.sub else None,
                w9_on_file=v.w9,
                vendor_type="sub" if v.sub else None,
                license_number=v.license_number,
                coi_carrier=v.insurer,
                coi_policy_number=v.policy,
                coi_expires=v.insured_until,
            )
            self.vendors[v.key] = _id(call(create_vendor, db, data=data, force=True))
        self.cost_item, self.fee_item = (
            _id(
                call(
                    create_item,
                    db,
                    data=ItemCreate(
                        name=name,
                        item_type="service",
                        income_account_id=self.account("4050"),
                        is_taxable=False,
                    ),
                )
            )
            for name in ("Job costs billed at cost", "Contractor's fee")
        )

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

    # -- the jobs and their contracts ------------------------------------

    def contracts(self) -> None:
        from app.routes.jobs import (
            create_job,
            save_job_budgets,
            save_sov,
            set_contract,
        )
        from app.schemas.job_costing import JobBudgetRow, JobBudgetSave
        from app.schemas.jobs import ContractTerms, JobCreate, SovLineIn, SovSave

        db = self.db
        jobs = (
            (LIBRARY, LIBRARY_NUMBER, LIBRARY_OWNER, LIBRARY_STARTED),
            (CLINIC, CLINIC_NUMBER, CLINIC_OWNER, CLINIC_STARTED),
        )
        for name, number, owner, started in jobs:
            data = JobCreate(
                customer_id=self.owners[owner],
                name=name,
                job_number=number,
                start_date=started,
                site_address="3 Made-Up Avenue, Anytown, IL 60000",
                is_taxable=False,
                exempt_certificate_number="MADE-UP-EXEMPT",
                exempt_certificate_state="IL",
                exempt_certificate_kind="other",
            )
            self.jobs[name] = _id(call(create_job, db, data=data))
        library, clinic = self.jobs[LIBRARY], self.jobs[CLINIC]
        terms = ContractTerms(
            contract_type="lump_sum",
            contract_amount=LIBRARY_SUM,
            retainage_pct=RETAINAGE_PCT,
            co_markup_pct=CHANGE_MARKUP_PCT,
            contract_date=LIBRARY_STARTED,
        )
        call(set_contract, db, job_id=library, data=terms)
        lines = SovSave(
            lines=[
                SovLineIn(
                    description=description,
                    kind=kind,
                    cost_code_id=self.codes[code],
                    scheduled_value=value,
                    is_taxable=False,
                )
                for description, kind, code, value in SCHEDULE
            ]
        )
        call(save_sov, db, job_id=library, data=lines)
        budget = JobBudgetSave(
            rows=[
                JobBudgetRow(cost_code_id=self.codes[code], amount=amount)
                for code, amount in BUDGET.items()
            ]
        )
        call(save_job_budgets, db, job_id=library, data=budget)
        terms = ContractTerms(
            contract_type="cost_plus",
            fee_pct=CLINIC_FEE_PCT,
            contract_date=CLINIC_STARTED,
        )
        call(set_contract, db, job_id=clinic, data=terms)

    def schedule_lines(self) -> list:
        from app.routes.jobs import get_contract

        return call(get_contract, self.db, job_id=self.jobs[LIBRARY]).sov

    # -- commitments, bills and what was paid on them ---------------------

    def commit(self, c: Commitment) -> None:
        from app.routes.purchase_orders import create_po
        from app.schemas.purchase_orders import POCreate, POLineCreate

        library = self.jobs[LIBRARY]
        data = POCreate(
            vendor_id=self.vendors[c.vendor],
            date=c.day,
            job_id=library,
            commitment_type=c.kind,
            retainage_pct=c.retainage_pct or None,
            lines=[
                POLineCreate(
                    description=description,
                    quantity=float(quantity),
                    rate=float(rate),
                    job_id=library,
                    cost_code_id=self.codes[c.cost_code],
                    cost_type=c.cost_type,
                    line_order=n,
                )
                for n, (description, quantity, rate) in enumerate(c.lines)
            ],
        )
        self.commitments[c.vendor] = _id(call(create_po, self.db, data=data))

    def bill_commitment(self, c: Commitment) -> None:
        from app.routes.purchase_orders import convert_to_bill, get_po
        from app.schemas.purchase_orders import POConvertLineAccount, POConvertToBill

        po_id = self.commitments[c.vendor]
        lines = call(get_po, self.db, po_id=po_id).lines
        account = self.account("5300" if c.kind == "subcontract" else "5100")
        data = POConvertToBill(
            date=c.billed_on,
            lines=[
                POConvertLineAccount(line_id=line.id, account_id=account, amount=amount)
                for line, amount in zip(lines, c.billed)
                if amount
            ],
        )
        made = call(convert_to_bill, self.db, po_id=po_id, data=data)
        self.bills[c.vendor] = made["bill_id"] if isinstance(made, dict) else made.id

    def pay_bill(self, vendor: str, bill: int, day: date, amount: Decimal) -> None:
        from app.routes.bill_payments import create_bill_payment
        from app.schemas.bills import BillPaymentAllocationCreate, BillPaymentCreate

        data = BillPaymentCreate(
            vendor_id=self.vendors[vendor],
            date=day,
            amount=amount,
            method="ach",
            pay_from_account_id=self.account(CHECKING),
            allocations=[BillPaymentAllocationCreate(bill_id=bill, amount=amount)],
        )
        call(create_bill_payment, self.db, data=data)

    def bill(self, vendor, day, job, code, cost_type, amount) -> int:
        from app.routes.bills import create_bill
        from app.schemas.bills import BillCreate, BillLineCreate

        accounts = {"material": "5100", "subcontract": "5300", "other": "5500"}
        data = BillCreate(
            vendor_id=self.vendors[vendor],
            bill_number=f"{vendor.upper()}-{day:%m%d}",
            date=day,
            job_id=self.jobs[job],
            lines=[
                BillLineCreate(
                    account_id=self.account(accounts[cost_type]),
                    job_id=self.jobs[job],
                    cost_code_id=self.codes[code],
                    cost_type=cost_type,
                    amount=float(amount),
                )
            ],
        )
        return _id(call(create_bill, self.db, data=data))

    def waiver(self) -> None:
        from app.routes.incoming_lien_waivers import create_incoming_lien_waiver
        from app.schemas.lien_waivers import IncomingLienWaiverCreate

        kind, amount, through, received, signed_by = WAIVER
        data = IncomingLienWaiverCreate(
            vendor_id=self.vendors[SUBCONTRACT.vendor],
            bill_id=self.bills[SUBCONTRACT.vendor],
            waiver_type=kind,
            amount=amount,
            through_date=through,
            received_date=received,
            signed_by=signed_by,
        )
        call(create_incoming_lien_waiver, self.db, data=data)

    def receipt(self) -> None:
        from app.routes.expenses import create_expense
        from app.schemas.expenses import ExpenseCreate, ExpenseLineIn

        day, code, cost_type, amount = CLINIC_RECEIPT
        data = ExpenseCreate(
            date=day,
            paid_from_account_id=self.account(CARD),
            vendor_id=self.vendors["lumber"],
            lines=[
                ExpenseLineIn(
                    account_id=self.account("5500"),
                    amount=amount,
                    job_id=self.jobs[CLINIC],
                    cost_code_id=self.codes[code],
                    cost_type=cost_type,
                )
            ],
        )
        call(create_expense, self.db, data=data)

    # -- change orders and billing the owner ------------------------------

    def change(self, c: Change) -> None:
        from app.routes.change_orders import (
            approve_change_order,
            create_change_order,
            submit_change_order,
        )
        from app.schemas.change_orders import (
            ApproveIn,
            ChangeOrderCreate,
            ChangeOrderLineIn,
            SubmitIn,
        )

        data = ChangeOrderCreate(
            job_id=self.jobs[LIBRARY],
            kind="owner",
            title=c.title,
            date=c.day,
            funding="contract",
            markup_pct=CHANGE_MARKUP_PCT,
            lines=[
                ChangeOrderLineIn(
                    description=description,
                    cost_type=cost_type,
                    cost_code_id=self.codes[code],
                    quantity=quantity,
                    unit_cost=unit_cost,
                )
                for description, cost_type, code, quantity, unit_cost in c.lines
            ],
        )
        made = _id(call(create_change_order, self.db, data=data))
        sent = SubmitIn(sent_to=LIBRARY_OWNER, sent_on=c.day)
        call(submit_change_order, self.db, co_id=made, data=sent)
        if c.approved:
            approved = ApproveIn(approved_on=c.approved)
            call(approve_change_order, self.db, co_id=made, data=approved)

    def apply_for_payment(self, a: Application) -> None:
        from app.routes.pay_applications import (
            approve_pay_application,
            create_pay_application,
            update_pay_application,
        )
        from app.schemas.pay_applications import (
            PayApplicationCreate,
            PayApplicationLineIn,
            PayApplicationUpdate,
        )

        data = PayApplicationCreate(
            job_id=self.jobs[LIBRARY], date=a.day, period_to=a.day
        )
        made = _id(call(create_pay_application, self.db, data=data))
        amounts = [*a.this_period, a.change]
        lines = self.schedule_lines()
        data = PayApplicationUpdate(
            lines=[
                PayApplicationLineIn(sov_line_id=line.id, this_period=amount)
                for line, amount in zip(lines, amounts)
            ]
        )
        call(update_pay_application, self.db, app_id=made, data=data)
        if a.approved:
            self.invoice = call(
                approve_pay_application, self.db, app_id=made
            ).invoice_id

    def receive(self, customer: str, invoice: int, day: date, amount: Decimal):
        from app.routes.payments import create_payment
        from app.schemas.payments import PaymentAllocationCreate, PaymentCreate

        data = PaymentCreate(
            customer_id=self.owners[customer],
            date=day,
            amount=amount,
            method="check",
            deposit_to_account_id=self.account(CHECKING),
            allocations=[PaymentAllocationCreate(invoice_id=invoice, amount=amount)],
        )
        call(create_payment, self.db, data=data)

    def bill_clinic(self) -> None:
        from app.routes.invoices.crud import create_invoice
        from app.schemas.invoices import InvoiceCreate, InvoiceLineCreate

        day, paid = CLINIC_INVOICED
        clinic = self.jobs[CLINIC]
        fee = cents(CLINIC_BILLED_COSTS * CLINIC_FEE_PCT / 100)
        data = InvoiceCreate(
            customer_id=self.owners[CLINIC_OWNER],
            date=day,
            job_id=clinic,
            lines=[
                InvoiceLineCreate(
                    item_id=item, description=words, rate=amount, job_id=clinic
                )
                for item, words, amount in (
                    (self.cost_item, "Costs through November", CLINIC_BILLED_COSTS),
                    (self.fee_item, "Fee on those costs", fee),
                )
            ],
        )
        invoice = _id(call(create_invoice, self.db, data=data))
        self.receive(CLINIC_OWNER, invoice, paid, CLINIC_BILLED_COSTS + fee)

    def estimate(self) -> None:
        from app.routes.estimates import create_estimate
        from app.schemas.estimates import EstimateCreate, EstimateLineCreate

        data = EstimateCreate(
            customer_id=self.owners[STOREFRONT_OWNER],
            date=ESTIMATE_DAY,
            notes="Storefront build-out",
            tax_exempt=True,
            lines=[
                EstimateLineCreate(
                    description=description,
                    quantity=quantity,
                    unit_cost=unit_cost,
                    markup_pct=markup,
                    cost_code_id=self.codes[code],
                    cost_type=cost_type,
                    line_order=n,
                )
                for n, (
                    description,
                    code,
                    cost_type,
                    quantity,
                    unit_cost,
                    markup,
                ) in enumerate(ESTIMATE_LINES)
            ],
        )
        call(create_estimate, self.db, data=data)

    # -- prevailing wage, time and the pay run ----------------------------

    def determination(self) -> None:
        from app.routes.certified_payroll import CertifiedJobIn, save_job
        from app.routes.union_payroll import (
            create_classification,
            create_fund,
            create_local,
            create_sheet,
            save_grid,
        )
        from app.schemas.union_payroll import (
            FundCellIn,
            SheetGridIn,
            UnionClassificationCreate,
            UnionFundCreate,
            UnionLocalCreate,
            UnionSheetCreate,
            WageRowIn,
        )
        from app.services.settings_service import set_setting

        db = self.db
        set_setting(db, "feature_union_payroll", "true")
        db.commit()
        data = UnionLocalCreate(name=DETERMINATION, kind="prevailing_wage")
        local = _id(call(create_local, db, data=data))
        for n, name in enumerate(WAGES, 1):
            data = UnionClassificationCreate(name=name, sort_order=10 * n)
            made = call(create_classification, db, local_id=local, data=data)
            self.classes[name] = _id(made)
        data = UnionFundCreate(
            name="Fringe benefits", paid_by="employer", basis="hours_worked"
        )
        fund = _id(call(create_fund, db, local_id=local, data=data))
        data = UnionSheetCreate(label="Determination 2026", effective_from=BOOKS_BEGAN)
        sheet = _id(call(create_sheet, db, local_id=local, data=data))
        grid = SheetGridIn(
            wages=[
                WageRowIn(
                    classification_id=self.classes[name], method="amount", value=wage
                )
                for name, (wage, _fringe) in WAGES.items()
            ],
            cells=[
                FundCellIn(
                    fund_id=fund, classification_id=self.classes[name], rate=fringe
                )
                for name, (_wage, fringe) in WAGES.items()
            ],
        )
        call(save_grid, db, sheet_id=sheet, data=grid)
        data = CertifiedJobIn(
            first_week_ending=FIRST_WEEK_ENDING,
            determination_local_id=local,
            project_name=LIBRARY,
            project_number=PROJECT_NUMBER,
            project_location="3 Made-Up Avenue, Anytown, IL 60000",
            awarding_party=LIBRARY_OWNER,
            role="prime",
            signer_name="Sam Sandbox",
            signer_title="Payroll officer",
        )
        call(save_job, db, job_id=self.jobs[LIBRARY], data=data)

    def employees(self) -> None:
        from app.routes.employees import create_employee
        from app.schemas.payroll import EmployeeCreate

        for n, p in enumerate(PEOPLE, 1):
            data = EmployeeCreate(
                first_name=p.first_name,
                last_name=p.last_name,
                ssn_last_four=p.ssn_last_four,
                pay_type="hourly",
                pay_rate=float(p.pay_rate),
                pay_frequency="biweekly",
                address1=f"{n} Example Avenue",
                city="Anytown",
                state="IL",
                zip="60000",
                work_state="IL",
                residence_state="IL",
                hire_date=BOOKS_BEGAN,
            )
            self.people[p.key] = _id(call(create_employee, self.db, data=data))

    def time(self, h: Hours) -> None:
        from app.routes.time_entries import (
            approve_time_entry,
            create_time_entry,
            submit_time_entry,
        )
        from app.schemas.time_entries import TimeEntryApprove, TimeEntryCreate

        person = next(p for p in PEOPLE if p.key == h.person)
        data = TimeEntryCreate(
            employee_id=self.people[h.person],
            date=h.day,
            job_id=self.jobs[h.job],
            cost_code_id=self.codes[CARPENTRY if h.person == "carpenter" else GENERAL],
            hours_regular=float(h.regular),
            hours_overtime=float(h.overtime),
            union_classification_id=(
                self.classes[person.classification] if h.prevailing else None
            ),
        )
        made = _id(call(create_time_entry, self.db, data=data))
        call(submit_time_entry, self.db, entry_id=made)
        call(approve_time_entry, self.db, entry_id=made, data=TimeEntryApprove())
        self.entries.append(made)

    def pay_run(self) -> None:
        from app.routes.job_costing import setup_offset_accounts
        from app.routes.payroll.runs import create_pay_run, process_pay_run
        from app.routes.time_entries import PostToJobRequest, post_entries_to_job
        from app.schemas.payroll import PayRunCreate, PayStubInput

        start, end, payday = PAY_PERIOD
        data = PayRunCreate(
            period_start=start,
            period_end=end,
            pay_date=payday,
            stubs=[
                PayStubInput(employee_id=self.people[p.key], use_time_entries=True)
                for p in PEOPLE
            ],
        )
        run = call(create_pay_run, self.db, data=data)
        call(process_pay_run, self.db, run_id=run.id)
        # each day's hours become the job's labor cost, against the offset
        # accounts Settings -> Cost Types makes
        call(setup_offset_accounts, self.db)
        posted = call(
            post_entries_to_job, self.db, data=PostToJobRequest(ids=self.entries)
        )
        if posted["posted"] != len(self.entries):
            raise ValueError(f"Not every time entry posted to its job: {posted}")

    # -- the half year ----------------------------------------------------

    def half_year(self) -> None:
        """The documents, entered in the order they happened."""
        events: list[tuple[date, int, object]] = []

        def on(day: date, enter) -> None:
            events.append((day, len(events), enter))

        for c in COMMITMENTS:
            on(c.day, lambda c=c: self.commit(c))
            on(c.billed_on, lambda c=c: self.bill_commitment(c))
            if c.paid:
                on(
                    c.paid,
                    lambda c=c: self.pay_bill(
                        c.vendor,
                        self.bills[c.vendor],
                        c.paid,
                        c.billed_total - c.retainage_held,
                    ),
                )
        on(WAIVER[3], self.waiver)
        for a in APPLICATIONS:
            on(a.day, lambda a=a: self.apply_for_payment(a))
        on(
            OWNER_PAID[0],
            lambda: self.receive(LIBRARY_OWNER, self.invoice, *OWNER_PAID),
        )
        for c in CHANGES:
            on(c.approved or c.day, lambda c=c: self.change(c))
        for h in TIME:
            on(h.day, lambda h=h: self.time(h))
        on(PAY_PERIOD[2], self.pay_run)
        on(
            LAPSED_BILL[1],
            lambda: self.bill(*LAPSED_BILL[:2], LIBRARY, *LAPSED_BILL[2:]),
        )
        vendor, day, code, cost_type, amount, paid = CLINIC_BILL

        def clinic_bill():
            self.bills["clinic"] = self.bill(
                vendor, day, CLINIC, code, cost_type, amount
            )

        on(day, clinic_bill)
        on(paid, lambda: self.pay_bill(vendor, self.bills["clinic"], paid, amount))
        on(CLINIC_RECEIPT[0], self.receipt)
        on(CLINIC_INVOICED[0], self.bill_clinic)
        on(ESTIMATE_DAY, self.estimate)
        for _day, _order, enter in sorted(events, key=lambda e: e[:2]):
            enter()


def build(db: Session) -> dict:
    """Enter the construction sandbox into ``db``, a new company with the
    seeded chart of accounts and nothing else in it; it is made a
    Construction company here, as Settings would make it. Each entry commits,
    as it does in the app, so a build that fails leaves books to throw away:
    the caller builds into a new file or database. Returns how much it made."""
    from app.models.transactions import Transaction
    from app.services import company_type
    from app.services.settings_service import set_setting

    if db.query(Transaction.id).first() is not None:
        raise ValueError("The sandbox is built only into a new, empty company.")
    db.info["acting_username"] = "sandbox"  # the audit trail's own name for it
    for key, value in COMPANY_SETTINGS.items():
        set_setting(db, key, value)
    set_setting(db, SANDBOX_KEY, SANDBOX_VERSION)
    company_type.give(db, "construction")
    db.commit()
    books = _Builder(db)
    books.lists()
    books.opening()
    books.contracts()
    books.determination()
    books.employees()
    books.half_year()
    made = {
        "jobs": len(books.jobs),
        "employees": len(PEOPLE),
        "pay_runs": 1,
        "vendors": len(VENDORS),
        "transactions": db.query(Transaction).count(),
    }
    logger.info("Built the construction developer sandbox: %s", made)
    return made
