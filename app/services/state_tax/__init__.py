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
# A later year is never figured with an earlier year's tables (#835): a run
# dated after the newest year a state keeps is refused for that state with a
# sentence (state_has_tables, state_tables_refusal). A state joins 2027 only
# when every one of its 2027 figures is published and verified (CA_YEARS,
# WA_YEARS, NY_YEARS, tables_2027.STATES_2027); the others keep refusing
# 2027.
# ============================================================================

from app.services.state_tax.base import StateEngine, StateTaxResult
from app.services.state_tax.ca import CAEngine
from app.services.state_tax.generic import GenericStateEngine
from app.services.state_tax.ny import NYEngine
from app.services.state_tax.oregon import OregonEngine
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
        **{code: TableEngine(spec) for code, spec in STATES_2027.items()},
    },
}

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
    """Whether a run dated in `year` can be figured for the state: True for
    a blank or unknown code (no state figures) and for a year no later than
    the newest year SlowBooks keeps the state's tables for (an earlier year
    uses the nearest year's, and the run says so). A year after it is not
    figured with an older year's tables (#835)."""
    code = (state_code or "").strip().upper()
    if year is None or code not in _REGISTRY:
        return True
    return year <= max(y for y, reg in _BY_YEAR.items() if code in reg)


def state_tables_refusal(year: int | None, states=()) -> str | None:
    """The sentence a run dated in `year` is refused with when a state it
    is figured in has no tables of that year here; None when every state
    has them. `states` are the run's work and withholding states."""
    if year is None:
        return None
    missing = sorted(
        {(c or "").strip().upper() for c in states if not state_has_tables(c, year)}
    )
    if not missing:
        return None
    names = [state_name(c) for c in missing]
    listed = (
        names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    )
    return (
        f"SlowBooks does not yet have {year} payroll tables for {listed}, so "
        f"a pay run dated {year} cannot be figured there. Update SlowBooks "
        f"once the state has published its {year} figures."
    )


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
    with `year`'s figures (the nearest year kept for the state; the newest
    when None).

    Unknown or missing codes return a zero-rate GenericStateEngine.
    """
    if not state_code:
        return _GENERIC
    code = state_code.strip().upper()
    if code not in _REGISTRY:
        return _GENERIC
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
