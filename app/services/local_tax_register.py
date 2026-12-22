# ============================================================================
# The state's own register of local payroll taxes (#1691)
# ----------------------------------------------------------------------------
# Pennsylvania publishes, for every municipality, its PSD code, its earned
# income tax rates, its Local Services Tax and who collects each. The app
# carries that register as the state wrote it (state_tax/pa_local_register_
# <year>.py, written by scripts/gen_pa_local_register.py) so an employer
# setting up a local tax jurisdiction picks the municipality and the figures
# fill in. They are a starting point: the jurisdiction's own figures are the
# employer's to keep, and a rate that changed since the register's date is
# changed there.
#
# How the figures combine (the register's own columns):
#   - a resident pays the municipality's resident rate plus the school
#     district's rate ("Total Resident Income Tax");
#   - a person who works there and lives elsewhere pays the municipality's
#     nonresident rate;
#   - the Local Services Tax is the municipality's plus the school district's.
# ============================================================================

from __future__ import annotations

from decimal import Decimal
from functools import lru_cache
from typing import Optional


# Each register is loaded by a plain import inside a function: it is a large
# module, so it is read only when asked for, and an import written out is one
# the packaged builds' scanner can see. Loaded by name alone, the Windows
# build left the 2027 register out (2.33.2 gate, W1-1).
def _pa_2027():
    from app.services.state_tax import pa_local_register_2027

    return pa_local_register_2027


# state -> the years the app carries a register for, each with its loader
_MODULES = {"PA": {2027: _pa_2027}}


def registers() -> list[dict]:
    """Each register the app carries: its state, year, and where it came from."""
    out = []
    for state, years in sorted(_MODULES.items()):
        for year in sorted(years):
            out.append(dict(years[year]().SOURCE))
    return out


def _year_for(state: str, year: Optional[int]) -> Optional[int]:
    years = _MODULES.get((state or "").upper())
    if not years:
        return None
    if year in years:
        return year
    return max(years)


@lru_cache(maxsize=4)
def _load(state: str, year: int) -> tuple[dict, dict[str, dict]]:
    mod = _MODULES[state][year]()
    collectors = [dict(zip(mod.COLLECTOR_COLUMNS, c)) for c in mod.COLLECTORS]
    rows: dict[str, dict] = {}
    for line in mod.ROWS.splitlines():
        if not line:
            continue
        r = dict(zip(mod.COLUMNS, line.split("\t")))
        for key in (
            "eit_collector",
            "municipal_lst_collector",
            "school_district_lst_collector",
        ):
            r[key] = collectors[int(r[key])] if r[key] else None
        rows[r["psd"]] = r
    return dict(mod.SOURCE), rows


def _entry(source: dict, r: dict) -> dict:
    """One municipality as the jurisdiction form uses it. Rates are percents
    and amounts dollars, as strings, exactly as the state wrote them."""
    resident = Decimal(r["municipal_resident_eit"]) + Decimal(r["school_district_eit"])
    lst = Decimal(r["municipal_lst"]) + Decimal(r["school_district_lst"])
    # One low-income amount for the whole tax, as a jurisdiction's rates hold
    # it: the municipality's where it levies the tax, else the school
    # district's. Where both levy and their amounts differ the form says so.
    if Decimal(r["municipal_lst"]) > 0:
        exempt_under = r["municipal_lst_exempt_under"]
    elif Decimal(r["school_district_lst"]) > 0:
        exempt_under = r["school_district_lst_exempt_under"]
    else:
        exempt_under = None
    both = Decimal(r["municipal_lst"]) > 0 and Decimal(r["school_district_lst"]) > 0
    return {
        "state": source["state"],
        "code": r["psd"],
        "name": r["municipality"].title(),
        "county": r["county"].title(),
        "school_district": r["school_district"].title(),
        "tax_collection_district": r["tax_collection_district"].title(),
        "resident_rate": format(resident.normalize(), "f"),
        "nonresident_rate": r["nonresident_eit"],
        "municipal_resident_rate": r["municipal_resident_eit"],
        "school_district_rate": r["school_district_eit"],
        "lst_annual": format(lst.normalize(), "f"),
        "municipal_lst": r["municipal_lst"],
        "school_district_lst": r["school_district_lst"],
        # earning under these amounts in the year exempts a person, where
        # the municipality or the school district sets one (0 = none set)
        "lst_exempt_under": exempt_under,
        "lst_exempt_amounts_differ": bool(
            both
            and r["municipal_lst_exempt_under"] != r["school_district_lst_exempt_under"]
        ),
        "municipal_lst_exempt_under": r["municipal_lst_exempt_under"],
        "school_district_lst_exempt_under": r["school_district_lst_exempt_under"],
        "municipal_eit_exempt_under": r["municipal_eit_exempt_under"],
        "school_district_eit_exempt_under": r["school_district_eit_exempt_under"],
        "eit_collector": r["eit_collector"],
        "municipal_lst_collector": r["municipal_lst_collector"],
        "school_district_lst_collector": r["school_district_lst_collector"],
        "register": {
            "title": source["title"],
            "publisher": source["publisher"],
            "year": source["year"],
            "effective": source["effective"],
            "retrieved": source["retrieved"],
        },
    }


def lookup(state: str, code: str, year: Optional[int] = None) -> Optional[dict]:
    """The register's entry for a code (a PSD code in Pennsylvania), or None."""
    state = (state or "").upper()
    use = _year_for(state, year)
    if use is None:
        return None
    source, rows = _load(state, use)
    r = rows.get((code or "").strip())
    return _entry(source, r) if r else None


def search(
    state: str, text: str, year: Optional[int] = None, limit: int = 25
) -> list[dict]:
    """Municipalities whose code starts with the digits typed, or whose name,
    county or school district holds every word typed. Names that start with
    the text come first. An empty search finds nothing."""
    state = (state or "").upper()
    use = _year_for(state, year)
    words = (text or "").upper().split()
    if use is None or not words:
        return []
    source, rows = _load(state, use)
    found: list[tuple[int, str, dict]] = []
    joined = " ".join(words)
    for psd, r in rows.items():
        if len(words) == 1 and words[0].isdigit():
            if not psd.startswith(words[0]):
                continue
            rank = 0
        else:
            hay = " ".join((r["municipality"], r["county"], r["school_district"], psd))
            if not all(w in hay for w in words):
                continue
            rank = (
                0
                if r["municipality"].startswith(joined)
                else (1 if joined in r["municipality"] else 2)
            )
        found.append((rank, r["municipality"], r))
    found.sort(key=lambda f: (f[0], f[1], f[2]["psd"]))
    return [_entry(source, r) for _, _, r in found[: max(1, min(limit, 100))]]
