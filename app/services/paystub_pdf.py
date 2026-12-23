# ============================================================================
# Pay Stub PDF — itemized employee earnings statement
# ----------------------------------------------------------------------------
# Renders a printable pay stub carrying every field California Labor Code 226
# requires: gross wages, hours worked (with the regular/OT/double-time split),
# each deduction itemized individually, net wages, pay-period dates, employee
# identification (name + last-4 SSN) and employer identification, plus
# current-period and year-to-date columns.
#
# Deduction line items are read from PayStub.detail_json (a JSON string of
# {label: amount}); when absent, the explicit stub columns are used instead.
# ============================================================================

import json
from decimal import Decimal

from app.services.accounting import _q
from app.services.pdf_service import _jinja_env, paper_size_of, render_pdf

# detail_json keys that are deductions (withheld from the employee). Anything
# else in the blob is an employer-side or informational line we skip on the
# employee deduction list.
_DEDUCTION_KEYS = {
    "federal_income_tax": "Federal Income Tax",
    "social_security_employee": "Social Security",
    "medicare_employee": "Medicare",
    "state_income_tax": "State Income Tax",
    "state_other_employee": "State Other (SDI/PFML)",
    "pretax_deductions": "Pre-Tax Deductions",
    "posttax_deductions": "Post-Tax Deductions",
}

# Employer-side / informational keys excluded from the employee deduction list.
_EMPLOYER_KEYS = {
    "employer_social_security",
    "employer_medicare",
    "futa",
    "suta",
    "employer_ss_tax",
    "employer_medicare_tax",
    "state_other_employer",
}

# Keys that ADD to net pay (accountable-plan reimbursements). These would
# otherwise fall through into _deduction_lines() and visually subtract,
# even though the net-pay math in routes/payroll.py adds them in correctly.
_ADDITION_KEYS = {
    "reimbursements": "Reimbursements (non-taxable)",
}


def _humanize(key: str) -> str:
    """Turn a detail_json key into a human-readable label."""
    if key.startswith("benefit:"):
        return key.split(":", 1)[1]
    if key.startswith("garnishment:"):
        return "Garnishment " + key.split(":")[1].replace("_", " ").title()
    known = _DEDUCTION_KEYS.get(key)
    if known:
        return known
    if " " in key:
        # A state engine's own label ("OR income tax", "NY PFL"): its capitals
        # are state codes and acronyms, so only its lowercase words are
        # capitalized. title() printed "Or Income Tax" (2.18.0 gate, NEW-2).
        return " ".join(
            w[:1].upper() + w[1:] if w.islower() else w for w in key.split()
        )
    return key.replace("_", " ").title()


def _is_employer_key(key: str) -> bool:
    # The state engines itemize every line under a human label, the
    # employer's share included ("WA PFML (employer)", "WA L&I (employer)");
    # those are the company's cost, never the employee's deduction.
    return (
        key in _EMPLOYER_KEYS
        or key.startswith("employer_benefit:")
        or "employer" in key.lower()
    )


def _is_state_income_line(key: str) -> bool:
    """A state engine's own income-tax line ("OR income tax", "State income
    tax (generic)") — the same money as the generic ``state_income_tax``."""
    k = key.lower()
    return "income tax" in k and "local" not in k and key != "state_income_tax"


def _parsed_detail(stub) -> dict | None:
    raw = getattr(stub, "detail_json", None)
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def _union_names(stub) -> dict[str, str]:
    """A union stub's fund codes by the fund's name (#1654): its member
    deductions print as "Dues", not as the managed code. Empty for every
    other stub."""
    names = {}
    for b in getattr(stub, "benefits", None) or ():
        try:
            rule = json.loads(getattr(b, "rule_json", None) or "{}")
        except (ValueError, TypeError):
            continue
        if isinstance(rule, dict) and rule.get("union"):
            names[f"benefit:{b.code}"] = b.name
    return names


def _hours(value) -> str:
    return f"{_q(value):,.2f}"


def union_earning_lines(stub) -> list[dict]:
    """A union stub's earnings (#1654): one line per classification and
    wage (the local and sheet it came from, the hours), then each fund
    that is taxed as wages and then deducted. Empty for every other stub,
    whose earnings are the one Gross Wages line."""
    lines = []
    for w in getattr(stub, "union_wages", None) or ():
        kind = getattr(w, "line_kind", None)
        if kind == "allowance":
            if not w.taxable:
                continue  # with the non-taxable additions (_addition_lines)
            days = int(w.days or 0)
            lines.append(
                {
                    "label": (
                        f"{w.extra_name} ({w.local_name}): {days} "
                        f"day{'s' if days != 1 else ''} at ${_q(w.wage):,.2f}"
                    ),
                    "amount": _q(w.amount),
                }
            )
            continue
        if kind == "minimum":
            lines.append(
                {
                    "label": (
                        f"Minimum daily hours, {w.classification_name} "
                        f"({w.local_name}): {_hours(w.hours_regular)} hrs at "
                        f"${_q(w.wage):,.2f}"
                    ),
                    "amount": _q(w.amount),
                }
            )
            continue
        parts = [f"{_hours(w.hours_regular)} reg"]
        if w.hours_overtime:
            parts.append(f"{_hours(w.hours_overtime)} OT")
        if w.hours_doubletime:
            parts.append(f"{_hours(w.hours_doubletime)} DT")
        shift = ", shift wage" if w.second_wage else ""
        what = (
            f"{w.extra_name}, {w.classification_name}"
            if kind == "premium"
            else w.classification_name
        )
        lines.append(
            {
                "label": (
                    f"{what} ({w.local_name}{shift}): "
                    f"{', '.join(parts)} hrs at ${_q(w.wage):,.2f}"
                ),
                "amount": _q(w.amount),
            }
        )
    taxed: dict[str, Decimal] = {}
    for f in getattr(stub, "union_funds", None) or ():
        if f.paid_by == "taxed_then_deducted":
            taxed[f.fund_name] = taxed.get(f.fund_name, Decimal("0")) + _q(
                f.employee_amount
            )
    for name, amount in taxed.items():
        lines.append({"label": f"{name} (taxed, then deducted)", "amount": amount})
    return lines


def union_employer_fund_lines(stub) -> list[dict]:
    """A union stub's employer fund contributions (#1654), one line per
    fund in the order charged: paid by the employer on top of wages, never
    part of net pay. Empty for every other stub."""
    totals: dict[str, Decimal] = {}
    for f in getattr(stub, "union_funds", None) or ():
        amount = _q(f.employer_amount)
        if not amount:
            continue
        totals[f.fund_name] = totals.get(f.fund_name, Decimal("0")) + amount
    return [{"label": name, "amount": _q(a)} for name, a in totals.items()]


def is_union_stub(stub) -> bool:
    """A stub with union wage lines, a union fund deduction or an employer
    fund contribution (#1654), whatever the company's setting for showing
    the employer's funds. Every other stub is not one."""
    return bool(
        getattr(stub, "union_wages", None)
        or getattr(stub, "union_funds", None)
        or _union_names(stub)
    )


def _prevailing_earnings(stub) -> list[dict]:
    """A prevailing-wage stub's earnings (#1654, piece 5): the hours at the
    determination, the cash in lieu of fringes, the rest at the own rate."""
    from app.services.prevailing import earning_lines

    return earning_lines(stub)


def _earnings_rows(stub, wage_lines: list[dict], ytd: dict, ytd_stubs) -> list[dict]:
    """The Earnings table's rows. A stub with no earnings type line (#1690)
    has the rows it always had: a union or prevailing-wage stub's own
    (`wage_lines`), or none, for the one Gross Wages row.

    With such lines: the wages other than them, then a row per type with
    its hours, amount and year to date; a type paid only earlier in the
    year has a row too, so the year-to-date column adds up."""
    from app.services import earnings_types as et

    if not et.cash_lines(stub):
        return wage_lines
    current = et.by_type([stub])
    year = et.by_type(ytd_stubs or [stub])
    rows = list(wage_lines)
    if not rows:
        wages = _q(_q(stub.gross_pay) - et.total_of(stub))
        wages_ytd = _q(
            _q(ytd.get("gross", 0))
            - sum((t["amount"] for t in year.values()), Decimal("0"))
        )
        if wages or wages_ytd:
            rows.append({"label": "Gross Wages", "amount": wages, "ytd": wages_ytd})
    rates = {ln.earnings_type_id: ln for ln in et.cash_lines(stub)}
    for type_id in [*current, *(t for t in year if t not in current)]:
        now, so_far = current.get(type_id), year.get(type_id)
        words = []
        if now and now["hours"] is not None:
            line = rates[type_id]
            times = (
                f" × {Decimal(str(line.multiplier)).normalize():f}"
                if line.multiplier is not None
                else ""
            )
            words.append(f"{_hours(now['hours'])} hrs at {_rate(line.rate)}{times}")
        if so_far and so_far["hours"] is not None:
            words.append(f"{_hours(so_far['hours'])} hrs year to date")
        rows.append(
            {
                "label": (now or so_far)["name"],
                "detail": "; ".join(words),
                "amount": _q(now["amount"]) if now else Decimal("0.00"),
                "ytd": _q(so_far["amount"]) if so_far else None,
            }
        )
    return rows


def _non_cash_rows(stub, ytd_stubs) -> list[dict]:
    """What the stub taxed and did not pay in cash (#1729): an earnings type
    marked so, or an employer benefit taxable to the employee, each with its
    year to date. Empty for a stub with none this period."""
    from app.services import earnings_types as et

    current = et.non_cash_by_key([stub])
    if not current:
        return []
    year = et.non_cash_by_key(ytd_stubs or [stub])
    return [
        {
            "label": (current.get(key) or year[key])["name"],
            "amount": _q(current[key]["amount"]) if key in current else _q(0),
            "ytd": _q(year[key]["amount"]) if key in year else None,
        }
        for key in [*current, *(k for k in year if k not in current)]
    ]


def _rate(value) -> str:
    """An hourly rate, to the cent unless it is finer ("$24.0385")."""
    from app.services.prevailing import _rate_words

    return _rate_words(value)


def _deduction_items(stub) -> list[tuple[str, str, Decimal]]:
    """(key, label, amount) for every employee-side deduction on one stub.

    Prefers PayStub.detail_json; falls back to the explicit stub columns when
    the JSON blob is empty, missing or unparseable. The state's own income tax
    line replaces the generic ``state_income_tax`` total, which is the same
    money: both were printed, so an Oregon stub counted its income tax twice
    and Total Deductions came to $548.53 where $404.06 was withheld (2.18.0
    gate, macbase1 NEW-2)."""
    parsed = _parsed_detail(stub)
    items: list[tuple[str, str, Decimal]] = []
    union_names = _union_names(stub)
    if parsed:
        # Benefit codes are itemized individually; the pre/post-tax totals
        # that also live in the blob would double-count them.
        has_codes = any(
            k.startswith("benefit:") or k.startswith("other_p") for k in parsed
        )
        itemized_state = any(_is_state_income_line(k) for k in parsed)
        for key, amount in parsed.items():
            if _is_employer_key(key) or key in _ADDITION_KEYS:
                continue
            if key.endswith(":note") or key.startswith(("note:", "meta:")):
                continue
            if has_codes and key in ("pretax_deductions", "posttax_deductions"):
                continue
            if itemized_state and key == "state_income_tax":
                continue
            try:
                value = _q(amount)
            except Exception:
                continue  # a note or other text, not an amount
            if value == 0:
                continue
            # a local tax line carries its own name (#1691)
            named = union_names.get(key) or parsed.get(f"meta:{key}")
            items.append((key, named or _humanize(key), value))
        if items:
            return items

    # Fallback — itemize directly from the stub columns.
    fallback = [
        ("federal_income_tax", "Federal Income Tax", stub.federal_tax),
        ("state_income_tax", "State Income Tax", stub.state_tax),
        ("state_other_employee", "State Other (SDI/PFML)", stub.state_other_employee),
        ("social_security_employee", "Social Security", stub.ss_tax),
        ("medicare_employee", "Medicare", stub.medicare_tax),
        ("pretax_deductions", "Pre-Tax Deductions", stub.pretax_deductions),
        ("posttax_deductions", "Post-Tax Deductions", stub.posttax_deductions),
    ]
    for key, label, amount in fallback:
        value = _q(amount)
        if value != 0:
            items.append((key, label, value))
    return items


def _deduction_lines(stub, ytd_stubs=None) -> list[dict]:
    """The stub's deduction lines, each with its year-to-date: the same line
    summed over ``ytd_stubs`` (the employee's stubs this year up to this pay
    date). Without ytd_stubs a line's ytd is None."""
    ytd: dict[str, Decimal] = {}
    for other in ytd_stubs or ():
        for key, _label, amount in _deduction_items(other):
            ytd[key] = ytd.get(key, Decimal("0")) + amount
    return [
        {
            "key": key,
            "label": label,
            "amount": amount,
            "ytd": _q(ytd[key]) if key in ytd else None,
        }
        for key, label, amount in _deduction_items(stub)
    ]


def _addition_lines(stub) -> list[dict]:
    """Non-taxable additions to net pay (e.g. accountable-plan reimbursements).

    Reads PayStub.reimbursements directly and supplements with any
    `_ADDITION_KEYS` entries that show up in detail_json. These items have
    already been added into stub.net_pay by routes/payroll.py — this list
    is for display so the stub itemizes WHY net is higher than gross-minus-
    deductions.
    """
    lines: list[dict] = []
    reimb = _q(getattr(stub, "reimbursements", None))
    # a union sheet's non-taxable daily allowances (#1654), each its own line
    for w in getattr(stub, "union_wages", None) or ():
        if getattr(w, "line_kind", None) == "allowance" and not w.taxable:
            days = int(w.days or 0)
            amount = _q(w.amount)
            lines.append(
                {
                    "label": (
                        f"{w.extra_name} ({days} day{'s' if days != 1 else ''}, "
                        "non-taxable)"
                    ),
                    "amount": amount,
                }
            )
            reimb = _q(reimb - amount)
    if reimb != 0:
        lines.append({"label": _ADDITION_KEYS["reimbursements"], "amount": reimb})

    raw = getattr(stub, "detail_json", None)
    if raw:
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            data = None
        if isinstance(data, dict):
            for key, amount in data.items():
                if key not in _ADDITION_KEYS or key == "reimbursements":
                    continue
                value = _q(amount)
                if value == 0:
                    continue
                lines.append({"label": _ADDITION_KEYS[key], "amount": value})
    return lines


def _stub_notes(stub) -> list[str]:
    """The stub's sentences about how it was figured (detail ``note:``
    entries): "work state missing", the L&I hours of a salaried stub."""
    parsed = _parsed_detail(stub) or {}
    # a prevailing wage check is the employer's, said on the pay run only
    return [
        str(v)
        for k, v in parsed.items()
        if str(k).startswith("note:")
        and not str(k).startswith("note:prevailing_check:")
    ]


def _employer_funds_shown(stub, show) -> list[dict]:
    """A union stub's employer fund lines, unless the company has them off
    (#1654 setting union_stub_employer_funds, on by default). `show` None
    reads the setting through the stub's session; a stub that is not a
    stored row (a test's stand-in) has none to read, and shows them."""
    lines = union_employer_fund_lines(stub)
    if not lines or show is not None:
        return lines if show is not False else []
    from sqlalchemy.orm import object_session
    from sqlalchemy.orm.exc import UnmappedInstanceError

    try:
        db = object_session(stub)
    except UnmappedInstanceError:
        db = None
    if db is None:
        return lines
    from app.services.settings_service import get_setting_raw

    off = (get_setting_raw(db, "union_stub_employer_funds") or "true") == "false"
    return [] if off else lines


def generate_paystub_pdf(
    stub,
    employee,
    pay_run,
    company: dict,
    ytd: dict,
    ytd_stubs=None,
    show_employer_funds: bool | None = None,
) -> bytes:
    """Render an itemized employee pay stub to a PDF.

    `ytd` is a caller-supplied dict of year-to-date totals (keys such as
    gross, net). `ytd_stubs` are the employee's stubs this year up to and
    including this one; each deduction line's YTD is that line summed over
    them, and Total Deductions YTD is every line's (the template used to
    guess a line's YTD from its label, and read a total nothing filled in).

    `show_employer_funds` is whether a union stub lists the employer's fund
    contributions (#1654). Left out, it is the company's setting, read
    through the stub's own session, so a caller need not know of it.
    """
    deductions = _deduction_lines(stub, ytd_stubs)
    total_deductions = sum((d["amount"] for d in deductions), Decimal("0"))
    total_deductions_ytd = None
    if ytd_stubs:
        total_deductions_ytd = _q(
            sum(
                (a for other in ytd_stubs for _k, _l, a in _deduction_items(other)),
                Decimal("0"),
            )
        )
    additions = _addition_lines(stub)
    total_additions = sum((a["amount"] for a in additions), Decimal("0"))

    # A void run's stub says VOID, like a void deposit slip (#432). The run's
    # status may be the enum or its plain value depending on the caller.
    status = getattr(pay_run, "status", None)
    void = getattr(status, "value", status) == "void"

    ctx = {
        "stub": stub,
        "employee": employee,
        "pay_run": pay_run,
        "void": void,
        "company": company or {},
        "ytd": ytd or {},
        "deductions": deductions,
        "total_deductions": _q(total_deductions),
        "total_deductions_ytd": total_deductions_ytd,
        "additions": additions,
        "total_additions": _q(total_additions),
        "gross_pay": _q(stub.gross_pay),
        # a union stub's wage lines by classification and rate (#1654)
        # and any stub's earnings type lines (#1690)
        "union_earnings": _earnings_rows(
            stub,
            union_earning_lines(stub) or _prevailing_earnings(stub),
            ytd or {},
            ytd_stubs,
        ),
        # what it taxed and did not pay in cash (#1729)
        "non_cash": _non_cash_rows(stub, ytd_stubs),
        # its employer fund contributions, by the company's setting (#1654)
        "employer_funds": _employer_funds_shown(stub, show_employer_funds),
        "net_pay": _q(stub.net_pay),
        "regular_hours": _q(stub.regular_hours),
        "overtime_hours": _q(stub.overtime_hours),
        "doubletime_hours": _q(stub.doubletime_hours),
        "total_hours": _q(stub.hours),
        "notes": _stub_notes(stub),
        # a union stub sets its tables tighter so one fits a page with the
        # employer's funds (2.33.1 NEW-315); every other stub prints as it
        # always has
        "union_stub": is_union_stub(stub),
    }
    ctx["total_employer_funds"] = _q(
        sum((f["amount"] for f in ctx["employer_funds"]), Decimal("0"))
    )
    ctx["paper_size"] = paper_size_of(company or {})  # Letter or A4 (#807)
    template = _jinja_env.get_template("paystub_pdf.html")
    html_str = template.render(**ctx)
    return render_pdf(html_str)
