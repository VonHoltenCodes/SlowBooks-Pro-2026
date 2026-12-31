# ============================================================================
# Payroll Service — federal withholding (IRS Pub 15-T) + FICA + employer taxes
# ----------------------------------------------------------------------------
# Federal income tax withholding follows Pub 15-T Worksheet 1A (Percentage
# Method for Automated Payroll Systems) using the 2020+ redesigned Form W-4 —
# there are no "allowances" anymore. Supplemental wages use Worksheet 4 (flat).
#
# Sources for the figures below (verified against the publications 2026-10-31;
# the 2027 schedules 2026-12-10, see FEDERAL_2027_SOURCE):
#   * IRS Publication 15-T (2027), Federal Income Tax Withholding Methods,
#     final, dated Dec 2, 2026 (Cat. No. 32112B) — Worksheet 1A page 10 and
#     the "2027 Percentage Method Tables for Automated Payroll Systems",
#     page 12. https://www.irs.gov/pub/irs-pdf/p15t.pdf
#   * IRS Publication 15-T (2026), Federal Income Tax Withholding Methods,
#     Dec. 2025 (Cat. No. 32112B) — Worksheet 1A and the "2026 Percentage
#     Method Tables for Automated Payroll Systems", pages 11-12.
#     https://www.irs.gov/pub/irs-pdf/p15t.pdf until the 2027 edition
#     replaced it there (December 2026).
#   * IRS Publication 15 (2026), (Circular E) Employer's Tax Guide, Dec. 15,
#     2025 (Cat. No. 10000W) — Social Security wage base, supplemental-wage
#     rates (section 7), FUTA rate and credit (section 14).
#     https://www.irs.gov/pub/irs-pdf/p15.pdf
#   * SSA, "Contribution and Benefit Base" (2027 base announced 2026-10-14).
#     https://www.ssa.gov/oact/cola/cbb.html
#   * IRS Publication 15-T (2025), Dec. 2024 — the "2025 Percentage Method
#     Tables for Automated Payroll Systems", page 10, for a run dated 2025.
#     https://www.irs.gov/pub/irs-prior/p15t--2025.pdf
#
# Every year's schedules are kept (FEDERAL_TABLES) and a pay run is figured
# with those of its pay date's year (#818); a pay date in a year with none
# is refused (check_tables_year).
# ============================================================================

from decimal import Decimal

from app.models.payroll import periods_per_year
from app.services.accounting import _q
from app.services.state_tax import get_engine

# --- FICA -------------------------------------------------------------------
SS_RATE = Decimal("0.062")  # Social Security 6.2% (employee & employer each)
# The Social Security wage base changes every year (SSA announces the next
# year's in October). A pay run, an opening balance and a form use the base
# for their own year: ss_wage_base(year).
# 2026: Pub 15 (2026) "What's New" — "The social security wage base limit is
# $184,500." 2027: SSA Contribution and Benefit Base page, $192,300
# (https://www.ssa.gov/oact/cola/cbb.html, announced with the 2027 COLA on
# 2026-10-14).
SS_WAGE_BASES = {
    2023: Decimal("160200"),
    2024: Decimal("168600"),
    2025: Decimal("176100"),
    2026: Decimal("184500"),
    2027: Decimal("192300"),
}
# The current year's base: the fallback when a caller gives no year, and the
# single base every form used before per-year bases (2.29.0), which the
# Form history "legacy" check still measures against. Next year's base
# lives only in the table above until the year turns.
SS_WAGE_BASE = SS_WAGE_BASES[2026]
MEDICARE_RATE = Decimal("0.0145")  # Medicare 1.45% (employee & employer each)
MEDICARE_ADDITIONAL_RATE = Decimal("0.009")  # extra 0.9% (employee only)
# Pub 15 (2027) section 9: "a 0.9% Additional Medicare Tax from wages you
# pay to an employee in excess of $200,000 in a calendar year" (fixed by
# statute, 26 U.S.C. 3102(f); read 2026-12-21).
MEDICARE_ADDITIONAL_THRESHOLD = Decimal("200000")  # withhold the extra above this

# --- Federal unemployment (FUTA) -------------------------------------------
# $7,000 by statute (26 U.S.C. 3306(b)(1)) since 1983: the same every year.
# Pub 15 (2026) section 14: "For 2026, the FUTA tax rate is 6.0%" and the
# credit for state unemployment tax "may be as much as 5.4%", so 0.6% net.
# Pub 15 (2027), Dec 8, 2026, section 14: "For 2027, the FUTA tax rate is
# 6.0%" and the credit "may be as much as 5.4%"; section 9: "a single FUTA
# tax wage base limit ($7,000 for 2027)". Read 2026-12-21: unchanged.
# A credit-reduction state's extra FUTA is figured on the annual Form 940
# (tax_forms/form_940.py), not on the paycheck.
FUTA_WAGE_BASE = Decimal("7000")
FUTA_EFFECTIVE_RATE = Decimal("0.006")  # 6.0% gross less the standard 5.4% state credit

# --- Pub 15-T Worksheet 1A -------------------------------------------------
# Line 1g standard-deduction add-back (skipped when the Step 2 box is checked).
# Pub 15-T (2026) Worksheet 1A line 1g: "enter $12,900 if the taxpayer is
# married filing jointly or $8,600 otherwise" — unchanged for 2026.
STD_DEDUCTION_ADDBACK = {
    "married": Decimal("12900"),
    "single": Decimal("8600"),
    "head_of_household": Decimal("8600"),
}

# Percentage Method annual schedules as (lower_bound, marginal_rate) pairs,
# ascending. Cumulative tax is derived in _tax_from_brackets so the schedules
# stay internally consistent regardless of transcription; the derived
# cumulative amounts equal column C of the published tables to the cent.
#
# "2026 Percentage Method Tables for Automated Payroll Systems and
# Withholding on Periodic Payments of Pensions and Annuities" — STANDARD
# Withholding Rate Schedules (Form W-4 from 2019 or earlier, or 2020+ with
# the Step 2 box NOT checked), Pub 15-T (2026) page 12.
_STANDARD = {
    "single": [  # Single or Married Filing Separately
        (Decimal("0"), Decimal("0")),
        (Decimal("7500"), Decimal("0.10")),
        (Decimal("19900"), Decimal("0.12")),
        (Decimal("57900"), Decimal("0.22")),
        (Decimal("113200"), Decimal("0.24")),
        (Decimal("209275"), Decimal("0.32")),
        (Decimal("263725"), Decimal("0.35")),
        (Decimal("648100"), Decimal("0.37")),
    ],
    "married": [  # Married Filing Jointly
        (Decimal("0"), Decimal("0")),
        (Decimal("19300"), Decimal("0.10")),
        (Decimal("44100"), Decimal("0.12")),
        (Decimal("120100"), Decimal("0.22")),
        (Decimal("230700"), Decimal("0.24")),
        (Decimal("422850"), Decimal("0.32")),
        (Decimal("531750"), Decimal("0.35")),
        (Decimal("788000"), Decimal("0.37")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0")),
        (Decimal("15550"), Decimal("0.10")),
        (Decimal("33250"), Decimal("0.12")),
        (Decimal("83000"), Decimal("0.22")),
        (Decimal("121250"), Decimal("0.24")),
        (Decimal("217300"), Decimal("0.32")),
        (Decimal("271750"), Decimal("0.35")),
        (Decimal("656150"), Decimal("0.37")),
    ],
}

# "Form W-4, Step 2, Checkbox, Withholding Rate Schedules" — used when the
# employee checked the multiple-jobs box (Pub 15-T (2026) page 12, right
# half). Roughly the standard schedule with the brackets halved.
_CHECKBOX = {
    "single": [  # Single or Married Filing Separately
        (Decimal("0"), Decimal("0")),
        (Decimal("8050"), Decimal("0.10")),
        (Decimal("14250"), Decimal("0.12")),
        (Decimal("33250"), Decimal("0.22")),
        (Decimal("60900"), Decimal("0.24")),
        (Decimal("108938"), Decimal("0.32")),
        (Decimal("136163"), Decimal("0.35")),
        (Decimal("328350"), Decimal("0.37")),
    ],
    "married": [  # Married Filing Jointly
        (Decimal("0"), Decimal("0")),
        (Decimal("16100"), Decimal("0.10")),
        (Decimal("28500"), Decimal("0.12")),
        (Decimal("66500"), Decimal("0.22")),
        (Decimal("121800"), Decimal("0.24")),
        (Decimal("217875"), Decimal("0.32")),
        (Decimal("272325"), Decimal("0.35")),
        (Decimal("400450"), Decimal("0.37")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0")),
        (Decimal("12075"), Decimal("0.10")),
        (Decimal("20925"), Decimal("0.12")),
        (Decimal("45800"), Decimal("0.22")),
        (Decimal("64925"), Decimal("0.24")),
        (Decimal("112950"), Decimal("0.32")),
        (Decimal("140175"), Decimal("0.35")),
        (Decimal("332375"), Decimal("0.37")),
    ],
}

# The 2025 schedules, Pub 15-T (2025) page 10 (Worksheet 1A line 1g was
# the same $12,900 / $8,600). Transcribed from the publication; the derived
# cumulative amounts equal its column C to the cent.
_STANDARD_2025 = {
    "single": [
        (Decimal("0"), Decimal("0")),
        (Decimal("6400"), Decimal("0.10")),
        (Decimal("18325"), Decimal("0.12")),
        (Decimal("54875"), Decimal("0.22")),
        (Decimal("109750"), Decimal("0.24")),
        (Decimal("203700"), Decimal("0.32")),
        (Decimal("256925"), Decimal("0.35")),
        (Decimal("632750"), Decimal("0.37")),
    ],
    "married": [
        (Decimal("0"), Decimal("0")),
        (Decimal("17100"), Decimal("0.10")),
        (Decimal("40950"), Decimal("0.12")),
        (Decimal("114050"), Decimal("0.22")),
        (Decimal("223800"), Decimal("0.24")),
        (Decimal("411700"), Decimal("0.32")),
        (Decimal("518150"), Decimal("0.35")),
        (Decimal("768700"), Decimal("0.37")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0")),
        (Decimal("13900"), Decimal("0.10")),
        (Decimal("30900"), Decimal("0.12")),
        (Decimal("78750"), Decimal("0.22")),
        (Decimal("117250"), Decimal("0.24")),
        (Decimal("211200"), Decimal("0.32")),
        (Decimal("264400"), Decimal("0.35")),
        (Decimal("640250"), Decimal("0.37")),
    ],
}
_CHECKBOX_2025 = {
    "single": [
        (Decimal("0"), Decimal("0")),
        (Decimal("7500"), Decimal("0.10")),
        (Decimal("13463"), Decimal("0.12")),
        (Decimal("31738"), Decimal("0.22")),
        (Decimal("59175"), Decimal("0.24")),
        (Decimal("106150"), Decimal("0.32")),
        (Decimal("132763"), Decimal("0.35")),
        (Decimal("320675"), Decimal("0.37")),
    ],
    "married": [
        (Decimal("0"), Decimal("0")),
        (Decimal("15000"), Decimal("0.10")),
        (Decimal("26925"), Decimal("0.12")),
        (Decimal("63475"), Decimal("0.22")),
        (Decimal("118350"), Decimal("0.24")),
        (Decimal("212300"), Decimal("0.32")),
        (Decimal("265525"), Decimal("0.35")),
        (Decimal("390800"), Decimal("0.37")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0")),
        (Decimal("11250"), Decimal("0.10")),
        (Decimal("19750"), Decimal("0.12")),
        (Decimal("43675"), Decimal("0.22")),
        (Decimal("62925"), Decimal("0.24")),
        (Decimal("109900"), Decimal("0.32")),
        (Decimal("136500"), Decimal("0.35")),
        (Decimal("324425"), Decimal("0.37")),
    ],
}

# The 2027 schedules. The one place their source is named: when the IRS
# revises Publication 15-T (2027), check every row below against it and
# update this line.
FEDERAL_2027_SOURCE = (
    "IRS Publication 15-T (2027), final, dated Dec 2, 2026: Worksheet 1A "
    "(page 10) and the 2027 Percentage Method Tables for Automated Payroll "
    "Systems (page 12)"
)
# Worksheet 1A (2027) line 1g: "enter $12,900 if the taxpayer is married
# filing jointly or $8,600 otherwise", the same add-back as 2025 and 2026.
STD_DEDUCTION_ADDBACK_2027 = {
    "married": Decimal("12900"),
    "single": Decimal("8600"),
    "head_of_household": Decimal("8600"),
}
# Rows are (column A, column D, column C): at least A, the tentative amount
# is C plus D of the amount over A (Worksheet 1A lines 2b-2g); column B is
# the next row's A. Column C is carried as printed because the Step 2
# checkbox schedules' bounds are rounded half-brackets: for Single the
# printed C is up to $0.10 a year off what the rounded bounds accumulate
# ($2,993.50 printed against $2,993.56), and the publication's figure is
# the one to withhold by.
# STANDARD Withholding Rate Schedules, Pub 15-T (2027) page 12, left half.
_STANDARD_2027 = {
    "single": [  # Single or Married Filing Separately
        (Decimal("0"), Decimal("0"), Decimal("0.00")),
        (Decimal("8000"), Decimal("0.10"), Decimal("0.00")),
        (Decimal("20800"), Decimal("0.12"), Decimal("1280.00")),
        (Decimal("60025"), Decimal("0.22"), Decimal("5987.00")),
        (Decimal("117125"), Decimal("0.24"), Decimal("18549.00")),
        (Decimal("216325"), Decimal("0.32"), Decimal("42357.00")),
        (Decimal("272550"), Decimal("0.35"), Decimal("60349.00")),
        (Decimal("669375"), Decimal("0.37"), Decimal("199237.75")),
    ],
    "married": [  # Married Filing Jointly
        (Decimal("0"), Decimal("0"), Decimal("0.00")),
        (Decimal("20300"), Decimal("0.10"), Decimal("0.00")),
        (Decimal("45900"), Decimal("0.12"), Decimal("2560.00")),
        (Decimal("124350"), Decimal("0.22"), Decimal("11974.00")),
        (Decimal("238550"), Decimal("0.24"), Decimal("37098.00")),
        (Decimal("436950"), Decimal("0.32"), Decimal("84714.00")),
        (Decimal("549400"), Decimal("0.35"), Decimal("120698.00")),
        (Decimal("813950"), Decimal("0.37"), Decimal("213290.50")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0"), Decimal("0.00")),
        (Decimal("16325"), Decimal("0.10"), Decimal("0.00")),
        (Decimal("34575"), Decimal("0.12"), Decimal("1825.00")),
        (Decimal("85975"), Decimal("0.22"), Decimal("7993.00")),
        (Decimal("125425"), Decimal("0.24"), Decimal("16672.00")),
        (Decimal("224625"), Decimal("0.32"), Decimal("40480.00")),
        (Decimal("280875"), Decimal("0.35"), Decimal("58480.00")),
        (Decimal("677675"), Decimal("0.37"), Decimal("197360.00")),
    ],
}
# Form W-4, Step 2, Checkbox, Withholding Rate Schedules, page 12, right half.
_CHECKBOX_2027 = {
    "single": [  # Single or Married Filing Separately
        (Decimal("0"), Decimal("0"), Decimal("0.00")),
        (Decimal("8300"), Decimal("0.10"), Decimal("0.00")),
        (Decimal("14700"), Decimal("0.12"), Decimal("640.00")),
        (Decimal("34313"), Decimal("0.22"), Decimal("2993.50")),
        (Decimal("62863"), Decimal("0.24"), Decimal("9274.50")),
        (Decimal("112463"), Decimal("0.32"), Decimal("21178.50")),
        (Decimal("140575"), Decimal("0.35"), Decimal("30174.50")),
        (Decimal("338988"), Decimal("0.37"), Decimal("99618.88")),
    ],
    "married": [  # Married Filing Jointly
        (Decimal("0"), Decimal("0"), Decimal("0.00")),
        (Decimal("16600"), Decimal("0.10"), Decimal("0.00")),
        (Decimal("29400"), Decimal("0.12"), Decimal("1280.00")),
        (Decimal("68625"), Decimal("0.22"), Decimal("5987.00")),
        (Decimal("125725"), Decimal("0.24"), Decimal("18549.00")),
        (Decimal("224925"), Decimal("0.32"), Decimal("42357.00")),
        (Decimal("281150"), Decimal("0.35"), Decimal("60349.00")),
        (Decimal("413425"), Decimal("0.37"), Decimal("106645.25")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0"), Decimal("0.00")),
        (Decimal("12463"), Decimal("0.10"), Decimal("0.00")),
        (Decimal("21588"), Decimal("0.12"), Decimal("912.50")),
        (Decimal("47288"), Decimal("0.22"), Decimal("3996.50")),
        (Decimal("67013"), Decimal("0.24"), Decimal("8336.00")),
        (Decimal("116613"), Decimal("0.32"), Decimal("20240.00")),
        (Decimal("144738"), Decimal("0.35"), Decimal("29240.00")),
        (Decimal("343138"), Decimal("0.37"), Decimal("98680.00")),
    ],
}

# Each year's federal schedules: the standard and Step 2 checkbox rate
# schedules and the line 1g add-back. A pay run uses its pay date's year.
FEDERAL_TABLES = {
    2025: {
        "standard": _STANDARD_2025,
        "checkbox": _CHECKBOX_2025,
        "addback": STD_DEDUCTION_ADDBACK,
    },
    2026: {
        "standard": _STANDARD,
        "checkbox": _CHECKBOX,
        "addback": STD_DEDUCTION_ADDBACK,
    },
    2027: {
        "standard": _STANDARD_2027,
        "checkbox": _CHECKBOX_2027,
        "addback": STD_DEDUCTION_ADDBACK_2027,
    },
}
TABLE_YEARS = tuple(sorted(FEDERAL_TABLES))
# The current year's tables: what a caller that names no year is figured
# with, the same year as the states' (state_tax.NEWEST_YEAR). Next year's
# schedules are in FEDERAL_TABLES for runs dated in it; this moves when the
# year turns, as SS_WAGE_BASE does.
TABLES_YEAR = 2026


class PayrollYearError(ValueError):
    """A pay date in a year SlowBooks keeps no payroll tables for."""


def has_tables(year: int | None) -> bool:
    """Whether SlowBooks keeps the federal schedules for `year`."""
    return year in FEDERAL_TABLES


def tables_year_refusal(year: int) -> str:
    """The sentence a pay run dated in a year with no tables is refused with."""
    years = [str(y) for y in TABLE_YEARS]
    return (
        f"SlowBooks Pro keeps payroll tables for {_and(years)}, not for {year}, "
        f"so a pay run dated {year} cannot be figured. Date the run in "
        f"{_and(years, 'or')}."
    )


def tables_refusal(
    year: int | None,
    states=(),
    prior_state_tables: bool = False,
    by_person: bool = True,
) -> str | None:
    """The sentence a run dated in `year` is refused with: the federal one
    when SlowBooks Pro keeps no federal schedules for the year (never
    overridden), else the one naming each of `states` (work and withholding
    states) with no tables of the year (#835); None when the run can be
    figured. `prior_state_tables` is a person's choice to figure those
    states with the newest tables kept for them (#1590): no state sentence
    then. `by_person` is False for a request made with an API token, whose
    sentence says a person must make that choice."""
    from app.services.state_tax import state_tables_refusal

    if year is None:
        return None
    if not has_tables(year):
        return tables_year_refusal(year)
    if prior_state_tables:
        return None
    return state_tables_refusal(year, states, by_person=by_person)


def check_tables_year(
    year: int | None, states=(), prior_state_tables: bool = False
) -> None:
    """Raise PayrollYearError with the sentence when `year` has no federal
    schedules, or no tables for one of `states` and nobody chose to figure
    it with its newest (#1590)."""
    refusal = tables_refusal(year, states, prior_state_tables)
    if refusal:
        raise PayrollYearError(refusal)


def _federal_tables(year: int | None) -> dict:
    check_tables_year(year)
    return FEDERAL_TABLES[TABLES_YEAR if year is None else year]


# Supplemental wage withholding (Pub 15 (2026) section 7 / Pub 15-T
# Worksheet 4): "The withholding rate on supplemental wages remains 22% (37%
# if supplemental wages paid to an employee during the calendar year exceed
# $1 million)". Pub 15 (2027), Dec 8, 2026, What's New: the same words for
# 2027 (P.L. 119-21 made the rates permanent). Read 2026-12-21.
SUPPLEMENTAL_RATE = Decimal("0.22")
SUPPLEMENTAL_HIGH_RATE = Decimal("0.37")
SUPPLEMENTAL_HIGH_THRESHOLD = Decimal("1000000")


def _tax_from_brackets(wage: Decimal, brackets) -> Decimal:
    """Progressive tax on `wage` given ascending (lower_bound, rate) brackets,
    or (column A, column D, column C) rows read as Worksheet 1A lines 2b-2g:
    the row with the highest A not above the wage, C plus D of the amount
    over A."""
    if wage <= 0:
        return Decimal("0")
    if len(brackets[0]) == 3:
        lower, rate, base = next(r for r in reversed(brackets) if wage >= r[0])
        return base + (wage - lower) * rate
    tax = Decimal("0")
    for i, (lower, rate) in enumerate(brackets):
        if wage <= lower:
            break
        upper = brackets[i + 1][0] if i + 1 < len(brackets) else None
        top = wage if upper is None else min(wage, upper)
        tax += (top - lower) * rate
        if upper is None or wage <= upper:
            break
    return tax


def federal_income_tax(
    taxable_wages: Decimal,
    pay_periods: int,
    filing_status: str = "single",
    multiple_jobs: bool = False,
    dependents_amount: Decimal = Decimal("0"),
    other_income_annual: Decimal = Decimal("0"),
    deductions_annual: Decimal = Decimal("0"),
    extra_withholding: Decimal = Decimal("0"),
    year: int | None = None,
) -> Decimal:
    """Federal income tax to withhold for one pay period — Pub 15-T Worksheet 1A.

    `taxable_wages` is gross for the period already net of any pre-tax
    deductions that reduce federal taxable wages. `year` is the pay date's:
    the schedules are that year's (the newest SlowBooks keeps when None).
    """
    tables = _federal_tables(year)
    taxable_wages = Decimal(str(taxable_wages))
    if taxable_wages <= 0:
        return Decimal("0")
    fs = filing_status if filing_status in _STANDARD else "single"

    # Step 1 — adjusted annual wage amount
    annual_wage = taxable_wages * pay_periods
    line_1e = annual_wage + Decimal(str(other_income_annual))
    addback = Decimal("0") if multiple_jobs else tables["addback"][fs]
    line_1h = Decimal(str(deductions_annual)) + addback
    adjusted_annual = line_1e - line_1h
    if adjusted_annual < 0:
        adjusted_annual = Decimal("0")

    # Step 2 — tentative withholding from the percentage-method schedule
    table = tables["checkbox"][fs] if multiple_jobs else tables["standard"][fs]
    tentative_annual = _tax_from_brackets(adjusted_annual, table)
    tentative_period = tentative_annual / pay_periods

    # Step 3 — apply the Step 3 dependent/credit amount
    credit_period = Decimal(str(dependents_amount)) / pay_periods
    withholding = tentative_period - credit_period
    if withholding < 0:
        withholding = Decimal("0")

    # Step 4 — add any extra per-period withholding from Step 4(c)
    withholding += Decimal(str(extra_withholding))
    return _q(withholding)


def supplemental_federal_tax(
    amount: Decimal, ytd_supplemental: Decimal = Decimal("0")
) -> Decimal:
    """Flat-rate federal withholding on supplemental wages (bonuses, etc.)."""
    amount = Decimal(str(amount))
    if amount <= 0:
        return Decimal("0")
    ytd = Decimal(str(ytd_supplemental))
    tax = Decimal("0")
    if ytd >= SUPPLEMENTAL_HIGH_THRESHOLD:
        tax = amount * SUPPLEMENTAL_HIGH_RATE
    elif ytd + amount > SUPPLEMENTAL_HIGH_THRESHOLD:
        over = ytd + amount - SUPPLEMENTAL_HIGH_THRESHOLD
        tax = (amount - over) * SUPPLEMENTAL_RATE + over * SUPPLEMENTAL_HIGH_RATE
    else:
        tax = amount * SUPPLEMENTAL_RATE
    return _q(tax)


def supplemental_aggregate_tax(
    supplemental: Decimal,
    regular_wages: Decimal,
    pay_periods: int,
    filing_status: str = "single",
    multiple_jobs: bool = False,
    dependents_amount: Decimal = Decimal("0"),
    other_income_annual: Decimal = Decimal("0"),
    deductions_annual: Decimal = Decimal("0"),
    year: int | None = None,
) -> Decimal:
    """Aggregate-method federal withholding on supplemental wages.

    Withhold the difference between the tax on (regular + supplemental) wages
    and the tax on the regular wages alone — the alternative to the flat 22%.
    """
    supplemental = Decimal(str(supplemental))
    regular_wages = Decimal(str(regular_wages))
    if supplemental <= 0:
        return Decimal("0")
    combined = federal_income_tax(
        regular_wages + supplemental,
        pay_periods,
        filing_status,
        multiple_jobs,
        dependents_amount,
        other_income_annual,
        deductions_annual,
        year=year,
    )
    base = federal_income_tax(
        regular_wages,
        pay_periods,
        filing_status,
        multiple_jobs,
        dependents_amount,
        other_income_annual,
        deductions_annual,
        year=year,
    )
    return _q(max(Decimal("0"), combined - base))


def has_wage_base_table(year: int | None) -> bool:
    """Whether SlowBooks has the year's Social Security wage base."""
    return year in SS_WAGE_BASES


def ss_wage_base(year: int | None = None) -> Decimal:
    """The Social Security wage base for `year`. A year SlowBooks has no
    base for uses the nearest one it has (a pay run in January, before the
    release with the new year's base, still runs); wage_base_note says so."""
    if year is None or year in SS_WAGE_BASES:
        return SS_WAGE_BASES.get(year, SS_WAGE_BASE)
    nearest = max(SS_WAGE_BASES) if year > max(SS_WAGE_BASES) else min(SS_WAGE_BASES)
    return SS_WAGE_BASES[nearest]


# Pay stubs figured with per-year tables carry the year they were figured
# with in their detail (META_TABLES_YEAR); a stub without it was figured by
# a version before 2.32.0, which kept only 2026's federal schedules, state
# tables and leave rates and used them whatever the pay date.
META_TABLES_YEAR = "meta:tables_year"
# The published figures of the pay date's year a stub took in place of the
# earlier tables' matching ones, in words by state (#1392). Only on a stub
# of a state a person chose to figure with an earlier year's tables.
META_PUBLISHED_FIGURES = "meta:published_figures"
LEGACY_TABLES_YEAR = 2026


def tables_year_note(year: int | None, states=(), chosen=()) -> str | None:
    """The sentence a pay run carries when a state it was figured in has no
    tables of the pay date's own year here (its nearest year's were used);
    None when every table was the year's own. `states` are the work and
    withholding states of the run's stubs. `chosen` are the states a person
    chose to figure with an earlier year's tables when the run was made
    (#1590): the run says that choice in its own line, so they are left out
    here (this sentence's "check against the year's publications" does not
    fit a year whose tables are not out yet)."""
    from app.services.state_tax import state_name, state_tables_year

    if year is None or not has_tables(year):
        return None
    used: dict[int, list[str]] = {}
    skip = {(c or "").strip().upper() for c in chosen} | {""}
    for code in sorted({(c or "").strip().upper() for c in states} - skip):
        got = state_tables_year(code, year)
        if got != year:
            used.setdefault(got, []).append(state_name(code))
    if not used:
        return None
    parts = " and ".join(
        f"{got}'s tables for {_and(names)}" for got, names in sorted(used.items())
    )
    return (
        f"This run is dated {year}. SlowBooks Pro keeps {year}'s federal "
        f"schedules but not every state's {year} tables: this run used "
        f"{parts}. Check those figures against the state's {year} "
        f"publications before relying on them."
    )


def legacy_tables_note(year: int | None) -> str | None:
    """The sentence a run figured before per-year tables (2.32.0) carries
    when its pay date is not in 2026: that version figured it with 2026's
    tables whatever its date. None for a 2026 run."""
    if year is None or year == LEGACY_TABLES_YEAR:
        return None
    return (
        f"This run is dated {year} and was figured by an earlier version of "
        f"SlowBooks Pro, which kept one year's federal schedules, state tables "
        f"and leave rates ({LEGACY_TABLES_YEAR}'s) and used them whatever "
        f"the pay date; only the Social Security wage base is {year}'s own. "
        f"Check the figures against {year}'s publications before relying on "
        f"them."
    )


def _and(names: list[str], word: str = "and") -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + f" {word} " + names[-1]


def wage_base_note(year: int | None) -> str | None:
    """The sentence a pay run or an opening balance carries when its year
    has no Social Security wage base here; None when it has one."""
    if year is None or has_wage_base_table(year):
        return None
    nearest = max(SS_WAGE_BASES) if year > max(SS_WAGE_BASES) else min(SS_WAGE_BASES)
    return (
        f"SlowBooks Pro has the Social Security wage base for {min(SS_WAGE_BASES)} "
        f"through {max(SS_WAGE_BASES)}, not for {year}: {year} was measured "
        f"against {nearest}'s (${SS_WAGE_BASES[nearest]:,}). Update SlowBooks Pro "
        f"before filing {year}'s forms."
    )


# States whose unemployment law counts an employee's Section 125 salary
# reductions (health, dental, vision, HSA through the plan) as wages, with
# the first year SlowBooks Pro figures them so (#1963). FUTA leaves those
# amounts out, and most states follow it; these do not.
#
# Pennsylvania: the Unemployment Compensation Law, section 4(x) (43 P.S.
# section 753(x)), defines wages as "all remuneration" and lists what is
# left out. The list has payments an employer makes under a plan (4(x)(2))
# and nothing for an amount taken from the employee's own pay.
#
# The year is the pay date's. Pay dated before it stays as it was figured,
# so a paycheck, the year's wage base and the state report still agree.
SUTA_COUNTS_SECTION_125 = {"PA": 2027}


def suta_counts_section_125(work_state: str | None, year: int | None) -> bool:
    """Whether this state's unemployment wages keep the Section 125 amounts
    in, for pay dated in ``year``."""
    since = SUTA_COUNTS_SECTION_125.get((work_state or "").strip().upper())
    return since is not None and year is not None and year >= since


def _stub_state_and_year(stub, work_state: str | None = None):
    """The state a stub was worked in (its own, else the employee's) and its
    pay date's year, for the rules that go by both."""
    state = work_state or getattr(stub, "work_state", None)
    if not state:
        state = getattr(getattr(stub, "employee", None), "work_state", None)
    pay_date = getattr(getattr(stub, "pay_run", None), "pay_date", None)
    return (state or "").strip().upper(), getattr(pay_date, "year", None)


def stub_taxable_wages(stub, work_state: str | None = None) -> dict:
    """A pay stub's wages as each tax measured them, from what the stub
    recorded: its gross less the pre-tax amounts that reduce that tax.

    "federal" (income-tax wages, W-2 box 1) and "state" (state income-tax
    wages, box 16) drop every pre-tax benefit code that reduces them plus
    the ad-hoc pre-tax amount typed on the run (which reduces both).
    "fica" (Social Security, Medicare, FUTA and SUTA wages) drops only the
    codes that reduce FICA (Section 125, HSA): a 401(k) does not. This is
    the same arithmetic calculate_withholdings did when the stub was
    figured, so the caps, the paychecks and the forms agree.

    Earnings types (#1690): "federal" and "state" also drop the stub's
    earnings lines that tax does not apply to. "local" is the state wages
    before that, less the lines local income tax does not apply to (what
    the employee's local rate is charged on). "ss", "medicare", "futa" and
    "suta" are "fica" less the lines each does not apply to: read those for
    a tax's wages. A stub with no such line has all four equal to "fica"
    and "local" equal to "state".

    Wages not paid in cash (#1729: an earnings line marked so, the employer
    side of a benefit code taxable to the employee) are in the wages of each
    tax that applies to them, never in "gross" or "fica".

    "suta" keeps the Section 125 amounts in where the work state counts them
    (#1963, suta_counts_section_125). ``work_state`` is the state the caller
    already settled on for the stub; left out, it is the stub's own, else
    the employee's."""
    gross = Decimal(str(stub.gross_pay or 0))
    pretax = Decimal(str(stub.pretax_deductions or 0))
    codes = [
        b
        for b in (getattr(stub, "benefits", None) or [])
        if b.category == "pretax" and b.employee_amount
    ]
    coded = sum((Decimal(str(b.employee_amount)) for b in codes), Decimal("0"))
    adhoc = max(Decimal("0"), pretax - coded)

    # {tax: the earnings lines it does not apply to}, by exception (#1690)
    from app.services.earnings_types import non_cash_of, non_cash_wages, not_subject

    added = non_cash_wages(non_cash_of(stub))

    def less(flag: str, extra: Decimal, tax: str = "") -> Decimal:
        reduced = sum(
            (Decimal(str(b.employee_amount)) for b in codes if getattr(b, flag)),
            Decimal("0"),
        )
        exempt = not_subject(stub, tax) if tax else Decimal("0")
        more = added[tax] if tax else Decimal("0")
        return max(Decimal("0"), gross + more - reduced - extra - exempt)

    none = Decimal("0")
    suta_wages = less("reduces_fica", none, "suta")
    if suta_counts_section_125(*_stub_state_and_year(stub, work_state)):
        # the same wages with the Section 125 amounts left in
        suta_wages = max(none, gross + added["suta"] - not_subject(stub, "suta"))
    return {
        "gross": gross,
        "federal": less("reduces_federal", adhoc, "federal"),
        "state": less("reduces_state", adhoc, "state"),
        "local": less("reduces_state", adhoc, "local"),
        "fica": less("reduces_fica", none),
        "ss": less("reduces_fica", none, "ss"),
        "medicare": less("reduces_fica", none, "medicare"),
        "futa": less("reduces_fica", none, "futa"),
        "suta": suta_wages,
    }


def box_1_wages(stubs, opening_quarters=()) -> Decimal:
    """Wages, tips and other compensation: W-2 box 1, and Form 941 line 2,
    which the form's instructions define as the amounts "that would also be
    included in box 1 of your employees' Forms W-2". One function for both,
    so a year's four 941s add up to the W-3.

    The stubs' income-tax wages (stub_taxable_wages), and an opening
    balance's quarters (#433) at their gross less pre-tax deductions."""
    total = sum((stub_taxable_wages(s)["federal"] for s in stubs), Decimal("0"))
    for row in opening_quarters:
        total += Decimal(str(row.gross or 0)) - Decimal(str(row.pretax_deductions or 0))
    return total


def _capped_wages(gross: Decimal, ytd_gross: Decimal, wage_base: Decimal) -> Decimal:
    """Portion of `gross` that is still below an annual wage-base cap."""
    if ytd_gross >= wage_base:
        return Decimal("0")
    if ytd_gross + gross > wage_base:
        return wage_base - ytd_gross
    return gross


def social_security(
    gross: Decimal, ytd_gross: Decimal = Decimal("0"), year: int | None = None
) -> tuple:
    """Return (employee_ss, employer_ss) honouring the annual wage-base cap
    for `year` (the newest SlowBooks has when None)."""
    taxable = _capped_wages(
        Decimal(str(gross)), Decimal(str(ytd_gross)), ss_wage_base(year)
    )
    amt = _q(taxable * SS_RATE)
    return amt, amt


def medicare(gross: Decimal, ytd_gross: Decimal = Decimal("0")) -> tuple:
    """Return (employee_medicare, employer_medicare).

    Employee Medicare includes the Additional Medicare Tax (0.9%) on wages
    above $200,000; the employer share never includes the additional tax.
    """
    gross = Decimal(str(gross))
    ytd_gross = Decimal(str(ytd_gross))
    base = _q(gross * MEDICARE_RATE)
    employee = base
    annual = ytd_gross + gross
    if annual > MEDICARE_ADDITIONAL_THRESHOLD:
        if ytd_gross >= MEDICARE_ADDITIONAL_THRESHOLD:
            extra_wages = gross
        else:
            extra_wages = annual - MEDICARE_ADDITIONAL_THRESHOLD
        employee += _q(extra_wages * MEDICARE_ADDITIONAL_RATE)
    return employee, base


def futa(gross: Decimal, ytd_gross: Decimal = Decimal("0")) -> Decimal:
    """Employer FUTA tax (effective 0.6% on the first $7,000 of wages)."""
    taxable = _capped_wages(
        Decimal(str(gross)), Decimal(str(ytd_gross)), FUTA_WAGE_BASE
    )
    return _q(taxable * FUTA_EFFECTIVE_RATE)


def suta(
    gross: Decimal, ytd_gross: Decimal, rate: Decimal, wage_base: Decimal
) -> Decimal:
    """Employer state unemployment tax on wages below the state wage base."""
    taxable = _capped_wages(
        Decimal(str(gross)), Decimal(str(ytd_gross)), Decimal(str(wage_base))
    )
    return _q(taxable * Decimal(str(rate)))


def calculate_withholdings(
    gross_pay,
    *,
    pay_frequency="biweekly",
    filing_status: str = "single",
    multiple_jobs: bool = False,
    dependents_amount=Decimal("0"),
    other_income_annual=Decimal("0"),
    deductions_annual=Decimal("0"),
    extra_withholding=Decimal("0"),
    ytd_gross=Decimal("0"),
    work_state: str = "WA",
    withholding_state: str = None,
    wc_class_code: str = None,
    hours=Decimal("0"),
    pretax_deductions=Decimal("0"),
    pretax_fica=Decimal("0"),
    pretax_state=None,
    supplemental: bool = False,
    supplemental_method: str = "flat",
    regular_wages=Decimal("0"),
    ytd_supplemental=Decimal("0"),
    suta_rate: Decimal = None,
    state_allowances: int = 0,
    state_extra_withholding=Decimal("0"),
    state_rate_override=None,
    local_tax_rate=None,
    ytd_bases: dict | None = None,
    year: int | None = None,
    employee_count: int | None = None,
    state_employee_count: int | None = None,
    employer_share_applies: bool | None = None,
    prior_state_tables: bool = False,
    not_subject: dict | None = None,
    non_cash: dict | None = None,
    local_tax=None,
    local_taxable_wages=None,
) -> dict:
    """Compute a full set of payroll taxes for one employee for one pay period.

    ``ytd_bases`` is what already counts toward each annual wage base
    (routes.payroll.ytd.wage_base_ytd): "ss", "medicare" (the Additional
    Medicare threshold), "futa", "suta" (the work state's own) and "state"
    (the work state's capped taxes). Any key left out is measured by
    ``ytd_gross``, as before. ``year`` is the pay date's: the Social
    Security wage base is that year's (ss_wage_base), and so are the
    federal schedules and the state tables (#818); a year SlowBooks keeps
    no federal schedules for, or a year after the newest it keeps for the
    work or withholding state (#835), raises PayrollYearError with the
    sentence. ``prior_state_tables`` is a person's choice to go on in such
    a state (#1590): its figures (withholding, the unemployment wage base,
    the other state items) are then the newest year's it keeps, with the
    figures of ``year`` the state has published in place of the matching
    ones (#1392), and the federal figures stay ``year``'s; the federal
    refusal stands. A blank ``work_state`` figures no state taxes at all: no
    income tax, leave premiums, L&I or state unemployment (the run says the
    state is missing).

    ``pretax_deductions`` is the total of pre-tax deductions that reduce
    federal income-tax wages; ``pretax_fica`` is the subset of those that
    ALSO reduce FICA wages (Section 125 cafeteria plans, HSA) — a
    traditional 401(k) reduces income tax but not FICA, so it belongs only
    in pretax_deductions. ``pretax_state`` is the amount that reduces STATE
    income-tax wages (None = same as federal); the benefits engine tracks
    the three bases separately because a code can reduce any combination.

    ``employer_share_applies`` is the work state's paid-leave employer
    share as the agency determined it (Settings → Payroll, #825): True or
    False outranks ``employee_count`` / ``state_employee_count``; None (the
    default) follows them.

    ``not_subject`` is the part of the gross each tax does not apply to
    (#1690, an earnings type's switches): any of "federal", "state",
    "local", "ss", "medicare", "futa" and "suta". The state's own premiums
    (disability, paid leave, transit, L&I) stay on the whole gross.

    ``non_cash`` is what each of the same taxes' wages have on top of the
    gross (#1729): amounts taxable to the employee and not paid in cash. They
    are never in the gross, the net or the state's own premiums.

    ``local_tax`` is a local_tax.LocalTaxPlan (#1691) for an employee with
    local tax jurisdictions; ``local_tax_rate`` is then not used. What it
    withholds is part of ``state_other_employee``, as the flat rate's is,
    and the result carries it apart as ``local_taxes``. The earned income
    tax is figured on ``local_taxable_wages``; left out, that is the state
    taxable wages less what ``not_subject`` takes from local tax, as for the
    flat rate.

    Returns employee-side withholding, employer-side taxes, the per-state
    results, and an itemized ``detail`` map for pay-stub / form rendering.
    """
    from app.config import SUTA_RATE

    check_tables_year(year, (work_state, withholding_state), prior_state_tables)
    gross = _q(gross_pay)
    ytd = Decimal(str(ytd_gross))
    pretax = Decimal(str(pretax_deductions))
    pretax_fica_amt = Decimal(str(pretax_fica))
    pretax_state_amt = pretax if pretax_state is None else Decimal(str(pretax_state))
    pay_periods = periods_per_year(pay_frequency)
    added = {k: Decimal(str(v or 0)) for k, v in (non_cash or {}).items()}

    if gross <= 0 and not any(added.values()):
        zero = Decimal("0")
        return {
            "gross": zero,
            "federal": zero,
            "ss": zero,
            "medicare": zero,
            "state_income": zero,
            "state_other_employee": zero,
            "employer_ss": zero,
            "employer_medicare": zero,
            "futa": zero,
            "suta": zero,
            "state_other_employer": zero,
            "total_employee_tax": zero,
            "total_employer_tax": zero,
            "net": zero,
            "detail": {},
        }

    # Income-tax wages drop the full pre-tax total; FICA wages drop only the
    # cafeteria-plan / HSA subset.
    # Each tax's wages also drop the earnings it does not apply to (#1690).
    exempt = {k: Decimal(str(v or 0)) for k, v in (not_subject or {}).items()}

    def wages_of(tax: str, reduced: Decimal) -> Decimal:
        none = Decimal("0")
        more = added.get(tax, none)
        return max(none, gross + more - reduced - exempt.get(tax, none))

    fed_taxable = wages_of("federal", pretax)
    state_taxable = wages_of("state", pretax_state_amt)
    # what a local income tax is charged on: the state's wages, but for the
    # earnings local tax does or does not apply to
    local_taxable = wages_of("local", pretax_state_amt)
    ss_wages = wages_of("ss", pretax_fica_amt)
    medicare_wages = wages_of("medicare", pretax_fica_amt)
    futa_wages = wages_of("futa", pretax_fica_amt)
    # a state that counts the Section 125 amounts as unemployment wages (#1963)
    suta_wages = wages_of(
        "suta",
        Decimal("0") if suta_counts_section_125(work_state, year) else pretax_fica_amt,
    )

    # --- Federal income tax ---
    if supplemental:
        if supplemental_method == "aggregate":
            federal = supplemental_aggregate_tax(
                fed_taxable,
                regular_wages,
                pay_periods,
                filing_status,
                multiple_jobs,
                dependents_amount,
                other_income_annual,
                deductions_annual,
                year=year,
            )
        else:
            # YTD supplemental wages drive the $1M/37% mandatory-flat-rate
            # tier — without them the high-earner rate can never fire.
            federal = supplemental_federal_tax(fed_taxable, ytd_supplemental)
    else:
        federal = federal_income_tax(
            fed_taxable,
            pay_periods,
            filing_status,
            multiple_jobs,
            dependents_amount,
            other_income_annual,
            deductions_annual,
            extra_withholding,
            year=year,
        )

    bases = {k: ytd for k in ("ss", "medicare", "futa", "suta", "state")}
    for k, v in (ytd_bases or {}).items():
        if k in bases and v is not None:
            bases[k] = Decimal(str(v))

    # --- FICA (on FICA wages — Section 125 / HSA reduce these) ---
    ss_emp, ss_empr = social_security(ss_wages, bases["ss"], year)
    med_emp, med_empr = medicare(medicare_wages, bases["medicare"])

    # --- Employer unemployment taxes ---
    futa_tax = futa(futa_wages, bases["futa"])

    # --- State engine ---
    # The work-state engine drives SUTA situs and state disability/leave
    # premiums; income tax may instead follow the residence state under a
    # reciprocity agreement (see state_tax.reciprocity).
    state_kw = dict(
        state_allowances=state_allowances,
        state_extra_withholding=state_extra_withholding,
        state_rate_override=state_rate_override,
        # jurisdictions replace the flat rate (#1691)
        local_tax_rate=None if local_tax is not None else local_tax_rate,
        local_taxable=local_taxable,
        # earnings the state's income tax does not apply to (#1690) can leave
        # no taxable wages; the premiums on the gross are still due
        state_exempt_pay=exempt.get("state", Decimal("0")) > 0,
        # and wages not paid in cash (#1729) can be taxed with no gross
        non_cash_pay=any(added.get(k) for k in ("state", "local")),
        # Oregon subtracts the period's federal withholding from wages
        # before its rates (150-206-436); the other engines ignore it.
        federal_withholding=federal,
        # headcounts for the leave programs' employer share: Paid Leave
        # Oregon sizes an employer by every employee (25+), WA PFML by the
        # employees working in Washington (50+)
        employee_count=employee_count,
        state_employee_count=state_employee_count,
        # the work state's leave-program employer share as the agency
        # determined it (#825): True or False outranks the headcounts,
        # None follows them
        employer_share_applies=employer_share_applies,
    )
    engine = get_engine(work_state, year)
    state = engine.calculate(
        gross=gross,
        taxable=state_taxable,
        ytd_gross=bases["state"],
        pay_periods=pay_periods,
        hours=Decimal(str(hours)),
        filing_status=filing_status,
        wc_class_code=wc_class_code,
        **state_kw,
    )

    state_income = state.income_tax
    if (
        withholding_state
        and (work_state or "").strip().upper() != withholding_state.strip().upper()
    ):
        wh = get_engine(withholding_state, year).calculate(
            gross=gross,
            taxable=state_taxable,
            ytd_gross=bases["state"],
            pay_periods=pay_periods,
            hours=Decimal(str(hours)),
            filing_status=filing_status,
            wc_class_code=wc_class_code,
            **state_kw,
        )
        state_income = wh.income_tax
        # the reciprocity state's income tax replaces the work state's, and
        # its detail line should say so on the stub
        for k in list(state.detail):
            if k.endswith("income tax") and not k.endswith("local income tax"):
                state.detail.pop(k)
        for k, v in wh.detail.items():
            if k.endswith("income tax") and not k.endswith("local income tax"):
                state.detail[k] = v

    rate = Decimal(str(suta_rate)) if suta_rate is not None else Decimal(str(SUTA_RATE))
    if (work_state or "").strip():
        suta_tax = suta(suta_wages, bases["suta"], rate, engine.suta_wage_base)
    else:
        # no work state, no SUTA situs: nothing is charged until it is set
        suta_tax = Decimal("0.00")

    employee_other = state.employee_other
    local_taxes = None
    if local_tax is not None:
        # --- Local taxes from jurisdictions (#1691) ---
        if local_taxable_wages is None:
            # the state's wages, less the earnings a local income tax does
            # not apply to (#1690)
            local_taxable_wages = local_taxable
        local_taxes = local_tax.figure(
            local_taxable_wages,
            room=gross
            - pretax
            - (federal + state_income + employee_other + ss_emp + med_emp),
        )
        employee_other += local_taxes.total

    total_employee = federal + state_income + employee_other + ss_emp + med_emp
    total_employer = ss_empr + med_empr + futa_tax + suta_tax + state.employer_other
    net = gross - total_employee - pretax

    detail = {
        "federal_income_tax": federal,
        "social_security_employee": ss_emp,
        "medicare_employee": med_emp,
        "state_income_tax": state_income,
        "pretax_deductions": _q(pretax),
        "employer_social_security": ss_empr,
        "employer_medicare": med_empr,
        "futa": futa_tax,
        "suta": suta_tax,
    }
    detail.update(state.detail)
    detail["state_income_tax"] = state_income
    if local_taxes is not None:
        detail.update(local_taxes.detail)

    result = {
        "gross": gross,
        "federal": federal,
        "ss": ss_emp,
        "medicare": med_emp,
        "state_income": state_income,
        "state_other_employee": employee_other,
        "employer_ss": ss_empr,
        "employer_medicare": med_empr,
        "futa": futa_tax,
        "suta": suta_tax,
        "state_other_employer": state.employer_other,
        "total_employee_tax": _q(total_employee),
        "total_employer_tax": _q(total_employer),
        "net": _q(net),
        "detail": detail,
    }
    if local_taxes is not None:
        result["local_taxes"] = local_taxes
    return result
