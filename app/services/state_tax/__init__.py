# ============================================================================
# State Tax package — per-state payroll withholding engine registry.
# ----------------------------------------------------------------------------
# get_engine() resolves a 2-letter state code (case-insensitive) to a concrete
# StateEngine. Dedicated engines exist for WA, CA, NY, and OR; every other
# state and DC is a TableEngine driven by tables.py. An unknown code (a typo,
# a territory) falls back to a zero-rate GenericStateEngine so it contributes
# no state income tax rather than a wrong guess.
#
# Engines are stateless, so the registry holds module-level singletons, one
# set per year SlowBooks keeps tables for (#818): get_engine(code, year)
# returns the engine with that year's figures. Washington, California and
# Oregon keep 2025's and 2026's; every other state keeps 2026's only, and a
# run dated 2025 there uses them and says so (state_tables_year).
#
# A later year is not figured with an earlier year's tables unless a person
# chooses it (#835, #1590): a run dated after the newest year a state keeps
# is refused for that state by default with a sentence (state_has_tables,
# state_tables_refusal) that says how to go on. Payroll is never blocked
# because a state has not published: the person can tick to figure that
# state with the newest tables SlowBooks Pro keeps for it (prior_state_years
# names them), the federal schedules stay the pay date's year, and the run
# records the choice. A state joins 2027 only when every one of its 2027
# figures is published and verified (CA_YEARS, WA_YEARS, NY_YEARS,
# tables_2027.STATES_2027); the others are figured with 2026's only by that
# choice, and then the 2027 figures the state has published so far replace the
# matching 2026 ones (#1392, published_2027).
# ============================================================================

import json
from decimal import Decimal

from app.services.state_tax.base import StateEngine, StateTaxResult
from app.services.state_tax.ca import CAEngine
from app.services.state_tax.generic import GenericStateEngine
from app.services.state_tax.ny import NYEngine
from app.services.state_tax.oregon import OregonEngine
from app.services.state_tax.published_2027 import (
    ENGINES_2027,
    NOT_FIGURED_2027,
    applied_figures,
)
from app.services.state_tax.table_engine import TableEngine, describe
from app.services.state_tax.tables import DEDICATED, STATES
from app.services.state_tax.tables_2027 import STATES_2027
from app.services.state_tax.wa import WAEngine

__all__ = [
    "StateEngine",
    "StateTaxResult",
    "GenericStateEngine",
    "WAEngine",
    "CAEngine",
    "NYEngine",
    "OregonEngine",
    "TableEngine",
    "get_engine",
    "state_name",
    "state_tables_year",
    "state_has_tables",
    "state_tables_refusal",
    "prior_state_years",
    "prior_state_tables_text",
    "has_published_figures",
    "published_figures_used",
    "not_figured",
    "list_states",
    "is_supported",
]

# Registry of dedicated engines, keyed by uppercase 2-letter state code: the
# newest year's figures.
_REGISTRY: dict[str, StateEngine] = {
    "WA": WAEngine(),
    "CA": CAEngine(),
    "NY": NYEngine(),
    "OR": OregonEngine(),
}
for _code, _spec in STATES.items():
    _REGISTRY.setdefault(_code, TableEngine(_spec))

# The newest year every state's tables are for, and the engines of each
# other year a state keeps its own figures for. 2027 holds only the states
# whose 2027 figures are all published and verified: California, Washington
# and New York (CA_YEARS / WA_YEARS / NY_YEARS) and tables_2027.STATES_2027.
NEWEST_YEAR = 2026
_BY_YEAR: dict[int, dict[str, StateEngine]] = {
    2025: {"WA": WAEngine(2025), "CA": CAEngine(2025), "OR": OregonEngine(2025)},
    NEWEST_YEAR: _REGISTRY,
    2027: {
        "CA": CAEngine(2027),
        "WA": WAEngine(2027),
        "NY": NYEngine(2027),
        "OR": OregonEngine(2027),
        **{code: TableEngine(spec) for code, spec in STATES_2027.items()},
    },
}

# A year's engines for the states figured in it with an earlier year's tables:
# those tables with the year's figures the state has already published (#1392).
# Reached only by a run a person chose to figure that way, and by what reads
# the same year's unemployment wage base (the state unemployment report).
_PUBLISHED: dict[int, dict[str, StateEngine]] = {2027: ENGINES_2027}
# and what such a run does NOT figure, said with the choice and on the run
_NOT_FIGURED: dict[int, dict[str, str]] = {2027: NOT_FIGURED_2027}

# The employee's share of state unemployment (#1730): Alaska, New Jersey and
# Pennsylvania withhold one, and it is paid to the state with the employer's
# on the one return, so a pay run owes it from the SUTA payable account. A
# stub's detail names each state item by its label; these are the labels of
# the unemployment ones, of every year's tables.
EMPLOYEE_UI_LABELS = frozenset(
    item.label
    for spec in (*STATES.values(), *STATES_2027.values())
    for item in spec.employee_items
    if item.kind == "ui"
)


def employee_unemployment(stub) -> Decimal:
    """What a pay stub withheld as the employee's share of state
    unemployment: the part of its ``state_other_employee`` that its detail
    names by an unemployment item's label. Zero in a state with none."""
    try:
        detail = json.loads(getattr(stub, "detail_json", None) or "{}")
    except (TypeError, ValueError):
        return Decimal("0")
    if not isinstance(detail, dict):
        return Decimal("0")
    total = Decimal("0")
    for label in EMPLOYEE_UI_LABELS:
        try:
            total += Decimal(str(detail.get(label) or 0))
        except (ArithmeticError, ValueError):
            continue
    # never more than the stub withheld as "other", whatever its detail says
    other = Decimal(str(getattr(stub, "state_other_employee", None) or 0))
    return max(Decimal("0"), min(total, other))


# Shared fallback for any state without a dedicated engine (flat_rate 0).
_GENERIC = GenericStateEngine()


def state_tables_year(state_code: str | None, year: int | None) -> int | None:
    """The year whose figures a run dated in `year` is figured with for the
    state: `year` itself when SlowBooks keeps the state's tables for it,
    else the nearest year it keeps them for. None for a blank or unknown
    code (no figures to be dated)."""
    code = (state_code or "").strip().upper()
    if code not in _REGISTRY:
        return None
    if year is None:
        return NEWEST_YEAR
    kept = sorted(y for y, reg in _BY_YEAR.items() if code in reg)
    if year in kept:
        return year
    return min(kept, key=lambda y: (abs(y - year), -y))


def state_has_tables(state_code: str | None, year: int | None) -> bool:
    """Whether a run dated in `year` can be figured for the state with its
    own year's tables or an earlier year's nearest: True for a blank or
    unknown code (no state figures) and for a year no later than the newest
    year SlowBooks Pro keeps the state's tables for (an earlier year uses
    the nearest year's, and the run says so). A year after it is figured
    with an older year's tables only when a person chooses it (#835,
    #1590: prior_state_years)."""
    code = (state_code or "").strip().upper()
    if year is None or code not in _REGISTRY:
        return True
    return year <= _newest_year(code)


def _newest_year(code: str) -> int:
    return max(y for y, reg in _BY_YEAR.items() if code in reg)


def prior_state_years(year: int | None, states=()) -> dict[str, int]:
    """Each of `states` (work and withholding states) with no tables of
    `year` here, mapped to the newest year SlowBooks Pro keeps its tables
    for: what a run dated in `year` is figured with for it when a person
    chooses to go on (#1590). Empty when every state has the year's."""
    if year is None:
        return {}
    out: dict[str, int] = {}
    for c in states:
        code = (c or "").strip().upper()
        if code and not state_has_tables(code, year):
            out[code] = _newest_year(code)
    return dict(sorted(out.items()))


def has_published_figures(state_code: str, year: int | None) -> bool:
    """Whether a run dated in `year`, figured for the state with an earlier
    year's tables, takes figures of `year` the state has published."""
    code = (state_code or "").strip().upper()
    return code not in _BY_YEAR.get(year, {}) and code in _PUBLISHED.get(year, {})


def not_figured(state_code: str, year: int | None) -> str | None:
    """The sentence saying what a run dated in `year`, figured for the state
    with an earlier year's tables, leaves out although the state has
    published it; None when there is nothing of the kind."""
    code = (state_code or "").strip().upper()
    if code in _BY_YEAR.get(year, {}):
        return None
    return _NOT_FIGURED.get(year, {}).get(code)


def _not_figured_words(used: dict[str, int], year: int | None) -> str:
    """Those sentences for the states of a refusal, each after a space."""
    said = [not_figured(code, year) for code in sorted(used, key=state_name)]
    return "".join(f" {s}" for s in said if s)


def published_figures_used(
    year: int | None, work_state: str | None, withholding_state: str | None = None
) -> dict[str, list[str]]:
    """The published figures of `year` a stub was figured with on an earlier
    year's tables, in words by state: {"RI": ["unemployment wage base
    $32,000", ...]}. Income tax figures are the withholding state's (the work
    state's when none is given), all others the work state's."""
    work = (work_state or "").strip().upper()
    if not work:
        return {}
    wh = (withholding_state or "").strip().upper() or work
    out: dict[str, list[str]] = {}
    for code in sorted({work, wh}):
        if not has_published_figures(code, year):
            continue
        said = []
        for _key, figure, value in applied_figures(code):
            words = figure.said(value)
            # the rows of one chart are said once
            if code == (wh if figure.income_tax else work) and words not in said:
                said.append(words)
        if said:
            out[code] = said
    return out


def prior_state_tables_text(used: dict[str, int]) -> str | None:
    """What a pay run records of the choice: "ID:2026,IL:2026"; None when
    no state was figured with an earlier year's tables."""
    if not used:
        return None
    return ",".join(f"{code}:{year}" for code, year in sorted(used.items()))


def parse_prior_state_tables(text: str | None) -> dict[str, int]:
    """The run's record ("ID:2026,IL:2026") read back; a part that does not
    read is skipped."""
    out: dict[str, int] = {}
    for part in (text or "").split(","):
        code, _, year = part.strip().partition(":")
        if code and year.strip().isdigit():
            out[code.strip().upper()] = int(year)
    return out


def _listed(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _with_tables(used: dict[str, int], year: int | None = None) -> str:
    """ "Tennessee with its 2026 tables", "Arkansas and Tennessee with their
    2026 tables", grouped by year when the years differ. States that have
    published figures of the run's `year` come last, with the words that say
    those figures are used (#1392)."""
    groups: dict[tuple[bool, int], list[str]] = {}
    for code, got in sorted(used.items()):
        key = (has_published_figures(code, year), got)
        groups.setdefault(key, []).append(state_name(code))
    parts = []
    for (published, got), names in sorted(groups.items()):
        its = "its" if len(names) == 1 else "their"
        words = f"{_listed(names)} with {its} {got} tables"
        if published:
            words += (
                f", using {its} published {year} figures in place of the "
                f"matching {got} ones"
            )
        parts.append(words)
    return ", and ".join(parts)


def state_tables_refusal(
    year: int | None, states=(), *, by_person: bool = True
) -> str | None:
    """The sentence a run dated in `year` is refused with when a state it
    is figured in has no tables of that year here and nobody chose to go on
    with the state's newest; None when every state has them. `states` are
    the run's work and withholding states. The sentence says how to go on:
    a person ticks the choice on the pay run form (`by_person`); a request
    made with an API token, as an AI assistant's is, is told that a person
    must make it in the app."""
    used = prior_state_years(year, states)
    if not used:
        return None
    listed = _listed([state_name(c) for c in used])
    first = f"SlowBooks Pro does not yet have {year} payroll tables for {listed}."
    if by_person:
        return (
            f"{first} To run payroll now, choose to figure "
            f"{_with_tables(used, year)}; the choice is recorded on the run."
            f"{_not_figured_words(used, year)}"
        )
    return (
        f"{first} To run payroll now, a person signed in to SlowBooks Pro "
        f"must choose on the pay run form to figure "
        f"{_with_tables(used, year)}; "
        "an AI assistant cannot make that choice."
        f"{_not_figured_words(used, year)}"
    )


def prior_state_tables_notes(
    text: str | None,
    year: int | None = None,
    published: dict[str, list[str]] | None = None,
) -> list[str]:
    """The run's line for each year of an earlier year's tables a person
    chose (#1590): "Tennessee figured with 2026 tables (chosen when the run
    was made)", then one for each state whose published figures of the run's
    `year` were used, naming them (#1392). `published` is what the run
    recorded (published_figures_used), so a run made before those figures
    were used does not claim them."""
    by_year: dict[int, list[str]] = {}
    own: list[str] = []
    for code, got in sorted(parse_prior_state_tables(text).items()):
        figures = (published or {}).get(code)
        if figures:
            own.append(
                f"{state_name(code)} figured with its {got} tables, using its "
                f"published {year} figures in place of the matching {got} ones "
                f"(chosen when the run was made): {'; '.join(figures)}."
                + (f" {left_out}" if (left_out := not_figured(code, year)) else "")
            )
        else:
            by_year.setdefault(got, []).append(state_name(code))
    return [
        f"{_listed(names)} figured with {got} tables (chosen when the run was made)."
        for got, names in sorted(by_year.items())
    ] + own


def state_name(state_code: str) -> str:
    """A state's name ("Texas"), or the code itself when unknown."""
    code = (state_code or "").strip().upper()
    if code in STATES:
        return STATES[code].name
    if code in DEDICATED:
        return DEDICATED[code][0]
    return code


def get_engine(state_code: str | None, year: int | None = None) -> StateEngine:
    """Return the payroll engine for a 2-letter state code (case-insensitive)
    with `year`'s figures (the nearest year kept for the state, with the
    figures of `year` it has already published; the newest when None).

    Unknown or missing codes return a zero-rate GenericStateEngine.
    """
    if not state_code:
        return _GENERIC
    code = state_code.strip().upper()
    if code not in _REGISTRY:
        return _GENERIC
    if has_published_figures(code, year):
        return _PUBLISHED[year][code]
    return _BY_YEAR[state_tables_year(code, year)][code]


def is_supported(state_code: str | None) -> bool:
    return bool(state_code) and state_code.strip().upper() in _REGISTRY


def list_states() -> list[dict]:
    """Catalog of every supported jurisdiction: method, summary, deductions,
    other items, SUTA base, the publication the figures came from."""
    out = []
    for code in sorted(_REGISTRY):
        if code in STATES:
            out.append(describe(STATES[code]))
        else:
            name, base, summary, year, source = DEDICATED[code]
            out.append(
                {
                    "code": code,
                    "name": name,
                    "method": "dedicated",
                    "summary": summary,
                    "suta_wage_base": float(base),
                    "uses_local_rate": False,
                    "uses_rate_election": False,
                    "year": year,
                    "source": source,
                    "notes": f"Dedicated engine: app/services/state_tax/{'oregon' if code == 'OR' else code.lower()}.py.",
                }
            )
    return out
