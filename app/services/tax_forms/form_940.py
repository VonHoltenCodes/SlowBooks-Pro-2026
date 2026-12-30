# ============================================================================
# Form 940 — Employer's Annual Federal Unemployment (FUTA) Tax Return
# ----------------------------------------------------------------------------
# Aggregates a full calendar year of PROCESSED pay stubs into the FUTA wage
# and tax totals reported on IRS Form 940. FUTA wages are capped at the first
# $7,000 paid to each employee for the year.
#
# Credit reduction (Form 940 line 11 / Schedule A): an employer who paid
# state unemployment tax to a state that has not repaid its federal UI loans
# loses part of the 5.4% credit, so owes extra FUTA on the FUTA taxable
# wages paid in that state. The states and rates are published each year on
# Schedule A (Form 940); the company's state (Settings → company_state, else
# the EMPLOYER_STATE setting) decides whether it applies.
# ============================================================================

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import joinedload, selectinload

from app.models.earnings_types import EarningsType
from app.models.payroll import PayRun, PayStub, PayRunStatus
from app.services.accounting import _q
from app.services.earnings_types import lines_of, non_cash_total
from app.services.payroll_service import (
    FUTA_EFFECTIVE_RATE,
    FUTA_WAGE_BASE,
    stub_taxable_wages,
)
from app.services.pdf_service import _jinja_env, render_pdf

# Credit reduction rates by return year and state, from Schedule A (Form 940).
# 2025: "Credit reduction states for 2025. The credit reduction rate for
# California is 0.012 (1.2%). The credit reduction rate for the U.S. Virgin
# Islands is 0.045 (4.5%)." — Schedule A (Form 940) for 2025, Cat. No.
# 16997C, created 11/12/25, https://www.irs.gov/pub/irs-pdf/f940sa.pdf
# (checked 2026-10-31).
# 2026: the Department of Labor's final determination, made as of November
# 10, 2026: "employers in California are subject to a 1.5% credit reduction"
# (an outstanding advance every January 1 from 2021 through 2026, the BCR
# add-on waived); "The US Virgin Islands (USVI) ... repaid all outstanding
# advances before November 10, 2026", so 0.0% and no row. — "Final 2026
# Federal Unemployment Tax Act (FUTA) Credit Reductions", DOL/ETA/OUI,
# updated November 10, 2026, https://oui.doleta.gov/unemploy/docs/
# final_credit_states_2026.xlsx (read 2026-11-15). Schedule A (Form 940)
# for 2026 prints the same rates when the IRS posts it.
# A year with no row has no credit-reduction states that SlowBooks knows of.
FUTA_CREDIT_REDUCTION: dict[int, dict[str, Decimal]] = {
    2025: {"CA": Decimal("0.012"), "VI": Decimal("0.045")},
    2026: {"CA": Decimal("0.015")},
}


def credit_reduction_rate(year: int, state: str | None) -> Decimal:
    """The Schedule A credit reduction rate for `state` in `year` (0 if none)."""
    if not state:
        return Decimal("0")
    return FUTA_CREDIT_REDUCTION.get(year, {}).get(state.strip().upper(), Decimal("0"))


def _year_stubs(db, year: int) -> list[PayStub]:
    """All PROCESSED pay stubs with a pay_date inside the calendar year."""
    start = date(year, 1, 1)
    end = date(year, 12, 31)
    return (
        db.query(PayStub)
        .join(PayRun, PayStub.pay_run_id == PayRun.id)
        .options(
            joinedload(PayStub.pay_run),
            joinedload(PayStub.employee),
            selectinload(PayStub.benefits),
            selectinload(PayStub.earnings),
        )
        .filter(PayRun.status == PayRunStatus.PROCESSED)
        .filter(PayRun.pay_date >= start)
        .filter(PayRun.pay_date <= end)
        .all()
    )


def _employer_paid(stub) -> Decimal:
    """What the employer paid into the employee's benefits on the stub: a
    401(k) match, a health premium, an HSA amount, a union fund. Line 3 has
    these payments although FUTA does not tax them. One taxable to the
    employee is left out here: it is in non_cash_total."""
    return sum(
        (
            Decimal(str(b.employer_amount or 0))
            for b in stub.benefits
            if not b.employer_taxable
        ),
        Decimal("0"),
    )


def _opening_employer_paid(opening) -> Decimal:
    """The same from an opening balance (#433). One taxable to the employee
    is left out: it is in the opening's gross, which box 1 is figured from."""
    return sum(
        (
            Decimal(str(b.employer_amount or 0))
            for b in opening.benefits
            if not b.benefit_code.employer_taxable
        ),
        Decimal("0"),
    )


# ---------------------------------------------------------------------------
# Line 4's boxes: which kind an exempt payment is
# ---------------------------------------------------------------------------
# The kinds are the 2026 Instructions for Form 940's, line 4: fringe benefits
# take in accident and health plans, an employer's HSA payments and section
# 125 benefits; retirement is the employer's contributions to a qualified
# plan, a SIMPLE account or a 401(k). A kind the instructions do not name
# there (adoption benefits, moving expenses), and one the books do not say,
# is Other. Nothing in SlowBooks marks dependent care, so 4d is never named.
BOX_NAMES = {
    "4a": "Fringe benefits",
    "4b": "Group-term life insurance",
    "4c": "Retirement/Pension",
    "4d": "Dependent care",
    "4e": "Other",
}
# By the W-2 box 12 code on the benefit code (w2_box12.BOX12_CODES)
_BOX_BY_LETTER = {
    "C": "4b",
    "W": "4a",
    "DD": "4a",
    "T": "4e",
    "P": "4e",
    **dict.fromkeys(("D", "E", "F", "G", "H", "S", "Y", "AA", "BB", "EE"), "4c"),
}
# The benefit codes SlowBooks makes itself (benefits_engine.STANDARD_CODES),
# for the ones with no box 12 code to go by
_BOX_BY_STANDARD_CODE = {
    "HEALTH_ER": "4a",
    "GTL": "4b",
    "401K": "4c",
    "SIMPLE": "4c",
    "ROTH401K": "4c",
}
_KIND_NOT_ENTERED = "Opening balance pay that was not FUTA wages, kind not entered"


def _shareholder_health_types(db) -> set[int]:
    """The earnings types for a more than 2% S corporation shareholder's
    health premium (#1729): kept for shareholders and not paid in cash. A
    line of one that FUTA does not apply to is a payment to an accident or
    health plan (IRC 3306(b)(2)), box 4a's."""
    rows = db.query(EarningsType.id).filter(
        EarningsType.shareholders_only, EarningsType.non_cash
    )
    return {type_id for (type_id,) in rows}


def _section_125(rule) -> bool:
    """Whether the employee's side comes out of the FUTA wages: Section 125
    and the like, never a 401(k) deferral."""
    return rule.category == "pretax" and bool(rule.reduces_fica)


def _employer_box(rule, code) -> str:
    """The box of what the employer pays under a benefit code. `rule` has the
    code's text and flags as they were used (a stub's copy); the box 12 codes
    are the benefit code's own today, as on the W-2."""
    for letter in (
        (code.w2_box12_employer, code.w2_box12_employee) if code is not None else ()
    ):
        if letter in _BOX_BY_LETTER:
            return _BOX_BY_LETTER[letter]
    if rule.code in _BOX_BY_STANDARD_CODE:
        return _BOX_BY_STANDARD_CODE[rule.code]
    return "4a" if _section_125(rule) else "4e"


def _employee_box(code) -> str:
    """The box of an employee's own amount FUTA leaves out: a Section 125
    benefit, unless its box 12 code says another kind."""
    letter = code.w2_box12_employee if code is not None else None
    return _BOX_BY_LETTER.get(letter, "4a")


def _stub_exempt(stub, health_types) -> tuple[list, list]:
    """A stub's payments FUTA does not apply to, each (box, name, amount):
    those that are in its gross or its wages not paid in cash, which
    stub_taxable_wages leaves out of "futa", and those the employer paid
    into benefits."""
    inside, employer = [], []
    for b in stub.benefits:
        if _section_125(b) and b.employee_amount:
            inside.append((_employee_box(b.benefit_code), b.name, b.employee_amount))
        if b.employer_amount and not b.employer_taxable:
            box = _employer_box(b, b.benefit_code)
            employer.append((box, b.name, b.employer_amount))
        elif b.employer_amount and not b.employer_subject_futa:
            box = _employer_box(b, b.benefit_code)
            inside.append((box, b.name, b.employer_amount))
    for ln in lines_of(stub):
        if not ln.subject_futa:
            health = ln.non_cash and ln.earnings_type_id in health_types
            inside.append(("4a" if health else "4e", ln.name, ln.amount))
    return inside, employer


def _opening_exempt(opening) -> tuple[list, list]:
    """The same from an opening balance's benefit rows (#433)."""
    inside, employer = [], []
    for row in opening.benefits:
        code = row.benefit_code
        if _section_125(code) and row.employee_amount:
            inside.append((_employee_box(code), code.name, row.employee_amount))
        if row.employer_amount and not code.employer_taxable:
            employer.append((_employer_box(code, code), code.name, row.employer_amount))
        elif row.employer_amount and not code.employer_subject_futa:
            inside.append((_employer_box(code, code), code.name, row.employer_amount))
    return inside, employer


class _Exempt:
    """Line 4 as it is added up: {(box, name): amount}."""

    def __init__(self):
        self.kinds: dict[tuple, Decimal] = {}

    def add(self, items, limit: Decimal | None = None) -> Decimal:
        """Add payments, no more than `limit` of them together: a stub or an
        opening has no more exempt pay than its pay less its FUTA wages.
        Returns what is left of the limit."""
        left = limit
        for box, name, paid in items:
            paid = Decimal(str(paid))
            if left is not None:
                paid = min(paid, max(left, Decimal("0")))
                left -= paid
            key = (box, name)
            self.kinds[key] = self.kinds.get(key, Decimal("0")) + paid
        return left if left is not None else Decimal("0")

    def boxes(self) -> list[dict]:
        """The boxes to check, each with the payments it is checked for."""
        out: dict[str, dict] = {}
        for (box, name), paid in sorted(self.kinds.items()):
            if not paid:
                continue
            row = out.setdefault(
                box,
                {
                    "box": box,
                    "name": BOX_NAMES[box],
                    "amount": Decimal("0"),
                    "payments": [],
                },
            )
            row["amount"] = _q(row["amount"] + paid)
            row["payments"].append({"name": name, "amount": _q(paid)})
        return list(out.values())


# What a 940 generated before lines 4, 5 and 6 were figured apart did not have
_LINE_KEYS = frozenset(
    (
        "line_4_exempt_payments",
        "line_4_boxes",
        "line_5_over_wage_base",
        "line_6_subtotal",
        "opening_payments_undivided",
    )
)


def without_lines_4_to_6(figures: dict) -> dict:
    """A 940's figures as one generated before lines 4, 5 and 6 were figured
    apart had them: `exempt_payments` alone."""
    return {k: v for k, v in figures.items() if k not in _LINE_KEYS}


def with_line_8_accrued(figures: dict) -> dict:
    """A 940's figures as one generated before line 8 was line 7 times 0.006
    (#1925) had them: line 8, and line 12 after it, from what the paychecks
    accrued, and no `futa_tax_accrued` beside them."""
    out = {k: v for k, v in figures.items() if k != "futa_tax_accrued"}
    accrued = figures["futa_tax_accrued"]
    out["total_futa_tax"] = accrued
    if "total_futa_tax_after_adjustments" in out:
        out["total_futa_tax_after_adjustments"] = accrued + out["credit_reduction"]
    return out


def compute_940(
    db, year: int, legacy: bool = False, employer_paid: bool = True
) -> dict:
    """Aggregate annual Form 940 (FUTA) totals.

    FUTA taxable wages are computed per employee, capped at the $7,000 wage
    base; payments above the cap are exempt. A stub's FUTA wages are what
    the paycheck taxed: gross less Section 125 and the like (which are
    exempt payments, line 4) and the earnings FUTA does not apply to
    (#1690), never a 401(k).

    What the employer pays into benefits is a payment on line 3 and exempt
    on line 4, so it moves no other line.

    Line 8 is line 7 times 0.006, rounded once, as the form figures it
    (#1925). `futa_tax_accrued` is what the paychecks and the opening
    balances accrued, each paycheck's tax rounded to the cent: the sum the
    books' FUTA payable account has, which can be a few cents from line 8.

    Line 5 is each employee's FUTA wages over the base, and line 4 the rest
    of what is not taxed, with the boxes for its kinds (`line_4_boxes`).

    An opening balance (#433) has a gross and FUTA wages capped at the base.
    Under the base, nothing was over it, so what is not FUTA wages is exempt.
    At the base, what is left can be either: the amounts its benefit rows
    show to be exempt go on line 4, and the rest goes on line 5 and is
    totaled in `opening_payments_undivided`, for the worksheet to say so.

    `legacy` measures each stub's gross instead, as SlowBooks did before
    2.29.0, and `employer_paid=False` leaves the employer's benefit payments
    out, as earlier releases did (`legacy` always does): Form history's
    Check uses them (document_check). Neither has lines 4 to 6 apart.
    """
    employer_paid = employer_paid and not legacy
    stubs = _year_stubs(db, year)

    total_payments = Decimal("0")
    futa_tax = Decimal("0")
    # Running FUTA wages per employee so the $7,000 cap can be applied as
    # later stubs push an employee over the wage base.
    paid_by_employee: dict[int, Decimal] = {}
    taxable_by_employee: dict[int, Decimal] = {}
    gross_by_employee: dict[int, Decimal] = {}
    exempt = _Exempt()  # line 4
    health_types = _shareholder_health_types(db)
    # what openings paid that may be line 4's or line 5's
    undivided = Decimal("0")

    # Opening balances (#433): the old system's FUTA wages are what it
    # already counted toward each employee's $7,000, so the year's stubs
    # fill only what is left of it; its payments and FUTA tax are the
    # year's too.
    from app.services.payroll_opening import amount, openings_for_year

    for emp_id, o in openings_for_year(db, year).items():
        gross = amount(o, "gross")
        futa_wages = min(amount(o, "futa_wages"), FUTA_WAGE_BASE)
        total_payments += gross
        if employer_paid:
            total_payments += _opening_employer_paid(o)
            inside, employer = _opening_exempt(o)
            exempt.add(employer)
            left = exempt.add(inside, gross - futa_wages)
            # FUTA wages over the gross (left < 0) are an entry to correct:
            # they are said with the rest, not put down as an exempt kind
            if left > 0 and futa_wages < FUTA_WAGE_BASE:
                exempt.add([("4e", _KIND_NOT_ENTERED, left)])
            else:
                undivided += left
        futa_tax += amount(o, "futa_tax")
        paid_by_employee[emp_id] = futa_wages
        taxable_by_employee[emp_id] = futa_wages
        gross_by_employee[emp_id] = gross

    # Process in pay_date order so the per-employee wage base fills correctly.
    for s in sorted(stubs, key=lambda x: (x.pay_run.pay_date, x.id)):
        emp_id = s.employee_id
        gross = Decimal(str(s.gross_pay or 0))
        if not legacy:
            # line 3 is every payment, exempt or not: what was taxed and not
            # paid in cash is one (#1729)
            gross += non_cash_total(s)
        total_payments += gross
        if employer_paid:
            total_payments += _employer_paid(s)
        futa_tax += Decimal(str(s.futa_tax or 0))

        futa_wages = gross if legacy else stub_taxable_wages(s)["futa"]
        if employer_paid:
            inside, employer = _stub_exempt(s, health_types)
            exempt.add(employer)
            exempt.add(inside, gross - futa_wages)
        prior = paid_by_employee.get(emp_id, Decimal("0"))
        if prior >= FUTA_WAGE_BASE:
            taxable = Decimal("0")
        elif prior + futa_wages > FUTA_WAGE_BASE:
            taxable = FUTA_WAGE_BASE - prior
        else:
            taxable = futa_wages
        paid_by_employee[emp_id] = prior + futa_wages
        gross_by_employee[emp_id] = gross_by_employee.get(emp_id, Decimal("0")) + gross
        taxable_by_employee[emp_id] = (
            taxable_by_employee.get(emp_id, Decimal("0")) + taxable
        )

    total_taxable = sum(taxable_by_employee.values(), Decimal("0"))
    # Every payment FUTA does not tax: the exempt kinds and what is above the
    # per-employee cap.
    exempt_payments = total_payments - total_taxable

    out = {
        "year": year,
        # Employees who received wages: a $0.00 stub pays no one.
        "num_employees": sum(1 for paid in gross_by_employee.values() if paid > 0),
        "num_stubs": len(stubs),
        # Line 3 — total payments to all employees
        "total_payments": _q(total_payments),
        # Payments exempt from FUTA, and those over the $7,000 wage base:
        # the form's lines 4 and 5 together, which is its line 6
        "exempt_payments": _q(exempt_payments),
        # Line 7 — total FUTA taxable wages
        "futa_taxable_wages": _q(total_taxable),
        "futa_wage_base": FUTA_WAGE_BASE,
        # Line 8 — FUTA tax before adjustments: line 7 × 0.006, rounded once
        "total_futa_tax": _q(_q(total_taxable) * FUTA_EFFECTIVE_RATE),
        # What the paychecks accrued, each rounded to the cent, and the
        # opening balances' FUTA tax: the books' FUTA payable has this sum
        "futa_tax_accrued": _q(futa_tax),
    }

    if employer_paid:
        over_base = _q(
            sum(paid_by_employee.values(), Decimal("0")) - total_taxable + undivided
        )
        out.update(
            {
                "line_4_exempt_payments": out["exempt_payments"] - over_base,
                "line_4_boxes": exempt.boxes(),
                "line_5_over_wage_base": over_base,
                "line_6_subtotal": out["exempt_payments"],
                # The part of line 5 that came from opening balances already
                # at the wage base, and may have exempt pay in it
                "opening_payments_undivided": _q(undivided),
            }
        )

    # Line 11 — credit reduction (Schedule A), when the company's state is a
    # credit-reduction state for the return year. Every FUTA taxable wage is
    # taken as paid in the company's state (Schedule A wants the wages paid
    # in THAT state; SlowBooks has one employer state per company). The
    # lines are added only when a reduction applies, so a form for any other
    # employer keeps the figures — and the Form history hash — it had.
    from app.services.payroll_documents import employer_block

    state = (employer_block(db).get("state") or "").strip().upper()
    rate = credit_reduction_rate(year, state)
    if rate > 0:
        reduction = _q(total_taxable * rate)
        out.update(
            {
                "credit_reduction_state": state,
                "credit_reduction_rate": rate,
                # Line 11 — FUTA taxable wages paid in the state × its rate
                "credit_reduction": reduction,
                # Line 12 — total FUTA tax after adjustments
                "total_futa_tax_after_adjustments": out["total_futa_tax"] + reduction,
            }
        )
    return out


def generate_940_pdf(db, year: int, company: dict, audit: dict | None = None) -> bytes:
    """Render Form 940 to a PDF for the given year."""
    data = compute_940(db, year)
    template = _jinja_env.get_template("form_940.html")
    html_str = template.render(data=data, company=company or {}, audit=audit or {})
    return render_pdf(html_str)
