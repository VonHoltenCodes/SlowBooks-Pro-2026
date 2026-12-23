# ============================================================================
# New York State payroll engine.
# ----------------------------------------------------------------------------
# New York withholds a progressive state income tax plus two employee-side
# insurance premiums:
#   * NY State Disability Insurance (SDI) — 0.5% of gross, capped at $0.60/week
#   * NY Paid Family Leave (PFL) — % of gross, with an annual maximum
#
# Income tax follows NYS-50-T-NYS Method II (Exact Calculation Method):
#   Step 1  wages less the deduction allowance (Table B: $7,400 single /
#           $7,950 married) and $1,000 per exemption (Table C) = net wages
#   Steps 2-5  the Annual Tax Rate Schedule for the marital status: net wages
#           less column 3, times column 4, plus column 5. Net wages of
#           $1,077,550 (single) / $2,155,350 (married) and over use Method III
#           (Top Income Tax Rates Method): annualized net wages times one rate.
# New York has only single and married schedules; head of household uses
# the single schedule (the publication's "Single or Head of Household").
#
# Sources (verified 2026-10-31):
#   * NYS Department of Taxation and Finance, NYS-50-T-NYS (1/26), New York
#     State Withholding Tax Tables and Methods, effective January 1, 2026:
#     Tables A-C (pages 14-15), Method II annual schedules (pages 17 and 19),
#     Method III (page 22).
#     https://www.tax.ny.gov/pdf/publications/withholding/nys50_t_nys.pdf
#   * NY Paid Family Leave, "2026 Paid Family Leave": "employees will
#     contribute 0.432% of their gross wages per pay period, with a maximum
#     annual contribution of $411.91." https://paidfamilyleave.ny.gov/2026
#     (2027: 0.452%, $451.81 maximum, per the DFS decision of 2026-08-31.)
#   * NY DOL, "NYS-45 Quarterly Reporting", UI wage base: "2026 - $17,600"
#     (from 2026 the base is 18% of the state average annual wage).
#     https://dol.ny.gov/nys-45-quarterly-reporting
#   * NY Workers' Compensation Law §209: DBL employee contribution of 0.5% of
#     wages, not more than 60 cents a week (statutory, unchanged).
#   2027 (#835, #1392): NY_YEARS[2027] and its sources above _SCHEDULE_2027.
# ============================================================================

from decimal import Decimal

from app.services.accounting import _q
from app.services.state_tax.base import StateEngine, StateTaxResult

WEEKS_PER_YEAR = Decimal("52")

# --- NY State Disability Insurance ------------------------------------------
SDI_RATE = Decimal("0.005")  # 0.5% of gross, employee (WCL §209)
SDI_WEEKLY_CAP = Decimal("0.60")  # statutory weekly maximum

# --- NY Paid Family Leave (2026) --------------------------------------------
PFL_RATE = Decimal("0.00432")  # 0.432% of gross wages
PFL_ANNUAL_MAX = Decimal("411.91")  # maximum annual employee contribution

# --- NY income tax, NYS-50-T-NYS (1/26) Method II ---------------------------
# Table B — deduction allowance, annual. Head of household uses single.
DEDUCTION_ALLOWANCE = {
    "single": Decimal("7400"),
    "head_of_household": Decimal("7400"),
    "married": Decimal("7950"),
}
# Table C — exemption allowance, annual, per exemption claimed on the IT-2104.
EXEMPTION_ALLOWANCE = Decimal("1000")

# Annual Tax Rate Schedule rows as (column 1 "at least", column 4 rate,
# column 5 add-on). The published column 5 figures are rounded to the
# dollar, so they are carried as printed rather than re-derived.
_SCHEDULE = {
    "single": [
        (Decimal("0"), Decimal("0.0390"), Decimal("0")),
        (Decimal("8500"), Decimal("0.0440"), Decimal("332")),
        (Decimal("11700"), Decimal("0.0515"), Decimal("472")),
        (Decimal("13900"), Decimal("0.0540"), Decimal("586")),
        (Decimal("80650"), Decimal("0.0590"), Decimal("4190")),
        (Decimal("96800"), Decimal("0.0703"), Decimal("5143")),
        (Decimal("107650"), Decimal("0.0753"), Decimal("5906")),
        (Decimal("157650"), Decimal("0.0640"), Decimal("9673")),
        (Decimal("215400"), Decimal("0.1144"), Decimal("13369")),
        (Decimal("265400"), Decimal("0.0735"), Decimal("19091")),
    ],
    "married": [
        (Decimal("0"), Decimal("0.0390"), Decimal("0")),
        (Decimal("8500"), Decimal("0.0440"), Decimal("332")),
        (Decimal("11700"), Decimal("0.0515"), Decimal("472")),
        (Decimal("13900"), Decimal("0.0540"), Decimal("586")),
        (Decimal("80650"), Decimal("0.0590"), Decimal("4190")),
        (Decimal("96800"), Decimal("0.0657"), Decimal("5143")),
        (Decimal("107650"), Decimal("0.0707"), Decimal("5855")),
        (Decimal("157650"), Decimal("0.0801"), Decimal("9388")),
        (Decimal("211550"), Decimal("0.0640"), Decimal("13708")),
        (Decimal("323200"), Decimal("0.1349"), Decimal("20854")),
        (Decimal("373200"), Decimal("0.0735"), Decimal("27600")),
        (Decimal("1077550"), Decimal("0.0765"), Decimal("79369")),
    ],
}
_SCHEDULE["head_of_household"] = _SCHEDULE["single"]

# Method III — Top Income Tax Rates Method: annualized net wages at or over
# the threshold are multiplied by one rate (column 3), no add-on.
_METHOD_III_THRESHOLD = {
    "single": Decimal("1077550"),
    "head_of_household": Decimal("1077550"),
    "married": Decimal("2155350"),
}
_METHOD_III = [  # (at least, rate) — the same for single and married
    (Decimal("25000000"), Decimal("0.1170")),
    (Decimal("5000000"), Decimal("0.1110")),
    (Decimal("0"), Decimal("0.1045")),
]


# --- 2027 (#835, #1392) ------------------------------------------------------
# NYS Department of Taxation and Finance, NYS-50-T-NYS (1/27), New York State
# Withholding Tax Tables and Methods, "Effective January 1, 2027 - December
# 31, 2027" (https://www.tax.ny.gov/forms/publications/wt/nys50-t-nys.htm,
# read 2026-12-12): "effective for payrolls made on or after January 1, 2027,
# employers must use the revised withholding tax tables and methods in this
# publication". Table B annual deduction allowance "Single | 7,400 | Married
# | 7,950"; Table C "Based on a full year exemption of $1,000"; Method 2
# Annual Tax Rate Schedules, single lines 1-10 and married lines 1-12 as
# below (columns 3, 4 and 5); Method 3 Single Table "$1,077,550 | $5,000,000
# | 0.1045", "5,000,000 | 25,000,000 | 0.1110", "25,000,000 | | 0.1170";
# Married Table the same from "$2,155,350".
#   * Paid Family Leave, "New York Paid Family Leave Updates for 2027"
#     (https://paidfamilyleave.ny.gov/2027): "For 2027, employees will
#     contribute 0.452% of their gross wages per pay period, with a maximum
#     annual contribution of $451.81."
#   * NY DOL, Unemployment Insurance Wage Base Archive
#     (https://dol.ny.gov/bizserve/ui/prg/rate/wbarchive): "2027 - $18,600".
#   * Workers' Compensation Board, Disability and Paid Family Leave Benefits
#     for employers (https://www.wcb.ny.gov/content/main/DisabilityBenefits/
#     employer-disability-benefits.jsp): "An employee's contribution is
#     computed at the rate of one-half of one percent of their wages, but no
#     more than sixty cents a week." (WCL §209; no year limit.)
_SCHEDULE_2027 = {
    "single": [
        (Decimal("0"), Decimal("0.0380"), Decimal("0")),
        (Decimal("8500"), Decimal("0.0430"), Decimal("323")),
        (Decimal("11700"), Decimal("0.0505"), Decimal("461")),
        (Decimal("13900"), Decimal("0.0530"), Decimal("572")),
        (Decimal("80650"), Decimal("0.0580"), Decimal("4109")),
        (Decimal("96800"), Decimal("0.0694"), Decimal("5046")),
        (Decimal("107650"), Decimal("0.0744"), Decimal("5799")),
        (Decimal("157650"), Decimal("0.0630"), Decimal("9517")),
        (Decimal("215400"), Decimal("0.1187"), Decimal("13155")),
        (Decimal("265400"), Decimal("0.0735"), Decimal("19091")),
    ],
    "married": [
        (Decimal("0"), Decimal("0.0380"), Decimal("0")),
        (Decimal("8500"), Decimal("0.0430"), Decimal("323")),
        (Decimal("11700"), Decimal("0.0505"), Decimal("461")),
        (Decimal("13900"), Decimal("0.0530"), Decimal("572")),
        (Decimal("80650"), Decimal("0.0580"), Decimal("4109")),
        (Decimal("96800"), Decimal("0.0647"), Decimal("5046")),
        (Decimal("107650"), Decimal("0.0697"), Decimal("5748")),
        (Decimal("157650"), Decimal("0.0792"), Decimal("9231")),
        (Decimal("211550"), Decimal("0.0630"), Decimal("13497")),
        (Decimal("323200"), Decimal("0.1414"), Decimal("20531")),
        (Decimal("373200"), Decimal("0.0735"), Decimal("27599")),
        (Decimal("1077550"), Decimal("0.0765"), Decimal("79369")),
    ],
}
_SCHEDULE_2027["head_of_household"] = _SCHEDULE_2027["single"]

# Every figure the engine uses, by the year of the pay date (#818, #835).
NY_YEARS = {
    2026: {
        "deduction_allowance": DEDUCTION_ALLOWANCE,
        "exemption_allowance": EXEMPTION_ALLOWANCE,
        "schedule": _SCHEDULE,
        "method_iii_threshold": _METHOD_III_THRESHOLD,
        "method_iii": _METHOD_III,
        "sdi_rate": SDI_RATE,
        "sdi_weekly_cap": SDI_WEEKLY_CAP,
        "pfl_rate": PFL_RATE,
        "pfl_annual_max": PFL_ANNUAL_MAX,
        "suta_wage_base": Decimal("17600"),
    },
    2027: {
        "deduction_allowance": {
            "single": Decimal("7400"),
            "head_of_household": Decimal("7400"),
            "married": Decimal("7950"),
        },
        "exemption_allowance": Decimal("1000"),
        "schedule": _SCHEDULE_2027,
        "method_iii_threshold": {
            "single": Decimal("1077550"),
            "head_of_household": Decimal("1077550"),
            "married": Decimal("2155350"),
        },
        "method_iii": [
            (Decimal("25000000"), Decimal("0.1170")),
            (Decimal("5000000"), Decimal("0.1110")),
            (Decimal("0"), Decimal("0.1045")),
        ],
        "sdi_rate": Decimal("0.005"),
        "sdi_weekly_cap": Decimal("0.60"),
        "pfl_rate": Decimal("0.00452"),
        "pfl_annual_max": Decimal("451.81"),
        "suta_wage_base": Decimal("18600"),
    },
}


def _annual_tax(net: Decimal, fs: str, t: dict | None = None) -> Decimal:
    """NYS-50-T-NYS Method II / III annualized tax on annual net wages, with
    the figures of `t` (a NY_YEARS entry; 2026's when None)."""
    t = t or NY_YEARS[2026]
    if net <= 0:
        return Decimal("0")
    if net >= t["method_iii_threshold"][fs]:
        for floor, rate in t["method_iii"]:
            if net >= floor:
                return net * rate
    row = t["schedule"][fs][0]
    for candidate in t["schedule"][fs]:
        if net >= candidate[0]:
            row = candidate
    lower, rate, add = row
    return (net - lower) * rate + add


class NYEngine(StateEngine):
    state_code: str = "NY"
    # NY DOL: UI wage base "2026 - $17,600" (2025 was $12,800).
    suta_wage_base: Decimal = Decimal("17600")

    def __init__(self, year: int = 2026) -> None:
        self.year = year
        self.t = NY_YEARS[year]
        self.suta_wage_base = self.t["suta_wage_base"]

    def calculate(
        self,
        *,
        gross: Decimal,
        taxable: Decimal,
        ytd_gross: Decimal,
        pay_periods: int,
        hours: Decimal,
        filing_status: str,
        wc_class_code: str | None,
        **_extra,
    ) -> StateTaxResult:
        if (gross <= 0 and not _extra.get("non_cash_pay")) or (
            taxable <= 0 and not _extra.get("state_exempt_pay")
        ):
            return StateTaxResult()

        t = self.t
        fs = filing_status if filing_status in t["schedule"] else "single"
        # IT-2104 exemptions arrive as the employee's state allowances.
        exemptions = max(0, int(_extra.get("state_allowances") or 0))
        extra = Decimal(str(_extra.get("state_extra_withholding") or 0))

        # Income tax — annualize, subtract the deduction and exemption
        # allowances (Step 1), apply the annual schedule, divide back down.
        annual = taxable * pay_periods
        net = (
            annual
            - t["deduction_allowance"][fs]
            - t["exemption_allowance"] * exemptions
        )
        annual_tax = _annual_tax(net, fs, t)
        income_tax = _q(max(Decimal("0"), _q(annual_tax / pay_periods) + extra))

        # SDI — 0.5% of gross, capped at $0.60/week converted to a period cap.
        period_cap = t["sdi_weekly_cap"] * WEEKS_PER_YEAR / Decimal(pay_periods)
        sdi = gross * t["sdi_rate"]
        if sdi > period_cap:
            sdi = period_cap
        sdi = _q(sdi)

        # PFL — flat rate of gross, bounded by the annual contribution maximum.
        pfl = gross * t["pfl_rate"]
        ytd_pfl = Decimal(str(ytd_gross)) * t["pfl_rate"]
        remaining = t["pfl_annual_max"] - ytd_pfl
        if remaining < 0:
            remaining = Decimal("0")
        if pfl > remaining:
            pfl = remaining
        pfl = _q(pfl)

        return StateTaxResult(
            income_tax=income_tax,
            employee_other=sdi + pfl,
            employer_other=Decimal("0.00"),
            detail={
                "NY income tax": income_tax,
                "NY SDI": sdi,
                "NY PFL": pfl,
            },
        )
