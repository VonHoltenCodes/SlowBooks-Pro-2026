"""Union rate sheets (#1654, piece 1): the per-union options registry, a
classification's wage on a sheet, the sheet in force on a day, copy
forward, and the checks that keep a sheet whole.

Pay runs (piece 2) read a sheet through `sheet_in_force`, `resolve_wage`,
`fund_cell` and `sheet_options`; nothing here computes pay.

The sentences raised as `SheetProblem` are the user's to read: the routes
answer them as they are.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.models.payroll import Employee
from app.models.union_payroll import (
    PayStubUnionFund,
    PayStubUnionWage,
    UnionClassification,
    UnionFund,
    UnionFundRate,
    UnionLocal,
    UnionRateSheet,
    UnionSheetExtra,
    UnionWageRow,
)
from app.services.accounting import _q


class SheetProblem(ValueError):
    """A sentence saying why a sheet, a wage or a delete cannot stand."""


# ---------------------------------------------------------------------------
# The per-union options: ONE registry. Each is off by default (absent from
# the sheet's options). Stored on the sheet as JSON, so adding one here
# needs no migration. Piece 1 stores and checks them; pay runs read them.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OptionField:
    key: str
    label: str
    low: float
    high: float
    # a multiplier the pay run can pay: its overtime and double-time
    # buckets are 1.5 and 2 (1 is straight time)
    multiplier: bool = False


# The multipliers a rule may name: the pay run's buckets (regular, overtime
# at 1.5, double time at 2).
RULE_MULTIPLIERS = (1.0, 1.5, 2.0)
WEEKDAYS = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)
MAX_HOLIDAYS = 60


@dataclass(frozen=True)
class SheetOption:
    key: str
    label: str
    # "switch" (on or off), "number" (one number), "group" (named numbers),
    # "weekday" (1 = Monday ... 7 = Sunday), "dates" (a list of days)
    kind: str
    help: str
    low: float = 0
    high: float = 0
    fields: tuple[OptionField, ...] = field(default_factory=tuple)


SHEET_OPTIONS: tuple[SheetOption, ...] = (
    SheetOption(
        "round_partial_hours",
        "Count a partial hour as a full hour when reporting to a fund",
        "switch",
        "A fund report shows 8 hours for 7.25 worked.",
    ),
    SheetOption(
        "no_contribution_hours",
        "Hours that carry deductions but no employer contributions",
        "switch",
        "For hours such as apprentice school days: dues and other "
        "deductions are taken, and no employer fund is charged.",
    ),
    SheetOption(
        "apprentice_advance_by_hours",
        "Apprentice steps advance by hours worked",
        "switch",
        "An apprentice moves to the next step after the hours its wage row "
        "names, instead of on a date.",
    ),
    SheetOption(
        "starts_at_pay_week",
        "The sheet starts with the first pay week that begins on or after its date",
        "switch",
        "For an agreement that changes rates at a pay-week boundary.",
    ),
    SheetOption(
        "daily_minimum_hours",
        "Daily minimum paid hours",
        "number",
        "A day worked is paid at least this many hours.",
        low=0.25,
        high=24,
    ),
    SheetOption(
        "overtime_rule",
        "Overtime rule",
        "group",
        "Hours past a set number in a day or a week, Saturdays, and Sundays "
        "and holidays, each at the multiplier the agreement names. With no "
        "rule, regular, overtime and double-time hours are entered by hand.",
        fields=(
            OptionField("daily_after_hours", "Overtime after hours in a day", 1, 24),
            OptionField(
                "daily_double_after_hours", "Double time after hours in a day", 1, 24
            ),
            OptionField("weekly_after_hours", "Overtime after hours in a week", 1, 168),
            OptionField(
                "overtime_multiplier", "Overtime multiplier", 1, 4, multiplier=True
            ),
            OptionField(
                "saturday_multiplier", "Saturday multiplier", 1, 4, multiplier=True
            ),
            OptionField(
                "sunday_holiday_multiplier",
                "Sunday and holiday multiplier",
                1,
                4,
                multiplier=True,
            ),
        ),
    ),
    SheetOption(
        "week_starts_on",
        "The pay week starts on",
        "weekday",
        "The day a pay week begins, for a weekly overtime rule and for a sheet "
        "that starts at a pay week. Monday when not set.",
        low=1,
        high=7,
    ),
    SheetOption(
        "holidays",
        "Holidays",
        "dates",
        "The days the agreement pays as holidays, at the Sunday and holiday "
        "multiplier of the overtime rule. One date per line.",
    ),
)
OPTIONS_BY_KEY = {o.key: o for o in SHEET_OPTIONS}


def options_registry() -> list[dict]:
    """The registry as the page draws it."""
    return [
        {
            "key": o.key,
            "label": o.label,
            "kind": o.kind,
            "help": o.help,
            "low": o.low if o.kind in ("number", "weekday") else None,
            "high": o.high if o.kind in ("number", "weekday") else None,
            "fields": [
                {
                    "key": f.key,
                    "label": f.label,
                    "low": f.low,
                    "high": f.high,
                    "choices": list(RULE_MULTIPLIERS) if f.multiplier else None,
                }
                for f in o.fields
            ],
            "weekdays": list(WEEKDAYS) if o.kind == "weekday" else None,
        }
        for o in SHEET_OPTIONS
    ]


def _number(value, label: str, low: float, high: float) -> Optional[float]:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise SheetProblem(f"{label} takes a number.")
    try:
        n = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise SheetProblem(f"{label} takes a number.") from None
    if not n.is_finite() or n < Decimal(str(low)) or n > Decimal(str(high)):
        raise SheetProblem(f"{label} must be from {low:g} to {high:g}.")
    if n != n.quantize(Decimal("0.01")):
        raise SheetProblem(f"{label} takes at most two decimal places.")
    return float(n)


def clean_options(raw) -> dict:
    """The options as stored: only the ones turned on, each checked against
    the registry. An unknown name or a value out of range is refused."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise SheetProblem("The sheet's options must be a set of named switches.")
    out: dict = {}
    for key, value in raw.items():
        opt = OPTIONS_BY_KEY.get(key)
        if opt is None:
            known = ", ".join(OPTIONS_BY_KEY)
            raise SheetProblem(
                f'"{key}" is not an option a sheet has. The options are {known}.'
            )
        if opt.kind == "switch":
            if value in (None, False):
                continue
            if value is not True:
                raise SheetProblem(f"{opt.label} is on (true) or off (false).")
            out[key] = True
        elif opt.kind == "number":
            n = _number(value, opt.label, opt.low, opt.high)
            if n is not None:
                out[key] = n
        elif opt.kind == "weekday":
            n = _number(value, opt.label, opt.low, opt.high)
            if n is not None:
                if n != int(n):
                    raise SheetProblem(
                        f"{opt.label} is a day of the week, 1 (Monday) to 7 (Sunday)."
                    )
                out[key] = int(n)
        elif opt.kind == "dates":
            days = _dates(value, opt.label)
            if days:
                out[key] = days
        else:  # group
            if value in (None, False):
                continue
            if not isinstance(value, dict):
                raise SheetProblem(f"{opt.label} takes its named numbers.")
            known_fields = {f.key: f for f in opt.fields}
            group = {}
            for fkey, fval in value.items():
                f = known_fields.get(fkey)
                if f is None:
                    raise SheetProblem(
                        f'"{fkey}" is not part of the {opt.label.lower()}. It has '
                        + ", ".join(known_fields)
                        + "."
                    )
                n = _number(fval, f.label, f.low, f.high)
                if n is not None and f.multiplier and n not in RULE_MULTIPLIERS:
                    raise SheetProblem(
                        f"{f.label} is {n:g}, and a pay run pays hours at straight "
                        "time (1), overtime (1.5) or double time (2) only. Enter "
                        "1, 1.5 or 2."
                    )
                if n is not None:
                    group[fkey] = n
            if key == "overtime_rule":
                _check_rule(group)
            if group:
                out[key] = group
    return out


def _dates(value, label: str) -> list:
    """A list of days, from a list or from text with one date per line
    (or separated by commas), as sorted ISO dates without repeats."""
    if value in (None, False, ""):
        return []
    if isinstance(value, str):
        parts = [p.strip() for p in value.replace(",", "\n").splitlines()]
    elif isinstance(value, (list, tuple)):
        parts = [str(p).strip() for p in value]
    else:
        raise SheetProblem(f"{label} takes a list of dates.")
    days = set()
    for p in parts:
        if not p:
            continue
        try:
            days.add(date.fromisoformat(p))
        except ValueError:
            raise SheetProblem(
                f'{label}: "{p[:20]}" is not a date. Enter each as YYYY-MM-DD.'
            ) from None
    if len(days) > MAX_HOLIDAYS:
        raise SheetProblem(f"{label} takes at most {MAX_HOLIDAYS} days.")
    return [d.isoformat() for d in sorted(days)]


def _check_rule(group: dict) -> None:
    """An overtime rule that holds together: double time in a day starts at
    or after overtime does."""
    ot = group.get("daily_after_hours")
    dt = group.get("daily_double_after_hours")
    if ot is not None and dt is not None and dt < ot:
        raise SheetProblem(
            f"Double time after {dt:g} hours in a day comes before overtime "
            f"after {ot:g}. Double time starts at or after overtime does."
        )


def sheet_options(sheet: UnionRateSheet) -> dict:
    """The options turned on for a sheet (an empty dict when none)."""
    if not sheet.options_json:
        return {}
    try:
        stored = json.loads(sheet.options_json)
    except ValueError:
        return {}
    return stored if isinstance(stored, dict) else {}


def store_options(sheet: UnionRateSheet, raw) -> None:
    cleaned = clean_options(raw)
    sheet.options_json = json.dumps(cleaned, sort_keys=True) if cleaned else None


# ---------------------------------------------------------------------------
# Wages
# ---------------------------------------------------------------------------


def _class_name(db: Session, class_id: int) -> str:
    c = db.get(UnionClassification, class_id)
    return c.name if c else f"classification {class_id}"


def resolve_wages(db: Session, sheet: UnionRateSheet) -> dict[int, dict]:
    """Every classification's wage on the sheet in dollars, by
    classification id: {"wage": Decimal, "second_wage": Decimal or None}.
    A percent_of or dollars_over row follows its base; a loop is refused
    with the classifications named. Each step rounds to the cent, as a
    printed sheet does."""
    rows = {w.classification_id: w for w in sheet.wages}
    done: dict[int, dict] = {}

    def walk(cid: int, path: list[int]) -> dict:
        if cid in done:
            return done[cid]
        if cid in path:
            loop = path[path.index(cid) :] + [cid]
            names = " → ".join(_class_name(db, c) for c in loop)
            raise SheetProblem(
                f"These wages are figured from each other in a circle: {names}. "
                "One of them needs an amount of its own."
            )
        row = rows.get(cid)
        if row is None:
            raise SheetProblem(
                f"{_class_name(db, cid)} has no wage on this sheet, and "
                + "another classification is figured from it."
            )
        value = Decimal(str(row.value or 0))
        second = Decimal(str(row.second_wage)) if row.second_wage is not None else None
        if row.method == "amount":
            out = {
                "wage": _q(value),
                "second_wage": _q(second) if second is not None else None,
            }
        else:
            base = walk(row.base_classification_id, path + [cid])
            if row.method == "percent_of":
                wage = _q(base["wage"] * value / Decimal(100))
                derived = (
                    _q(base["second_wage"] * value / Decimal(100))
                    if base["second_wage"] is not None
                    else None
                )
            else:  # dollars_over
                wage = _q(base["wage"] + value)
                derived = (
                    _q(base["second_wage"] + value)
                    if base["second_wage"] is not None
                    else None
                )
            out = {
                "wage": wage,
                "second_wage": _q(second) if second is not None else derived,
            }
        done[cid] = out
        return out

    for cid in rows:
        walk(cid, [])
    return done


def resolve_wage(
    db: Session, sheet: UnionRateSheet, classification_id: int, second: bool = False
) -> Optional[Decimal]:
    """One classification's wage on the sheet in dollars (the shift or
    off-hours wage with `second`); None when the sheet gives it none."""
    rows = {w.classification_id for w in sheet.wages}
    if classification_id not in rows:
        return None
    got = resolve_wages(db, sheet)[classification_id]
    return got["second_wage"] if second else got["wage"]


def fund_cell(
    sheet: UnionRateSheet, fund_id: int, classification_id: Optional[int]
) -> Optional[UnionFundRate]:
    """The cell that applies: the classification's own, else the fund's
    default on the sheet, else None ("none" for that classification). A
    cell whose rate and flat part are both zero is also none."""
    own = default = None
    for cell in sheet.fund_rates:
        if cell.fund_id != fund_id:
            continue
        if cell.classification_id is None:
            default = cell
        elif cell.classification_id == classification_id:
            own = cell
    cell = own or default
    if cell is None:
        return None
    if not Decimal(str(cell.rate or 0)) and not Decimal(str(cell.flat_amount or 0)):
        return None
    return cell


# ---------------------------------------------------------------------------
# Dates: in force, overlap, copy forward
# ---------------------------------------------------------------------------

_FAR = date.max


def _end(sheet: UnionRateSheet) -> date:
    return sheet.effective_to or _FAR


def week_starts_on(sheet: Optional[UnionRateSheet]) -> int:
    """The day a sheet's pay week begins, 1 (Monday) to 7 (Sunday): its
    `week_starts_on` option, Monday when not set."""
    if sheet is None:
        return 1
    try:
        n = int(sheet_options(sheet).get("week_starts_on") or 1)
    except (TypeError, ValueError):
        return 1
    return n if 1 <= n <= 7 else 1


def week_start(day: date, starts_on: int) -> date:
    """The first day of the pay week `day` falls in."""
    return day - timedelta(days=(day.weekday() - (starts_on - 1)) % 7)


def takes_over(sheet: UnionRateSheet) -> date:
    """The day a sheet's rates begin: its date, or, with the option
    "starts_at_pay_week", the first pay week that begins on or after it."""
    if not sheet_options(sheet).get("starts_at_pay_week"):
        return sheet.effective_from
    first = week_start(sheet.effective_from, week_starts_on(sheet))
    return first if first == sheet.effective_from else first + timedelta(days=7)


def sheet_in_force(
    db: Session, local_id: int, on_date: date, at_time: Optional[time] = None
) -> Optional[UnionRateSheet]:
    """The local's sheet in force on `on_date`. On the day a sheet with a
    start hour takes over, the earlier sheet runs until that hour: with
    `at_time` before it the earlier sheet answers, at or after it the new
    one; with no time given, the sheet that starts that day answers.

    A sheet with "starts_at_pay_week" takes over with the first pay week
    that begins on or after its date (`takes_over`); until then the sheet
    that ran up to its date runs on."""
    candidates = (
        db.query(UnionRateSheet)
        .filter(
            UnionRateSheet.local_id == local_id,
            UnionRateSheet.effective_from <= on_date,
        )
        .order_by(UnionRateSheet.effective_from.desc())
        .all()
    )
    live = []
    handover: Optional[date] = None
    for s in candidates:
        ends = _end(s)
        runs_on = handover is not None and ends >= handover - timedelta(days=1)
        if ends < on_date and not runs_on:
            continue
        if takes_over(s) > on_date:
            # its pay week has not begun: the sheet before it runs on
            handover = s.effective_from
            continue
        live.append(s)
    if not live:
        return None
    newest = live[0]
    if (
        at_time is not None
        and newest.effective_from == on_date
        and newest.effective_from_time is not None
        and at_time < newest.effective_from_time
        and len(live) > 1
    ):
        return live[1]
    return newest


def _overlaps(a_from, a_time, a_to, b_from, b_time, b_to) -> bool:
    """Two date ranges share a day. Sharing only the day the later one
    starts at an hour is a hand-over, not an overlap."""
    a_to = a_to or _FAR
    b_to = b_to or _FAR
    if a_from > b_to or b_from > a_to:
        return False
    # the one shared day is the later sheet's first, and it starts at an hour
    if a_from > b_from and b_to == a_from and a_time is not None:
        return False
    if b_from > a_from and a_to == b_from and b_time is not None:
        return False
    return True


def check_dates(
    db: Session,
    local_id: int,
    effective_from: date,
    effective_from_time: Optional[time],
    effective_to: Optional[date],
    ignore_id: Optional[int] = None,
) -> None:
    if effective_to is not None and effective_to < effective_from:
        raise SheetProblem("A sheet can't end before it starts.")
    others = db.query(UnionRateSheet).filter(UnionRateSheet.local_id == local_id)
    for s in others:
        if s.id == ignore_id:
            continue
        if _overlaps(
            effective_from,
            effective_from_time,
            effective_to,
            s.effective_from,
            s.effective_from_time,
            s.effective_to,
        ):
            ends = (
                f"to {s.effective_to.isoformat()}" if s.effective_to else "with no end"
            )
            raise SheetProblem(
                f'These dates overlap the sheet "{s.label}", in force from '
                f"{s.effective_from.isoformat()} {ends}. Give this sheet dates "
                "of its own, or end the other one first."
            )


def copy_forward(
    db: Session,
    source: UnionRateSheet,
    effective_from: date,
    effective_from_time: Optional[time] = None,
    label: Optional[str] = None,
) -> UnionRateSheet:
    """A new sheet for the same local from `source`, from a new date, with
    every wage row, cell, extra and option copied. The source ends the day
    before (the same day when the new one starts at an hour) unless it
    already ends earlier."""
    if effective_from <= source.effective_from:
        raise SheetProblem(
            "The new sheet must start after the one it is copied from, which "
            f"starts {source.effective_from.isoformat()}."
        )
    close_on = (
        effective_from
        if effective_from_time is not None
        else effective_from - timedelta(days=1)
    )
    old_end = source.effective_to
    if old_end is None or old_end > close_on:
        source.effective_to = close_on
    # the new sheet runs to the next sheet after it, or stays open
    later = (
        db.query(UnionRateSheet)
        .filter(
            UnionRateSheet.local_id == source.local_id,
            UnionRateSheet.effective_from > effective_from,
        )
        .order_by(UnionRateSheet.effective_from)
        .first()
    )
    new_to = None
    if later is not None:
        new_to = later.effective_from
        if later.effective_from_time is None:
            new_to -= timedelta(days=1)
    try:
        check_dates(
            db,
            source.local_id,
            effective_from,
            effective_from_time,
            new_to,
            ignore_id=None,
        )
    except SheetProblem:
        source.effective_to = old_end
        raise
    new = UnionRateSheet(
        local_id=source.local_id,
        label=(label or source.label).strip(),
        effective_from=effective_from,
        effective_from_time=effective_from_time,
        effective_to=new_to,
        counties=source.counties,
        notes=source.notes,
        options_json=source.options_json,
    )
    db.add(new)
    db.flush()
    for w in source.wages:
        db.add(
            UnionWageRow(
                sheet_id=new.id,
                classification_id=w.classification_id,
                method=w.method,
                value=w.value,
                base_classification_id=w.base_classification_id,
                second_wage=w.second_wage,
                advance_after_hours=w.advance_after_hours,
                advance_to_classification_id=w.advance_to_classification_id,
            )
        )
    for c in source.fund_rates:
        db.add(
            UnionFundRate(
                sheet_id=new.id,
                fund_id=c.fund_id,
                classification_id=c.classification_id,
                rate=c.rate,
                flat_amount=c.flat_amount,
                at_overtime_multiplier=c.at_overtime_multiplier,
            )
        )
    for x in source.extras:
        db.add(
            UnionSheetExtra(
                sheet_id=new.id,
                name=x.name,
                kind=x.kind,
                amount=x.amount,
                taxable=x.taxable,
                sort_order=x.sort_order,
            )
        )
    db.flush()
    return new


def reopen_before(db: Session, sheet: UnionRateSheet) -> None:
    """A sheet is being deleted: the sheet that ended where it took over
    runs on through the dates the deleted one had."""
    handover = (
        sheet.effective_from
        if sheet.effective_from_time is not None
        else sheet.effective_from - timedelta(days=1)
    )
    for s in db.query(UnionRateSheet).filter(
        UnionRateSheet.local_id == sheet.local_id, UnionRateSheet.id != sheet.id
    ):
        if s.effective_to == handover and s.effective_from < sheet.effective_from:
            s.effective_to = sheet.effective_to


# ---------------------------------------------------------------------------
# The grid: wage rows and cells, checked as a whole
# ---------------------------------------------------------------------------


def replace_grid(
    db: Session, sheet: UnionRateSheet, wages: Iterable[dict], cells: Iterable[dict]
) -> None:
    """Replace the sheet's wage rows and cells. Every classification and
    fund must be the sheet's local's; a wage figured from another names a
    classification with a wage on the sheet, and no loop."""
    classes = {
        c.id: c
        for c in db.query(UnionClassification).filter(
            UnionClassification.local_id == sheet.local_id
        )
    }
    funds = {
        f.id: f
        for f in db.query(UnionFund).filter(UnionFund.local_id == sheet.local_id)
    }
    wages = list(wages)
    cells = list(cells)

    def need_class(cid, what):
        if cid not in classes:
            raise SheetProblem(
                f"{what} names classification {cid}, which is not one of this "
                "local's classifications."
            )
        return classes[cid]

    seen = set()
    for w in wages:
        c = need_class(w["classification_id"], "A wage row")
        if c.id in seen:
            raise SheetProblem(f"{c.name} has two wage rows. Keep one.")
        seen.add(c.id)
        base = w.get("base_classification_id")
        if w["method"] == "amount":
            if base is not None:
                raise SheetProblem(
                    f"{c.name}'s wage is an amount, so it is figured from no "
                    "other classification."
                )
        else:
            if base is None:
                how = "a percent of" if w["method"] == "percent_of" else "dollars over"
                raise SheetProblem(
                    f"{c.name}'s wage is {how} another classification: choose which."
                )
            need_class(base, f"{c.name}'s wage")
            if base == c.id:
                raise SheetProblem(f"{c.name}'s wage can't be figured from itself.")
        to = w.get("advance_to_classification_id")
        hours = w.get("advance_after_hours")
        if (to is None) != (hours is None):
            raise SheetProblem(
                f"{c.name}'s step needs both the hours and the classification "
                "it advances to, or neither."
            )
        if to is not None:
            need_class(to, f"{c.name}'s step")
            if to == c.id:
                raise SheetProblem(f"{c.name} can't advance to itself.")
    cell_keys = set()
    for cell in cells:
        fund = funds.get(cell["fund_id"])
        if fund is None:
            raise SheetProblem(
                f"A rate names fund {cell['fund_id']}, which is not one of this "
                "local's funds."
            )
        cid = cell.get("classification_id")
        if cid is not None:
            need_class(cid, f"The {fund.name} rate")
        key = (fund.id, cid)
        if key in cell_keys:
            who = classes[cid].name if cid is not None else "every classification"
            raise SheetProblem(f"{fund.name} has two rates for {who}. Keep one.")
        cell_keys.add(key)
        if fund.basis in ("percent_gross", "percent_straight_rate"):
            if Decimal(str(cell.get("rate") or 0)) > 100:
                raise SheetProblem(
                    f"{fund.name} is a percent, so its rate can't be over 100."
                )

    for w in list(sheet.wages):
        sheet.wages.remove(w)
    for cell in list(sheet.fund_rates):
        sheet.fund_rates.remove(cell)
    db.flush()
    for w in wages:
        sheet.wages.append(UnionWageRow(**w))
    for cell in cells:
        sheet.fund_rates.append(UnionFundRate(**cell))
    db.flush()
    # every wage must come out to dollars
    resolve_wages(db, sheet)


def replace_extras(db: Session, sheet: UnionRateSheet, extras: Iterable[dict]) -> None:
    """Replace the sheet's extras. An extra sent with its `id` is changed in
    place, so the time entries that chose it keep it; one left out is
    deleted (an entry that chose it is refused by the pay run in a
    sentence)."""
    extras = list(extras)
    keep = {x.get("id") for x in extras if x.get("id") is not None}
    mine = {x.id: x for x in sheet.extras}
    for xid in keep:
        if xid not in mine:
            raise SheetProblem(
                f"Extra {xid} is not one of this sheet's premiums or allowances."
            )
    for x in list(sheet.extras):
        if x.id not in keep:
            sheet.extras.remove(x)
    db.flush()
    for i, x in enumerate(extras):
        data = dict(x)
        xid = data.pop("id", None)
        data.setdefault("sort_order", (i + 1) * 10)
        if xid is not None:
            for k, v in data.items():
                setattr(mine[xid], k, v)
        else:
            sheet.extras.append(UnionSheetExtra(**data))
    db.flush()


# ---------------------------------------------------------------------------
# What is in use (a delete is refused; deactivating is allowed)
# ---------------------------------------------------------------------------


def _n(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def local_in_use(db: Session, local: UnionLocal) -> Optional[str]:
    employees = db.query(Employee).filter(Employee.union_local_id == local.id).count()
    sheets = (
        db.query(UnionRateSheet).filter(UnionRateSheet.local_id == local.id).count()
    )
    parts = []
    if employees:
        parts.append(
            _n(employees, "employee has", "employees have") + " it as home local"
        )
    if sheets:
        parts.append(_n(sheets, "rate sheet is", "rate sheets are") + " entered for it")
    if not parts:
        return None
    return (
        f"{local.name} can't be deleted: "
        + " and ".join(parts)
        + ". Mark it inactive instead; it stays for history."
    )


def classification_in_use(db: Session, c: UnionClassification) -> Optional[str]:
    from sqlalchemy import or_

    employees = (
        db.query(Employee).filter(Employee.union_classification_id == c.id).count()
    )
    wages = (
        db.query(UnionWageRow)
        .filter(
            or_(
                UnionWageRow.classification_id == c.id,
                UnionWageRow.base_classification_id == c.id,
                UnionWageRow.advance_to_classification_id == c.id,
            )
        )
        .count()
    )
    cells = (
        db.query(UnionFundRate).filter(UnionFundRate.classification_id == c.id).count()
    )
    from app.models.time_entries import TimeEntry

    entries = (
        db.query(TimeEntry).filter(TimeEntry.union_classification_id == c.id).count()
    )
    paid = (
        db.query(PayStubUnionWage)
        .filter(PayStubUnionWage.classification_id == c.id)
        .count()
        + db.query(PayStubUnionFund)
        .filter(PayStubUnionFund.classification_id == c.id)
        .count()
    )
    parts = []
    if employees:
        parts.append(_n(employees, "employee works", "employees work") + " in it")
    if wages or cells:
        parts.append("a rate sheet gives it a wage or a fund rate")
    if entries:
        parts.append(_n(entries, "time entry names", "time entries name") + " it")
    if paid:
        parts.append("pay stubs were paid in it")
    if not parts:
        return None
    return (
        f"{c.name} can't be deleted: "
        + " and ".join(parts)
        + ". Mark it inactive instead; it stays for history."
    )


def fund_in_use(db: Session, f: UnionFund) -> Optional[str]:
    cells = db.query(UnionFundRate).filter(UnionFundRate.fund_id == f.id).count()
    charged = (
        db.query(PayStubUnionFund).filter(PayStubUnionFund.fund_id == f.id).count()
    )
    if not cells and not charged:
        return None
    why = "a rate sheet gives it a rate" if cells else "pay stubs were charged to it"
    return (
        f"{f.name} can't be deleted: {why}. Mark it inactive instead; it stays "
        "for history."
    )


def sheet_in_use(db: Session, sheet: UnionRateSheet) -> Optional[str]:
    """A sheet pay stubs were paid or charged from stays: the stubs name it."""
    paid = (
        db.query(PayStubUnionWage).filter(PayStubUnionWage.sheet_id == sheet.id).count()
        + db.query(PayStubUnionFund)
        .filter(PayStubUnionFund.sheet_id == sheet.id)
        .count()
    )
    if not paid:
        return None
    return (
        f'The sheet "{sheet.label}" can\'t be deleted: pay stubs were paid or '
        "charged from it. Give it an end date instead; it stays for history."
    )
