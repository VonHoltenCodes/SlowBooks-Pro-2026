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


def box12(stubs, opening=None) -> list[dict]:
    """The year's total under each letter, one-letter codes first, then in
    alphabetical order. Empty when there is none; a zero total is left out.
    The benefit amounts of the employee's opening balance for the year (#433:
    what an earlier payroll withheld and paid) are part of the year."""
    totals: dict[str, Decimal] = {}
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


def w2_boxes(stubs, opening=None) -> dict:
    """Boxes 12 and 13 for a W-2 result; {} for an employee with no box 12
    amount, so that W-2 and its Form history hash stay as they were."""
    lines = box12(stubs, opening)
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
