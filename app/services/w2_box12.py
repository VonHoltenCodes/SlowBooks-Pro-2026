# ============================================================================
# W-2 box 12 (#1728): the codes a benefit code can carry, and the year's
# totals under them.
# ----------------------------------------------------------------------------
# A benefit code names a box 12 code for its employee side, its employer side,
# both, or neither. The AMOUNTS are what each pay stub recorded. The LETTER is
# the benefit code's own today, not a copy on the stub: a wrong letter would
# otherwise be on every paycheck already processed, with no way to correct the
# W-2, and paychecks from before this existed have no copy to read. So a past
# year's W-2 stays the same until someone changes the letter, and Form
# history's Check then says it differs.
# ============================================================================

from decimal import Decimal

from app.services.accounting import _q

BOX12_CODES = {
    "C": "Group-term life insurance over $50,000 (taxable cost)",
    "D": "401(k) deferrals",
    "E": "403(b) deferrals",
    "F": "SEP deferrals",
    "G": "457(b) deferrals and contributions",
    "H": "501(c)(18)(D) plan deferrals",
    "P": "Excludable moving expenses",
    "S": "SIMPLE IRA deferrals",
    "T": "Adoption benefits",
    "W": "HSA contributions through payroll",
    "Y": "409A plan deferrals",
    "AA": "Roth 401(k) contributions",
    "BB": "Roth 403(b) contributions",
    "DD": "Cost of employer-sponsored health coverage",
    "EE": "Roth 457(b) contributions",
}
# Box 13 "Retirement plan". A 457(b) plan (G, EE) does not check it.
RETIREMENT_PLAN = frozenset(("D", "E", "F", "H", "S", "AA", "BB"))
# W-3 box 12a "Deferred compensation": codes D to H, S, Y, AA, BB and EE.
DEFERRED_COMPENSATION = frozenset(("D", "E", "F", "G", "H", "S", "Y", "AA", "BB", "EE"))

# Codes whose amount is entered for an employee and a year (#1924), not read
# from benefit lines: a benefit code cannot carry one. TT is new on the 2026
# W-2 (IRS General Instructions for Forms W-2 and W-3, 2026): the part of
# overtime pay that section 7 of the Fair Labor Standards Act requires and
# that is more than the regular rate, the "half" of time-and-a-half. It stays
# in boxes 1, 3 and 5; box 12 only reports it, and it is in no W-3 total.
ENTERED_CODES = {
    "TT": "Qualified overtime compensation",
}
# The first W-2 year each entered code is on.
ENTERED_FROM_YEAR = {"TT": 2026}


def label(code: str) -> str:
    """What the W-2 prints beside a box 12 code."""
    return BOX12_CODES.get(code) or ENTERED_CODES.get(code, "")


def clean_code(value):
    """A box 12 code as it is kept: upper case, None for blank. Raises
    ValueError for one that is not on the list."""
    code = (value or "").strip().upper()
    if not code:
        return None
    if code not in BOX12_CODES:
        raise ValueError(
            f"{code} is not a W-2 box 12 code SlowBooks Pro prints. Use one of "
            f"{', '.join(BOX12_CODES)}, or leave it blank."
        )
    return code


def _sides(line):
    """((letter, amount), ...) of a stub's benefit line, employee side first."""
    code = line.benefit_code
    if code is None:
        return ()
    return (
        (code.w2_box12_employee, line.employee_amount),
        (code.w2_box12_employer, line.employer_amount),
    )


def box12(stubs, opening=None, entered=None) -> list[dict]:
    """The year's total under each letter, one-letter codes first, then in
    alphabetical order. Empty when there is none; a zero total is left out.
    The benefit amounts of the employee's opening balance for the year (#433:
    what an earlier payroll withheld and paid) are part of the year, and so
    are the amounts entered for the employee and the year (#1924: `entered`,
    code to amount)."""
    totals: dict[str, Decimal] = {
        code: Decimal(str(amount)) for code, amount in (entered or {}).items()
    }
    lines = [line for stub in stubs for line in stub.benefits]
    lines += list(getattr(opening, "benefits", None) or ())
    for line in lines:
        for letter, amount in _sides(line):
            if letter and amount:
                totals[letter] = totals.get(letter, Decimal("0")) + Decimal(str(amount))
    return [
        {"code": k, "amount": _q(v)}
        for k, v in sorted(totals.items(), key=lambda kv: (len(kv[0]), kv[0]))
        if _q(v)
    ]


def w2_boxes(stubs, opening=None, entered=None) -> dict:
    """Boxes 12 and 13 for a W-2 result; {} for an employee with no box 12
    amount, so that W-2 and its Form history hash stay as they were."""
    lines = box12(stubs, opening, entered)
    if not lines:
        return {}
    out: dict = {"box12": lines}
    if any(ln["code"] in RETIREMENT_PLAN for ln in lines):
        out["box13_retirement_plan"] = True
    return out


def w3_boxes(w2s: list[dict]) -> dict:
    """W-3 box 12a over every W-2; {} when no W-2 has such an amount."""
    amounts = [
        ln["amount"]
        for w2 in w2s
        for ln in w2.get("box12") or []
        if ln["code"] in DEFERRED_COMPENSATION
    ]
    if not amounts:
        return {}
    return {"box12a_deferred_compensation": _q(sum(amounts, Decimal("0")))}


def without_entered(figures: dict) -> dict | None:
    """A W-2's figures as a form generated before an amount was entered for
    it (#1924) had them: box 12 without the entered codes. None when it has
    none of them."""
    lines = figures.get("box12") or []
    kept = [ln for ln in lines if ln["code"] not in ENTERED_CODES]
    if len(kept) == len(lines):
        return None
    out = {k: v for k, v in figures.items() if k != "box12"}
    if kept:
        out["box12"] = kept
    return out


def without_box12(figures: dict) -> dict | None:
    """A W-2's or W-3's figures as a form generated without boxes 12 and 13
    had them; None when they have none to leave out."""
    keys = {"box12", "box13_retirement_plan", "box12a_deferred_compensation"}
    if not keys & figures.keys():
        return None
    return {k: v for k, v in figures.items() if k not in keys}


def box12_opening_notes(db, year: int, employee_id: int | None = None) -> list[str]:
    """One sentence per employee whose opening balance for the year (#433)
    has no amount for a benefit that has a box 12 code, though one applies to
    them: it is on a processed paycheck of the year, or they are enrolled in
    it (themselves or through their group). An opening balance's benefit
    amounts are counted in box 12; one with none may only not have them."""
    from sqlalchemy import or_

    from app.models.benefits import (
        BenefitCode,
        EmployeeBenefit,
        EmployeeGroupBenefit,
    )
    from app.models.payroll import Employee
    from app.services.payroll_opening import openings_for_year
    from app.services.tax_forms.w2_w3 import _year_stubs

    openings = openings_for_year(db, year)
    if employee_id is not None:
        openings = {k: v for k, v in openings.items() if k == employee_id}
    if not openings:
        return []
    has_letter = or_(
        BenefitCode.w2_box12_employee.isnot(None),
        BenefitCode.w2_box12_employer.isnot(None),
    )
    lettered = {cid for (cid,) in db.query(BenefitCode.id).filter(has_letter)}
    if not lettered:
        return []
    entered = {
        emp_id
        for emp_id, o in openings.items()
        if any(b.benefit_code_id in lettered for b in o.benefits)
    }
    applies = {
        s.employee_id
        for s in _year_stubs(db, year, employee_id)
        if any(b.benefit_code_id in lettered for b in s.benefits)
    }
    applies |= {
        emp_id
        for (emp_id,) in db.query(EmployeeBenefit.employee_id).filter(
            EmployeeBenefit.is_active, EmployeeBenefit.benefit_code_id.in_(lettered)
        )
    }
    applies |= {
        emp_id
        for (emp_id,) in db.query(Employee.id)
        .join(
            EmployeeGroupBenefit,
            EmployeeGroupBenefit.group_id == Employee.employee_group_id,
        )
        .filter(EmployeeGroupBenefit.benefit_code_id.in_(lettered))
    }
    return [
        f"{o.employee.full_name}: the {year} opening balance has no benefit "
        "amounts for box 12 of the W-2, so box 12 (and the Retirement plan "
        "mark in box 13) holds only what SlowBooks Pro recorded. Add the "
        "earlier payroll's under Benefits in the opening balance."
        for emp_id, o in sorted(openings.items())
        if emp_id in applies and emp_id not in entered and o.employee is not None
    ]


# ---------------------------------------------------------------------------
# Amounts entered for an employee and a year (#1924)
# ---------------------------------------------------------------------------
def entered_code(value) -> str:
    """A code whose amount is entered, as it is kept. Raises ValueError for
    any other, a benefit's code included: those come from the pay stubs."""
    code = (value or "").strip().upper()
    if code not in ENTERED_CODES:
        raise ValueError(
            f"{code or 'That'} is not a W-2 box 12 code an amount is entered "
            f"for. Use {', '.join(ENTERED_CODES)}; the other codes are set on "
            "a benefit code and totaled from the paychecks."
        )
    return code


def entered_rows(db, year: int, employee_id: int | None = None) -> list:
    """The amounts entered for the year, for one employee or for everyone."""
    from app.models.w2_box12 import W2Box12Amount

    query = db.query(W2Box12Amount).filter(W2Box12Amount.year == year)
    if employee_id is not None:
        query = query.filter(W2Box12Amount.employee_id == employee_id)
    return query.order_by(W2Box12Amount.employee_id, W2Box12Amount.code).all()


def entered_by_employee(db, year: int, employee_id: int | None = None) -> dict:
    """{employee id: {code: amount}} for the year. A zero is here too: it
    says there is none to report, which box 12 leaves out."""
    out: dict[int, dict] = {}
    for row in entered_rows(db, year, employee_id):
        out.setdefault(row.employee_id, {})[row.code] = _q(row.amount)
    return out


def set_entered(db, employee_id: int, year: int, code: str, amount):
    """Keep `amount` as the employee's box 12 amount under `code` for the
    year; None takes the entry away. The audit log has the row before and
    after (the flush hook). Raises ValueError, in a sentence, for a code an
    amount is not entered for, a year before the code was on the W-2, or an
    amount below zero. The caller commits."""
    from app.models.w2_box12 import W2Box12Amount

    code = entered_code(code)
    first = ENTERED_FROM_YEAR[code]
    if year < first:
        raise ValueError(
            f"Box 12 code {code} is on the W-2 from {first}: there is none to "
            f"enter for {year}."
        )
    row = (
        db.query(W2Box12Amount)
        .filter(
            W2Box12Amount.employee_id == employee_id,
            W2Box12Amount.year == year,
            W2Box12Amount.code == code,
        )
        .first()
    )
    if amount is None:
        if row is not None:
            db.delete(row)
        return None
    amount = Decimal(str(amount))
    if amount < 0:
        raise ValueError(f"The amount for box 12 code {code} cannot be below zero.")
    if row is None:
        row = W2Box12Amount(employee_id=employee_id, year=year, code=code)
        db.add(row)
    row.amount = amount
    return row


def _hours(value: Decimal) -> str:
    """10.5, 6: hours without trailing zeros."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return text or "0"


def overtime_hours(db, year: int, employee_id: int | None = None) -> dict:
    """{employee id: overtime and double-time hours} on the year's processed
    paychecks, for the employees with any."""
    from app.services.tax_forms.w2_w3 import _year_stubs

    hours: dict[int, Decimal] = {}
    for s in _year_stubs(db, year, employee_id):
        worked = Decimal(str(s.overtime_hours or 0)) + Decimal(
            str(s.doubletime_hours or 0)
        )
        if worked > 0 and s.employee_id:
            hours[s.employee_id] = hours.get(s.employee_id, Decimal("0")) + worked
    return hours


def box12_overtime_notes(db, year: int, employee_id: int | None = None) -> list[str]:
    """One note per employee with overtime hours on the year's processed
    paychecks and no amount entered for box 12 code TT (#1924), by name. An
    amount of zero is an answer (none of the overtime qualifies), so it ends
    the note. None for a year before the code was on the W-2."""
    from app.models.payroll import Employee

    if year < ENTERED_FROM_YEAR["TT"]:
        return []
    hours = overtime_hours(db, year, employee_id)
    if not hours:
        return []
    answered = {
        emp_id
        for emp_id, codes in entered_by_employee(db, year, employee_id).items()
        if "TT" in codes
    }
    missing = sorted(set(hours) - answered)
    if not missing:
        return []
    people = db.query(Employee).filter(Employee.id.in_(missing)).all()
    return [
        f"{emp.full_name}: {_hours(hours[emp.id])} overtime hours on {year} "
        "paychecks and no amount entered for box 12 code TT of the W-2. Code "
        "TT is the year's qualified overtime pay, which the employee needs to "
        "claim the overtime deduction. Only the premium part of overtime that "
        'the Fair Labor Standards Act requires counts (the "half" of '
        "time-and-a-half), so work out the figure and enter it under W-2 / W-3 "
        "on the Tax Forms page; enter 0 if none of it qualifies."
        for emp in sorted(people, key=lambda e: (e.full_name, e.id))
    ]
