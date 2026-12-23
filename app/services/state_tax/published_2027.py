# ============================================================================
# A waiting state's published 2027 figures, used with its 2026 tables (#1392).
# ----------------------------------------------------------------------------
# A state whose 2027 tables are not complete refuses a 2027 pay date until a
# person chooses to figure it with its 2026 tables (#1590). Such a run takes
# the 2027 figures the state HAS published (tables_2027.VERIFIED_2027) in
# place of the matching 2026 ones; everything else stays 2026's.
#
# Every recorded figure is in exactly one of two lists here:
#   APPLIED_2027        the one 2026 figure it replaces, and its name on the run
#   RECORDED_ONLY_2027  why it replaces nothing
# Nothing is worked out from a figure. One that depends on something SlowBooks
# Pro does not know is recorded only. An item that starts in 2027 is figured
# when the state has published the whole of it (Maryland's FAMLI), as a new
# item beside the 2026 ones. tests/test_payroll_published_2027_figures_1392.py fails for a
# figure in neither list.
# ============================================================================

from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import Decimal

from app.services.state_tax.base import StateEngine
from app.services.state_tax.oregon import OR_YEARS, OregonEngine
from app.services.state_tax.table_engine import TableEngine
from app.services.state_tax.tables import STATES, OtherItem
from app.services.state_tax.tables_2027 import VERIFIED_2027

WEEKS = Decimal("52")
# The 2027 Social Security wage base, as the complete 2027 tables hold it
# (tables_2027.SS_BASE_2027_SOURCE); a test holds it to payroll's own.
SS_BASE_2027 = Decimal(192300)


@dataclass(frozen=True)
class Applied:
    """A recorded figure that replaces one 2026 figure. `words` name it on
    the run. `read` and `put` get and replace the 2026 figure in the state's
    tables (a StateSpec, or Oregon's year table)."""

    words: str
    read: Callable
    put: Callable
    percent: bool = False
    # part of the state's income tax, which follows the withholding state;
    # the rest (unemployment, disability, leave) follows the work state
    income_tax: bool = False
    # said in the State withholding guide beside the figure
    remark: str = ""
    # what a run says once for several figures that are one table (the rows
    # of a withholding chart), in place of naming each
    said_as: str = ""

    def value_words(self, value: Decimal) -> str:
        if self.percent:
            return f"{(value * 100).normalize():f}%"
        return f"${value:,.0f}" if value == int(value) else f"${value:,.2f}"

    def said(self, value: Decimal) -> str:
        return self.said_as or f"{self.words} {self.value_words(value)}"


def _field(name: str, words: str, **kw) -> Applied:
    """One figure held under its own name."""

    def read(tables):
        return tables[name] if isinstance(tables, dict) else getattr(tables, name)

    def put(tables, value):
        if isinstance(tables, dict):
            return {**tables, name: value}
        return replace(tables, **{name: value})

    return Applied(words, read, put, **kw)


def _suta() -> Applied:
    return _field("suta_wage_base", "unemployment wage base")


def _item(label: str, part: str, words: str, per_year: Decimal = Decimal(1), **kw):
    """The rate or the wage base of one named item. `per_year` is how many
    of the state's periods the table's annual wage base holds."""

    def read(spec):
        [found] = [
            i for i in (*spec.employee_items, *spec.employer_items) if i.label == label
        ]
        return getattr(found, part) / per_year

    def put(spec, value):
        def swap(items):
            return tuple(
                replace(i, **{part: value * per_year}) if i.label == label else i
                for i in items
            )

        return replace(
            spec,
            employee_items=swap(spec.employee_items),
            employer_items=swap(spec.employer_items),
        )

    return Applied(words, read, put, **kw)


def _new_item(label: str, side: str, wage_base: Decimal, words: str, **kw) -> Applied:
    """The rate of an item that starts in 2027: the state has published the
    whole of it (who pays, the rate, the wages it is taken on, the day it
    starts), and the 2026 table has no such item. `read` gives None for a
    table without it, and `put` of None takes it out again."""

    def read(spec):
        found = [i for i in getattr(spec, side) if i.label == label]
        return found[0].rate if found else None

    def put(spec, value):
        kept = tuple(i for i in getattr(spec, side) if i.label != label)
        if value is not None:
            kept += (OtherItem(label, value, wage_base),)
        return replace(spec, **{side: kept})

    return Applied(words, read, put, percent=True, **kw)


def _bracket_rate(lower: Decimal, words: str) -> Applied:
    """The rate of the bracket that starts at `lower`, the same for every
    filing status."""

    def read(spec):
        [rate] = {r for rows in spec.brackets.values() for lo, r in rows if lo == lower}
        return rate

    def put(spec, value):
        return replace(
            spec,
            brackets={
                status: [(lo, value if lo == lower else r) for lo, r in rows]
                for status, rows in spec.brackets.items()
            },
        )

    return Applied(words, read, put, percent=True, income_tax=True)


def _zero_bracket(statuses: tuple[str, ...], words: str, said_as: str = "") -> Applied:
    """The wages no income tax is taken on (the first row's "More than"
    amount of a state's chart), for the filing statuses that use the chart.
    The table holds its brackets from that amount up, so the other rows'
    printed amounts stay where they are when it moves."""

    def read(spec):
        [amount] = {spec.std_deduction[s] for s in statuses}
        return amount

    def put(spec, value):
        moved = read(spec) - value
        return replace(
            spec,
            std_deduction={**spec.std_deduction, **dict.fromkeys(statuses, value)},
            brackets={
                status: (
                    [(lo if lo == 0 else lo + moved, r) for lo, r in rows]
                    if status in statuses
                    else rows
                )
                for status, rows in spec.brackets.items()
            },
        )

    return Applied(words, read, put, income_tax=True, said_as=said_as)


def _bracket_from(
    statuses: tuple[str, ...], row: int, words: str, said_as: str = ""
) -> Applied:
    """The "More than" amount of one later row of the chart (row 1 is the
    second row), as the state prints it: wages before the zero bracket is
    taken off."""

    def read(spec):
        [amount] = {spec.brackets[s][row][0] + spec.std_deduction[s] for s in statuses}
        return amount

    def put(spec, value):
        return replace(
            spec,
            brackets={
                status: (
                    [
                        (value - spec.std_deduction[status] if i == row else lo, r)
                        for i, (lo, r) in enumerate(rows)
                    ]
                    if status in statuses
                    else rows
                )
                for status, rows in spec.brackets.items()
            },
        )

    return Applied(words, read, put, income_tax=True, said_as=said_as)


_RI_TDI = "RI Temporary Disability Insurance"
_MN_CHART = "2027 income tax withholding chart"

APPLIED_2027: dict[tuple[str, str], Applied] = {
    ("DE", "suta_wage_base"): _suta(),
    ("GA", "suta_wage_base"): _suta(),
    # the 2026 table holds the weekly wage base x 52 ($1,500.21 x 52), so the
    # weekly figure published for 2027 is held the same way
    ("HI", "tdi_weekly_wage_base"): _item(
        "HI Temporary Disability Insurance",
        "wage_base",
        "Temporary Disability Insurance weekly wage base",
        per_year=WEEKS,
    ),
    ("LA", "flat_rate"): _field(
        "flat_rate", "income tax rate", percent=True, income_tax=True
    ),
    ("LA", "suta_wage_base"): _suta(),
    ("MA", "suta_wage_base"): _suta(),
    ("MD", "suta_wage_base"): _suta(),
    # New on 2027-01-01, and published whole: 0.9% of wages up to the Social
    # Security wage base, half from each side (tables_2027.VERIFIED_2027).
    ("MD", "famli_employee_rate"): _new_item(
        "MD FAMLI (employee)",
        "employee_items",
        SS_BASE_2027,
        "family and medical leave (FAMLI) employee rate",
    ),
    ("MD", "famli_employer_rate"): _new_item(
        "MD FAMLI (employer)",
        "employer_items",
        SS_BASE_2027,
        "family and medical leave (FAMLI) employer rate",
        remark="Employers with fewer than 15 employees, in Maryland and outside it together, owe no employer share.",
    ),
    ("MN", "paid_leave_employee_rate"): _item(
        "MN Paid Leave (employee)", "rate", "Paid Leave employee rate", percent=True
    ),
    ("MN", "withholding_allowance"): _field(
        "exemption", "amount per withholding allowance", income_tax=True
    ),
    ("MN", "single_zero_bracket"): _zero_bracket(
        ("single", "head_of_household"), "single: no income tax on the first", _MN_CHART
    ),
    ("MN", "single_over_2"): _bracket_from(
        ("single", "head_of_household"), 1, "single: 6.80% over", _MN_CHART
    ),
    ("MN", "single_over_3"): _bracket_from(
        ("single", "head_of_household"), 2, "single: 7.85% over", _MN_CHART
    ),
    ("MN", "single_over_4"): _bracket_from(
        ("single", "head_of_household"), 3, "single: 9.85% over", _MN_CHART
    ),
    ("MN", "married_zero_bracket"): _zero_bracket(
        ("married",), "married: no income tax on the first", _MN_CHART
    ),
    ("MN", "married_over_2"): _bracket_from(
        ("married",), 1, "married: 6.80% over", _MN_CHART
    ),
    ("MN", "married_over_3"): _bracket_from(
        ("married",), 2, "married: 7.85% over", _MN_CHART
    ),
    ("MN", "married_over_4"): _bracket_from(
        ("married",), 3, "married: 9.85% over", _MN_CHART
    ),
    ("MS", "rate_over_10000"): _bracket_rate(
        Decimal(10000), "income tax rate on taxable income over $10,000,"
    ),
    ("ND", "suta_wage_base"): _suta(),
    ("OR", "paid_leave_wage_cap"): _field(
        "paid_leave_wage_cap", "Paid Leave wage limit"
    ),
    ("OR", "suta_wage_base"): _suta(),
    ("RI", "suta_wage_base"): _suta(),
    ("RI", "tdi_rate"): _item(
        _RI_TDI, "rate", "Temporary Disability Insurance rate", percent=True
    ),
    ("RI", "tdi_wage_base"): _item(
        _RI_TDI, "wage_base", "Temporary Disability Insurance wage base"
    ),
    ("VA", "suta_wage_base"): _suta(),
    ("VT", "child_care_contribution_rate"): _item(
        "VT Child Care Contribution (employer)",
        "rate",
        "Child Care Contribution rate",
        percent=True,
    ),
    ("VT", "suta_wage_base"): _suta(),
}

RECORDED_ONLY_2027: dict[tuple[str, str], str] = {
    (
        "MD",
        "famli_rate",
    ): "This is the employee's and employer's shares together; each share, 0.45%, is figured on its own.",
    (
        "MN",
        "paid_leave_rate",
    ): "This is the employee's and employer's shares together; the 2026 table keeps each share, and they already add up to 0.88%.",
    (
        "OR",
        "paid_leave_rate",
    ): "This is the employee's and employer's shares together; the 2026 table keeps each share, and they already add up to 1%.",
    (
        "RI",
        "suta_wage_base_highest_rate",
    ): "It is only for employers at the highest tax rate, and SlowBooks Pro does not know which employers those are.",
}

# What the person who makes the choice is told is NOT figured: a recorded
# figure that changes what is owed and replaces nothing. (The two rates that
# are both shares together change nothing, so they are not said.) A test holds
# each sentence's figures to the recorded ones.
NOT_FIGURED_2027: dict[str, str] = {
    "RI": "An employer at Rhode Island's highest unemployment tax rate pays on a wage base of $33,500, not the $32,000 used here.",
}


def tables_2026(code: str):
    """The 2026 tables a waiting state is figured with."""
    return OR_YEARS[2026] if code == "OR" else STATES[code]


def applied_figures(code: str) -> list[tuple[str, Applied, Decimal]]:
    """The state's recorded figures that replace a 2026 one, in the order
    recorded: (key, what it replaces, the 2027 value)."""
    return [
        (key, APPLIED_2027[code, key], value)
        for key, (value, _source, _words) in VERIFIED_2027.get(code, {}).items()
        if (code, key) in APPLIED_2027
    ]


def engine_2027(code: str) -> StateEngine:
    """The state's 2026 engine with its published 2027 figures in place."""
    tables = tables_2026(code)
    for _key, figure, value in applied_figures(code):
        tables = figure.put(tables, value)
    return OregonEngine(tables=tables) if code == "OR" else TableEngine(tables)


ENGINES_2027: dict[str, StateEngine] = {
    code: engine_2027(code) for code in VERIFIED_2027 if applied_figures(code)
}
