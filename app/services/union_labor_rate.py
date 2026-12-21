"""Union payroll, piece 4 (#1654): the labor rate sheet for change orders.

A general contractor asks each subcontractor for the loaded hourly rate it
will bill for extra work, by classification, at straight time, time and a
half and double time. The sheet is figured from one of a local's rate
sheets and one of the company's own burden setups (UnionLaborRateSetup).
Nothing here reads an employee: no pay, no Social Security number.

Per classification and per column (multiplier m = 1, 1.5, 2, the pay run's
own multipliers in app/services/union_pay.py), top to bottom, each line
rounded to the cent on its own so the printed column adds up as printed:

  Base wage          the resolved wage (union_sheets.resolve_wages) x m.
  Wage funds         a fund taxed as wages then deducted (vacation): a line
                     under the base wage, counted in the taxable wage.
  Union fringes      a line per employer-paid fund with a rate for the
                     classification (union_sheets.fund_cell), by its basis:
                       hours worked     the rate, the same in every column
                                        (times m when the cell is charged
                                        at the overtime multiplier);
                       hours paid       the rate x m;
                       percent of gross the percent of that column's wage
                                        (plus the wage funds when the fund
                                        counts vacation);
                       percent of the straight-time rate
                                        the percent of the straight-time
                                        wage, the same in every column;
                       flat monthly     left off the hourly lines and named
                                        in a note under the table.
                     A cell's flat part per hour is added per hour worked
                     (times m when charged at the overtime multiplier), and
                     a percent that leaves out the foreman premium is taken
                     on the journeyman wage, both as a pay run charges them.
                     Member-paid funds are not a cost: never shown.
  Payroll taxes      Social Security, Medicare, federal and state
                     unemployment: each the setup's percent of the column's
                     taxable wage (base wage + wage funds).
  Workers' comp.     the setup's percent (or the classification's own) of
                     the straight-time taxable wage, the same in every
                     column; of the column's taxable wage when the setup
                     counts the overtime premium.
  Liability ins.     the setup's percent of the taxable wage, or of the
                     taxable wage plus the union fringes.
  Added lines        each dollars per hour, or a percent of the base wage,
                     of the wages plus fringes or of the subtotal so far;
                     times m (dollars) or of the column's base (percent)
                     when it scales, else the straight-time figure.
  Subtotal           the sum of the lines above.
  Overhead           the percent of the subtotal.
  Profit             the percent of the subtotal, or of subtotal + overhead.
  Total              subtotal + overhead + profit.

A percent or amount of zero leaves its line off. A local with no funds
still gives a sheet: wage, taxes, insurance, overhead and profit.
"""

from __future__ import annotations

import io
import json
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.models.union_payroll import (
    UnionClassification,
    UnionLaborRateSetup,
    UnionRateSheet,
)
from app.services import union_sheets
from app.services.accounting import _q
from app.services.union_pay import (
    DOUBLETIME_MULTIPLIER,
    FOREMAN_KINDS,
    OVERTIME_MULTIPLIER,
)

ZERO = Decimal("0")
HUNDRED = Decimal("100")
MULTIPLIERS = (Decimal("1"), OVERTIME_MULTIPLIER, DOUBLETIME_MULTIPLIER)
COLUMNS = (
    {"key": "st", "title": "Straight time", "short": "ST"},
    {"key": "ot", "title": "Time and a half", "short": "1.5x"},
    {"key": "dt", "title": "Double time", "short": "2x"},
)
TAXES = (
    ("ss_percent", "Social Security"),
    ("medicare_percent", "Medicare"),
    ("futa_percent", "Federal unemployment (FUTA)"),
    ("suta_percent", "State unemployment (SUTA)"),
)
GL_BASE_WORDS = {"wages": "wages", "wages_fringes": "wages and fringes"}
ADDED_BASE_WORDS = {
    "base_wage": "the base wage",
    "wages_fringes": "wages and fringes",
    "subtotal": "the subtotal so far",
}
PROFIT_BASE_WORDS = {
    "subtotal": "the subtotal",
    "subtotal_overhead": "the subtotal and overhead",
}


class LaborRateProblem(ValueError):
    """A sentence saying why the sheet or a setup can't be figured."""


def _d(v) -> Decimal:
    if v is None or v == "":
        return ZERO
    return v if isinstance(v, Decimal) else Decimal(str(v))


def pct_words(p) -> str:
    """6.2 -> '6.2%'; 1.45 -> '1.45%'; 10 -> '10%'."""
    n = _d(p).normalize()
    return f"{n:f}%"


def _money(v) -> str:
    return f"${_q(_d(v)):,.2f}"


# ---------------------------------------------------------------------------
# What SlowBooks Pro already knows: the starting figures for the taxes
# ---------------------------------------------------------------------------


def starting_figures(db: Session) -> dict:
    """The payroll tax percents a pay run uses, offered as a new setup's
    starting figures, with the wage bases they stop at. Every one is the
    user's to change: a contractor quotes an agreed rate."""
    from app import config
    from app.services import payroll_service as ps
    from app.services.payroll_documents import employer_block
    from app.services.state_tax import get_engine, state_name

    state = (employer_block(db).get("state") or "").strip().upper()
    year = date.today().year
    engine = get_engine(state or None, year)
    suta_base = getattr(engine, "suta_wage_base", None)
    suta_rate = _d(config.SUTA_RATE) * HUNDRED
    out = {
        "ss_percent": float(ps.SS_RATE * HUNDRED),
        "medicare_percent": float(ps.MEDICARE_RATE * HUNDRED),
        "futa_percent": float(ps.FUTA_EFFECTIVE_RATE * HUNDRED),
        "suta_percent": float(round(suta_rate, 4)),
        "ss_wage_base": float(ps.ss_wage_base(year)),
        "futa_wage_base": float(ps.FUTA_WAGE_BASE),
        "suta_wage_base": float(suta_base) if suta_base else None,
        "state": state or None,
        "state_name": state_name(state) if state else None,
        "year": year,
    }
    notes = [
        f"Social Security {pct_words(out['ss_percent'])} stops at "
        f"${out['ss_wage_base']:,.0f} of a year's wages; Medicare "
        f"{pct_words(out['medicare_percent'])} has no limit.",
        f"Federal unemployment is {pct_words(out['futa_percent'])} after the "
        f"state credit, on the first ${out['futa_wage_base']:,.0f} of each "
        "employee's wages in a year.",
        f"State unemployment {pct_words(out['suta_percent'])} is the rate "
        "pay runs use"
        + (
            f", on the first ${out['suta_wage_base']:,.0f} of wages in "
            f"{out['state_name']}"
            if out["suta_wage_base"] and out["state_name"]
            else ""
        )
        + ".",
        "Unemployment taxes stop at their wage base, so many contractors "
        "quote a lower effective rate. Type the rate you quote.",
    ]
    out["notes"] = notes
    return out


# ---------------------------------------------------------------------------
# Setups
# ---------------------------------------------------------------------------


def _loads(text, default):
    if not text:
        return default
    try:
        got = json.loads(text)
    except ValueError:
        return default
    return got if isinstance(got, type(default)) else default


def wc_overrides(setup: UnionLaborRateSetup) -> dict[int, dict]:
    """{classification id: {"percent": Decimal, "code": str}}"""
    out = {}
    for k, v in _loads(setup.wc_overrides_json, {}).items():
        try:
            cid = int(k)
        except (TypeError, ValueError):
            continue
        if isinstance(v, dict):
            out[cid] = {"percent": _d(v.get("percent")), "code": v.get("code") or ""}
    return out


def extra_lines(setup: UnionLaborRateSetup) -> list[dict]:
    out = []
    for x in _loads(setup.extra_lines_json, []):
        if not isinstance(x, dict) or not x.get("name"):
            continue
        out.append(
            {
                "name": str(x["name"]),
                "kind": x.get("kind") if x.get("kind") == "percent" else "per_hour",
                "amount": _d(x.get("amount")),
                "base": (
                    x.get("base") if x.get("base") in ADDED_BASE_WORDS else "base_wage"
                ),
                "scales": bool(x.get("scales")),
            }
        )
    return out


PERCENT_COLUMNS = (
    "ss_percent",
    "medicare_percent",
    "futa_percent",
    "suta_percent",
    "wc_percent",
    "gl_percent",
    "overhead_percent",
    "profit_percent",
)
PLAIN_COLUMNS = (
    "name",
    "is_default",
    "prepared_for",
    "wc_include_overtime_premium",
    "gl_base",
    "profit_base",
    "notes",
)


def apply_setup(
    db: Session, setup: UnionLaborRateSetup, data: dict, creating: bool = False
) -> None:
    """Write a setup from the API's fields (LaborRateSetupIn or the sent
    part of LaborRateSetupUpdate). On create, a tax percent left out starts
    from starting_figures. Overrides must name classifications on file."""
    if creating:
        start = None
        for key, _label in TAXES:
            if data.get(key) is None:
                start = start or starting_figures(db)
                data[key] = start[key]
    for key in PLAIN_COLUMNS:
        if key in data and data[key] is not None:
            value = data[key]
            if isinstance(value, str) and key in ("prepared_for", "notes"):
                value = value.strip() or None
            setattr(setup, key, value)
        elif key in data and key in ("prepared_for", "notes"):
            setattr(setup, key, None)
    for key in PERCENT_COLUMNS:
        if data.get(key) is not None:
            setattr(setup, key, _d(data[key]))
    if data.get("wc_overrides") is not None:
        ids = [o["classification_id"] for o in data["wc_overrides"]]
        if len(set(ids)) != len(ids):
            raise LaborRateProblem(
                "A classification has two workers' compensation overrides. Keep one."
            )
        known = {
            c.id
            for c in db.query(UnionClassification).filter(
                UnionClassification.id.in_(ids or [0])
            )
        }
        missing = [i for i in ids if i not in known]
        if missing:
            raise LaborRateProblem(
                f"A workers' compensation override names classification "
                f"{missing[0]}, which is not on file."
            )
        setup.wc_overrides_json = (
            json.dumps(
                {
                    str(o["classification_id"]): {
                        "percent": str(_d(o["percent"])),
                        "code": (o.get("code") or "").strip(),
                    }
                    for o in data["wc_overrides"]
                },
                sort_keys=True,
            )
            if data["wc_overrides"]
            else None
        )
    if data.get("extra_lines") is not None:
        setup.extra_lines_json = (
            json.dumps(
                [
                    {
                        "name": x["name"],
                        "kind": x["kind"],
                        "amount": str(_d(x["amount"])),
                        "base": x["base"],
                        "scales": bool(x["scales"]),
                    }
                    for x in data["extra_lines"]
                ]
            )
            if data["extra_lines"]
            else None
        )


def make_default(db: Session, setup: UnionLaborRateSetup) -> None:
    """This setup the default, every other not."""
    for other in db.query(UnionLaborRateSetup).filter(
        UnionLaborRateSetup.id != setup.id, UnionLaborRateSetup.is_default
    ):
        other.is_default = False
    setup.is_default = True


def after_delete(db: Session) -> None:
    """A default deleted: the first setup left by name becomes the default."""
    rest = db.query(UnionLaborRateSetup).order_by(UnionLaborRateSetup.name).all()
    if rest and not any(s.is_default for s in rest):
        rest[0].is_default = True


def default_setup(db: Session) -> Optional[UnionLaborRateSetup]:
    return (
        db.query(UnionLaborRateSetup)
        .order_by(UnionLaborRateSetup.is_default.desc(), UnionLaborRateSetup.name)
        .first()
    )


def setup_json(setup: UnionLaborRateSetup) -> dict:
    return {
        "id": setup.id,
        "name": setup.name,
        "is_default": bool(setup.is_default),
        "prepared_for": setup.prepared_for,
        **{k: float(_d(getattr(setup, k))) for k in PERCENT_COLUMNS},
        "wc_include_overtime_premium": bool(setup.wc_include_overtime_premium),
        "wc_overrides": [
            {
                "classification_id": cid,
                "percent": float(v["percent"]),
                "code": v["code"],
            }
            for cid, v in sorted(wc_overrides(setup).items())
        ],
        "gl_base": setup.gl_base,
        "extra_lines": [
            {**x, "amount": float(x["amount"])} for x in extra_lines(setup)
        ],
        "profit_base": setup.profit_base,
        "notes": setup.notes,
        "last_sheet_id": setup.last_sheet_id,
        "last_sheet_label": setup.last_sheet_label,
        "last_local_name": setup.last_local_name,
        "last_printed_at": (
            setup.last_printed_at.isoformat() if setup.last_printed_at else None
        ),
    }


def remember(setup: UnionLaborRateSetup, report: dict) -> None:
    """The setup remembers the rate sheet it was printed or saved from."""
    setup.last_sheet_id = report["sheet_id"]
    setup.last_sheet_label = report["sheet_label"]
    setup.last_local_name = report["local_name"]
    setup.last_printed_at = datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# The sheet
# ---------------------------------------------------------------------------


def _three(f) -> list[Decimal]:
    return [_q(f(i, m)) for i, m in enumerate(MULTIPLIERS)]


def _add(*cols: list[Decimal]) -> list[Decimal]:
    return [sum((c[i] for c in cols), ZERO) for i in range(3)]


def _line(kind: str, label: str, words: str, amounts: list[Decimal], **extra) -> dict:
    return {"kind": kind, "label": label, "words": words, "amounts": amounts, **extra}


def fund_words(fund, cell) -> str:
    from app.services.union_fund_report import rate_words

    rate = _d(cell.rate)
    if fund.basis == "percent_gross":
        out = f"{pct_words(rate)} of gross"
    elif fund.basis == "percent_straight_rate":
        out = f"{pct_words(rate)} of the straight-time rate"
    elif fund.basis == "hours_paid":
        out = rate_words(fund.basis, rate, None) + " paid"
    else:
        out = rate_words(fund.basis, rate, None) + " worked"
    if cell.flat_amount:
        out += f" + {_money(cell.flat_amount)}/hr"
    if cell.at_overtime_multiplier and fund.basis != "hours_paid":
        out += ", at the overtime multiplier"
    return out


def _fund_line(fund, cell, pct_wage: Decimal, wage_funds: list[Decimal]):
    """A fund's amount per column, as a pay run charges an hour of it."""
    rate = _d(cell.rate)
    flat = _d(cell.flat_amount)
    at_ot = bool(cell.at_overtime_multiplier)
    counts_vacation = (
        fund.percent_includes_vacation and fund.paid_by != "taxed_then_deducted"
    )

    def one(i, m):
        hours = m if at_ot else Decimal("1")
        if fund.basis == "hours_worked":
            part = rate * hours
        elif fund.basis == "hours_paid":
            part = rate * m
        elif fund.basis == "percent_gross":
            base = _q(pct_wage * m) + (wage_funds[i] if counts_vacation else ZERO)
            part = base * rate / HUNDRED
        else:  # percent_straight_rate
            base = pct_wage + (wage_funds[i] if counts_vacation else ZERO)
            part = base * rate / HUNDRED
        return part + flat * hours

    return _three(one)


def _monthly_words(fund, cell) -> str:
    out = f"{_money(cell.rate)} a month for each member"
    if cell.flat_amount:
        out += f", plus {_money(cell.flat_amount)} per hour worked"
    return out


def _classifications(
    db: Session, sheet: UnionRateSheet, wages: dict, class_ids
) -> list[UnionClassification]:
    local_classes = {
        c.id: c
        for c in db.query(UnionClassification).filter(
            UnionClassification.local_id == sheet.local_id
        )
    }
    if class_ids:
        out = []
        for cid in class_ids:
            c = local_classes.get(cid)
            if c is None:
                raise LaborRateProblem(
                    f"Classification {cid} is not one of "
                    f"{sheet.local.name}'s classifications."
                )
            if cid not in wages:
                raise LaborRateProblem(
                    f'{c.name} has no wage on the sheet "{sheet.label}". Leave '
                    "it off, or give it a wage on the sheet."
                )
            if c not in out:
                out.append(c)
        return sorted(out, key=lambda c: (c.sort_order, c.id))
    out = [c for c in local_classes.values() if c.is_active and c.id in wages]
    if not out:
        raise LaborRateProblem(
            f'The sheet "{sheet.label}" gives no active classification a wage, '
            "so there is nothing to put on a labor rate sheet."
        )
    return sorted(out, key=lambda c: (c.sort_order, c.id))


def _journeyman_wage(sheet, wages, fund) -> Decimal:
    found = [
        c for c in sheet.local.classifications if c.kind == "journeyman" and c.is_active
    ]
    if len(found) != 1 or found[0].id not in wages:
        has = "none" if not found else f"{len(found)}"
        why = (
            f"{sheet.local.name} has {has} classifications of the kind journeyman"
            if len(found) != 1
            else f'{found[0].name} has no wage on the sheet "{sheet.label}"'
        )
        raise LaborRateProblem(
            f"The {fund.name} fund is a percent taken on the journeyman wage "
            f"(foreman premium left out), and {why}. Mark exactly one "
            "classification as journeyman with a wage, or count the foreman "
            "premium in the fund."
        )
    return wages[found[0].id]["wage"]


def _classification_block(
    db: Session,
    sheet: UnionRateSheet,
    setup: UnionLaborRateSetup,
    cls: UnionClassification,
    wages: dict,
    funds: list,
    monthly: list,
) -> dict:
    wage = wages[cls.id]["wage"]
    lines: list[dict] = []
    base_wage = _three(lambda i, m: wage * m)
    lines.append(_line("wage", "Base wage", f"{_money(wage)}/hr", base_wage))

    def pct_wage_for(fund):
        if (
            fund.basis in ("percent_gross", "percent_straight_rate")
            and cls.kind in FOREMAN_KINDS
            and not fund.percent_includes_foreman_premium
        ):
            return _journeyman_wage(sheet, wages, fund)
        return wage

    # wage funds (taxed, then deducted) first: a percent fund that counts
    # vacation takes them into its base, as a pay run does
    wage_funds = [ZERO, ZERO, ZERO]
    taxed = [f for f in funds if f.paid_by == "taxed_then_deducted"]
    employer = [f for f in funds if f.paid_by == "employer"]
    for fund in taxed:
        cell = union_sheets.fund_cell(sheet, fund.id, cls.id)
        if cell is None:
            continue
        got = _fund_line(fund, cell, pct_wage_for(fund), wage_funds)
        wage_funds = _add(wage_funds, got)
        lines.append(
            _line("wage_fund", fund.name, fund_words(fund, cell), got, fund_id=fund.id)
        )
    taxable = _add(base_wage, wage_funds)

    fringes = [ZERO, ZERO, ZERO]
    for fund in employer:
        cell = union_sheets.fund_cell(sheet, fund.id, cls.id)
        if cell is None:
            continue
        got = _fund_line(fund, cell, pct_wage_for(fund), wage_funds)
        fringes = _add(fringes, got)
        lines.append(
            _line("fund", fund.name, fund_words(fund, cell), got, fund_id=fund.id)
        )
    monthly_notes = []
    for fund in monthly:
        cell = union_sheets.fund_cell(sheet, fund.id, cls.id)
        if cell is not None:
            monthly_notes.append(
                {
                    "fund": fund.name,
                    "classification": cls.name,
                    "words": _monthly_words(fund, cell),
                }
            )

    for key, label in TAXES:
        p = _d(getattr(setup, key))
        if not p:
            continue
        lines.append(
            _line(
                "tax",
                label,
                f"{pct_words(p)} of wages",
                _three(lambda i, m, p=p: taxable[i] * p / HUNDRED),
            )
        )

    override = wc_overrides(setup).get(cls.id)
    wc = override["percent"] if override else _d(setup.wc_percent)
    if wc:
        with_premium = bool(setup.wc_include_overtime_premium)
        label = "Workers' compensation"
        if override and override["code"]:
            label += f" (class {override['code']})"
        words = f"{pct_words(wc)} of " + (
            "wages" if with_premium else "straight-time wages"
        )
        lines.append(
            _line(
                "workers_comp",
                label,
                words,
                _three(
                    lambda i, m: (taxable[i] if with_premium else taxable[0])
                    * wc
                    / HUNDRED
                ),
            )
        )

    gl = _d(setup.gl_percent)
    if gl:
        gl_base = (
            _add(taxable, fringes) if setup.gl_base == "wages_fringes" else taxable
        )
        lines.append(
            _line(
                "liability",
                "General liability insurance",
                f"{pct_words(gl)} of {GL_BASE_WORDS.get(setup.gl_base, 'wages')}",
                _three(lambda i, m: gl_base[i] * gl / HUNDRED),
            )
        )

    for x in extra_lines(setup):
        if not x["amount"]:
            continue
        so_far = _add(*(ln["amounts"] for ln in lines))
        scales = x["scales"]
        if x["kind"] == "per_hour":
            amt = x["amount"]
            got = _three(lambda i, m, amt=amt: amt * (m if scales else 1))
            words = f"{_money(amt)}/hr" + (
                ", at the overtime multiplier" if scales else ""
            )
        else:
            base = {
                "base_wage": base_wage,
                "wages_fringes": _add(taxable, fringes),
                "subtotal": so_far,
            }[x["base"]]
            p = x["amount"]
            got = _three(
                lambda i, m, p=p, base=base: (base[i] if scales else base[0])
                * p
                / HUNDRED
            )
            words = f"{pct_words(p)} of {ADDED_BASE_WORDS[x['base']]}" + (
                "" if scales else " at straight time"
            )
        lines.append(_line("added", x["name"], words, got))

    subtotal = _add(*(ln["amounts"] for ln in lines))
    oh = _d(setup.overhead_percent)
    overhead = _three(lambda i, m: subtotal[i] * oh / HUNDRED)
    pr = _d(setup.profit_percent)
    profit_base = (
        _add(subtotal, overhead)
        if setup.profit_base == "subtotal_overhead"
        else subtotal
    )
    profit = _three(lambda i, m: profit_base[i] * pr / HUNDRED)
    total = _add(subtotal, overhead, profit)
    tail = [_line("subtotal", "Subtotal (cost)", "", subtotal)]
    if oh:
        tail.append(
            _line("overhead", "Overhead", f"{pct_words(oh)} of the subtotal", overhead)
        )
    if pr:
        tail.append(
            _line(
                "profit",
                "Profit",
                f"{pct_words(pr)} of {PROFIT_BASE_WORDS.get(setup.profit_base, 'the subtotal')}",
                profit,
            )
        )
    tail.append(_line("total", "Total hourly rate", "", total))
    return {
        "classification_id": cls.id,
        "classification": cls.name,
        "kind": cls.kind,
        "wage": wage,
        "lines": lines + tail,
        "total": total,
        "monthly": monthly_notes,
    }


def build(
    db: Session,
    sheet: UnionRateSheet,
    setup: UnionLaborRateSetup,
    class_ids: Optional[Iterable[int]] = None,
    prepared_for: Optional[str] = None,
    project: Optional[str] = None,
    local_words: Optional[str] = None,
    trade_words: Optional[str] = None,
    today: Optional[date] = None,
) -> dict:
    """The labor rate sheet: a block per classification (its lines, each
    with its three column amounts, and the total), the notes for monthly
    funds, and what the heading prints."""
    try:
        wages = union_sheets.resolve_wages(db, sheet)
    except union_sheets.SheetProblem as exc:
        raise LaborRateProblem(str(exc)) from None
    local = sheet.local
    classes = _classifications(db, sheet, wages, list(class_ids or []))
    funds = [
        f
        for f in local.funds
        if f.is_active
        and f.paid_by in ("employer", "taxed_then_deducted")
        and not (f.association_only and not local.association_member)
    ]
    hourly = [f for f in funds if f.basis != "flat_monthly"]
    monthly = [f for f in funds if f.basis == "flat_monthly"]
    blocks = [
        _classification_block(db, sheet, setup, c, wages, hourly, monthly)
        for c in classes
    ]
    notes = _group_monthly([n for b in blocks for n in b.pop("monthly")])
    determination = local.kind == "prevailing_wage"
    if determination:
        # a wage determination prints as its name and number: it is no
        # union's local, and its number is the determination's
        default_local = " ".join(
            p
            for p in (local.name, local.local_number and f"({local.local_number})")
            if p
        )
    else:
        default_local = " ".join(
            p
            for p in (
                local.union_name,
                f"Local {local.local_number}" if local.local_number else None,
            )
            if p
        )
    return {
        "local_id": local.id,
        "local_name": local.name,
        "determination": determination,
        "local_words": (local_words or "").strip() or default_local or local.name,
        "trade_words": (trade_words or "").strip() or (local.trade or ""),
        "sheet_id": sheet.id,
        "sheet_label": sheet.label,
        "effective_from": sheet.effective_from,
        "effective_to": sheet.effective_to,
        "setup_id": setup.id,
        "setup_name": setup.name,
        "prepared_for": (
            prepared_for.strip()
            if prepared_for is not None
            else (setup.prepared_for or "")
        ),
        "project": (project or "").strip(),
        "prepared": today or date.today(),
        "columns": [dict(c) for c in COLUMNS],
        "blocks": blocks,
        "monthly_notes": notes,
    }


def _group_monthly(raw: list[dict]) -> list[dict]:
    """A monthly fund's note, the classifications with the same amount
    together: "Assessment: $25.00 a month for each member (Journeyman,
    Foreman)"."""
    out: list[dict] = []
    for n in raw:
        for o in out:
            if o["fund"] == n["fund"] and o["words"] == n["words"]:
                o["classifications"].append(n["classification"])
                break
        else:
            out.append(
                {
                    "fund": n["fund"],
                    "words": n["words"],
                    "classifications": [n["classification"]],
                }
            )
    for o in out:
        o["text"] = (
            f"{o['fund']}: {o['words']} ({', '.join(o['classifications'])}), "
            "billed by the month, not in the hourly rates above."
        )
    return out


def dates_words(report: dict) -> str:
    start = report["effective_from"].strftime("%m/%d/%Y")
    end = report["effective_to"]
    return (
        f"{start} to {end.strftime('%m/%d/%Y')}"
        if end
        else f"from {start}, with no end"
    )


def as_json(report: dict) -> dict:
    out = {
        k: v
        for k, v in report.items()
        if k not in ("blocks", "effective_from", "effective_to", "prepared")
    }
    out["effective_from"] = report["effective_from"].isoformat()
    out["effective_to"] = (
        report["effective_to"].isoformat() if report["effective_to"] else None
    )
    out["dates_words"] = dates_words(report)
    out["prepared"] = report["prepared"].isoformat()
    out["blocks"] = [
        {
            **{k: v for k, v in b.items() if k not in ("lines", "total", "wage")},
            "wage": float(b["wage"]),
            "total": [float(x) for x in b["total"]],
            "lines": [
                {**ln, "amounts": [float(x) for x in ln["amounts"]]}
                for ln in b["lines"]
            ],
        }
        for b in report["blocks"]
    ]
    return out


def csv_text(report: dict) -> str:
    """A row per classification and line: classification, line, basis,
    the three columns as plain numbers; the monthly funds after, with
    their words and no hourly amounts."""
    from app.services.csv_export import _SafeWriter

    buf = io.StringIO()
    w = _SafeWriter(buf)
    w.writerow(
        [
            "classification",
            "line",
            "kind",
            "basis",
            "straight_time",
            "time_and_a_half",
            "double_time",
        ]
    )
    for b in report["blocks"]:
        for ln in b["lines"]:
            w.writerow(
                [
                    b["classification"],
                    ln["label"],
                    ln["kind"],
                    ln["words"],
                    *[f"{_q(a):.2f}" for a in ln["amounts"]],
                ]
            )
    for n in report["monthly_notes"]:
        for c in n["classifications"]:
            w.writerow([c, n["fund"], "monthly_fund", n["words"], "", "", ""])
    return buf.getvalue()


def file_stem(report: dict) -> list:
    return [
        "Labor-Rate-Sheet",
        report["local_name"],
        report["prepared_for"] or None,
        report["effective_from"].isoformat(),
    ]


def render_html(db: Session, report: dict) -> str:
    """The printed sheet (union_labor_rate.html): portrait, a summary of
    the totals then a block per classification; the footer once, in the
    flow at the end."""
    from app.services.payroll_documents import employer_block
    from app.services.pdf_service import _render
    from app.services.settings_service import get_all_settings

    settings = get_all_settings(db)
    return _render(
        "union_labor_rate.html",
        settings,
        report=report,
        employer=employer_block(db),
        dates_words=dates_words(report),
    )
