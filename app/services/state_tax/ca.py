# ============================================================================
# California State payroll engine.
# ----------------------------------------------------------------------------
# California withholds a progressive state income tax plus the State Disability
# Insurance (SDI) premium. Since 2024 (SB 951) SDI has no taxable-wage cap, so
# it applies to the full gross with no ceiling.
#
# Income tax follows EDD Method B (Exact Calculation Method) for 2026:
#   Step 1  wages at or under the Low Income Exemption (Table 1) → no tax
#   Step 2  additional allowances for estimated deductions (Table 2) — NOT
#           modelled: SlowBooks keeps one allowance count per employee (the
#           regular allowances) and has no field for the DE 4 "estimated
#           deductions" allowances, so none are subtracted.
#   Step 3  less the standard deduction (Table 3)
#   Step 4  the annual rate table for the filing status (Tables 5, 6, 7)
#   Step 5  less the exemption allowance credit (Table 4) per allowance
#
# Sources (verified 2026-10-31):
#   * EDD, "California Withholding Schedules for 2026 — Method B, Exact
#     Calculation Method", Tables 1, 3, 4 (page 5) and the Annual Payroll
#     Period Tables 5-7 (page 6).
#     https://edd.ca.gov/siteassets/files/pdf_pub_ctr/26methb.pdf
#   * EDD, DE 44 Rev. 52 (4-26), California Employer's Guide, "2026 Payroll
#     Tax Rates, Taxable Wage Limits, and Maximum Benefit Amounts": SDI 1.3%
#     with no taxable wage limit; UI taxable wage limit $7,000.
#     https://edd.ca.gov/siteassets/files/pdf_pub_ctr/de44.pdf
#   2027: see CA_YEARS[2027] and its sources above _BRACKETS_2027.
# ============================================================================

from decimal import Decimal

from app.services.accounting import _q
from app.services.state_tax.base import StateEngine, StateTaxResult

# --- CA State Disability Insurance ------------------------------------------
# DE 44 Rev. 52: "The 2026 SDI withholding rate is 1.3 percent (.013)";
# "There is no SDI taxable wage limit beginning January 1, 2024."
SDI_RATE = Decimal("0.013")  # employee only, NO wage cap

# --- CA income tax, Method B 2026 ------------------------------------------
# Table 3 — Standard Deduction, annual. $5,706 for Single (also "Dual Income
# Married or Married with Multiple Employers") and for Married claiming 0 or
# 1 allowances; $11,412 for Married claiming 2 or more and for Unmarried Head
# of Household.
STD_DEDUCTION_LOW = Decimal("5706")
STD_DEDUCTION_HIGH = Decimal("11412")

# Table 1 — Low Income Exemption, annual: no tax is withheld when wages are
# at or under $18,896 (Single; Married 0-1 allowances) / $37,791 (Married 2+
# allowances; Head of Household).
LOW_INCOME_EXEMPTION_LOW = Decimal("18896")
LOW_INCOME_EXEMPTION_HIGH = Decimal("37791")

# Table 4 — Exemption Allowance credit, annual, per allowance claimed on the
# DE 4 or Form W-4: $168.30 (0 allowances → $0.00).
EXEMPTION_CREDIT = Decimal("168.30")

# Annual progressive brackets as ascending (lower_bound, marginal_rate) pairs
# — Tables 5 (Single), 6 (Married) and 7 (Unmarried/Head of Household).
# Cumulative tax is derived in _tax_from_brackets; the derived amounts match
# the tables' "Plus" column to the cent.
_BRACKETS = {
    "single": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("11079"), Decimal("0.022")),
        (Decimal("26264"), Decimal("0.044")),
        (Decimal("41452"), Decimal("0.066")),
        (Decimal("57542"), Decimal("0.088")),
        (Decimal("72724"), Decimal("0.1023")),
        (Decimal("371479"), Decimal("0.1133")),
        (Decimal("445771"), Decimal("0.1243")),
        (Decimal("742953"), Decimal("0.1353")),
        (Decimal("1000000"), Decimal("0.1463")),
    ],
    "married": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("22158"), Decimal("0.022")),
        (Decimal("52528"), Decimal("0.044")),
        (Decimal("82904"), Decimal("0.066")),
        (Decimal("115084"), Decimal("0.088")),
        (Decimal("145448"), Decimal("0.1023")),
        (Decimal("742958"), Decimal("0.1133")),
        (Decimal("891542"), Decimal("0.1243")),
        (Decimal("1000000"), Decimal("0.1353")),
        (Decimal("1485906"), Decimal("0.1463")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("22173"), Decimal("0.022")),
        (Decimal("52530"), Decimal("0.044")),
        (Decimal("67716"), Decimal("0.066")),
        (Decimal("83805"), Decimal("0.088")),
        (Decimal("98990"), Decimal("0.1023")),
        (Decimal("505208"), Decimal("0.1133")),
        (Decimal("606251"), Decimal("0.1243")),
        (Decimal("1000000"), Decimal("0.1353")),
        (Decimal("1010417"), Decimal("0.1463")),
    ],
}


# --- 2025 (a run dated 2025, #818) ----------------------------------------
# EDD, "California Withholding Schedules for 2025 — Method B, Exact
# Calculation Method": Table 1 $18,368 / $36,736, Table 3 $5,540 / $11,080,
# Table 4 $163.90 per allowance, Annual Payroll Period Tables 5-7.
# https://edd.ca.gov/siteassets/files/pdf_pub_ctr/25methb.pdf
# EDD DE 44 (2025): "The 2025 SDI withholding rate is 1.2 percent (.012)";
# UI taxable wage limit $7,000.
_BRACKETS_2025 = {
    "single": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("10756"), Decimal("0.022")),
        (Decimal("25499"), Decimal("0.044")),
        (Decimal("40245"), Decimal("0.066")),
        (Decimal("55866"), Decimal("0.088")),
        (Decimal("70606"), Decimal("0.1023")),
        (Decimal("360659"), Decimal("0.1133")),
        (Decimal("432787"), Decimal("0.1243")),
        (Decimal("721314"), Decimal("0.1353")),
        (Decimal("1000000"), Decimal("0.1463")),
    ],
    "married": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("21512"), Decimal("0.022")),
        (Decimal("50998"), Decimal("0.044")),
        (Decimal("80490"), Decimal("0.066")),
        (Decimal("111732"), Decimal("0.088")),
        (Decimal("141212"), Decimal("0.1023")),
        (Decimal("721318"), Decimal("0.1133")),
        (Decimal("865574"), Decimal("0.1243")),
        (Decimal("1000000"), Decimal("0.1353")),
        (Decimal("1442628"), Decimal("0.1463")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("21527"), Decimal("0.022")),
        (Decimal("51000"), Decimal("0.044")),
        (Decimal("65744"), Decimal("0.066")),
        (Decimal("81364"), Decimal("0.088")),
        (Decimal("96107"), Decimal("0.1023")),
        (Decimal("490493"), Decimal("0.1133")),
        (Decimal("588593"), Decimal("0.1243")),
        (Decimal("980987"), Decimal("0.1353")),
        (Decimal("1000000"), Decimal("0.1463")),
    ],
}

# --- 2027 (#835) -------------------------------------------------------------
# EDD, "California Withholding Schedules for 2027 — Method B, Exact
# Calculation Method" (read 2026-12-08), Table 1 Annual "$19,528 $19,528
# $39,056 $39,056", Table 3 Annual "$5,900 $5,900 $11,800 $11,800", Table 4
# one allowance Annual "$173.80", Annual Payroll Period Tables 5-7 below (the
# derived cumulative amounts equal their "plus" column to the cent:
# $113,503.58 single at $1,000,000, $170,186.27 married at $1,536,426,
# $109,900.85 head of household at $1,034,000).
# https://edd.ca.gov/siteassets/files/pdf_pub_ctr/27methb.pdf
# EDD, Rates and Withholding (edd.ca.gov/en/payroll_taxes/rates_and_withholding/):
# "The SDI withholding rate for 2027 is 1.4 percent."; UI "The taxable wage
# limit is $7,000 per employee, per calendar year."
_BRACKETS_2027 = {
    "single": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("11456"), Decimal("0.022")),
        (Decimal("27157"), Decimal("0.044")),
        (Decimal("42861"), Decimal("0.066")),
        (Decimal("59498"), Decimal("0.088")),
        (Decimal("75197"), Decimal("0.1023")),
        (Decimal("384109"), Decimal("0.1133")),
        (Decimal("460927"), Decimal("0.1243")),
        (Decimal("768213"), Decimal("0.1353")),
        (Decimal("1000000"), Decimal("0.1463")),
    ],
    "married": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("22912"), Decimal("0.022")),
        (Decimal("54314"), Decimal("0.044")),
        (Decimal("85722"), Decimal("0.066")),
        (Decimal("118996"), Decimal("0.088")),
        (Decimal("150394"), Decimal("0.1023")),
        (Decimal("768218"), Decimal("0.1133")),
        (Decimal("921854"), Decimal("0.1243")),
        (Decimal("1000000"), Decimal("0.1353")),
        (Decimal("1536426"), Decimal("0.1463")),
    ],
    "head_of_household": [
        (Decimal("0"), Decimal("0.011")),
        (Decimal("22927"), Decimal("0.022")),
        (Decimal("54316"), Decimal("0.044")),
        (Decimal("70018"), Decimal("0.066")),
        (Decimal("86654"), Decimal("0.088")),
        (Decimal("102356"), Decimal("0.1023")),
        (Decimal("522385"), Decimal("0.1133")),
        (Decimal("626864"), Decimal("0.1243")),
        (Decimal("1000000"), Decimal("0.1353")),
        (Decimal("1034000"), Decimal("0.1463")),
    ],
}

# Each year's figures (#818). The module constants above are 2026's.
CA_YEARS = {
    2025: {
        "sdi_rate": Decimal("0.012"),
        "std_deduction_low": Decimal("5540"),
        "std_deduction_high": Decimal("11080"),
        "low_income_low": Decimal("18368"),
        "low_income_high": Decimal("36736"),
        "exemption_credit": Decimal("163.90"),
        "brackets": _BRACKETS_2025,
        "suta_wage_base": Decimal("7000"),
    },
    2026: {
        "sdi_rate": SDI_RATE,
        "std_deduction_low": STD_DEDUCTION_LOW,
        "std_deduction_high": STD_DEDUCTION_HIGH,
        "low_income_low": LOW_INCOME_EXEMPTION_LOW,
        "low_income_high": LOW_INCOME_EXEMPTION_HIGH,
        "exemption_credit": EXEMPTION_CREDIT,
        "brackets": _BRACKETS,
        "suta_wage_base": Decimal("7000"),
    },
    2027: {
        "sdi_rate": Decimal("0.014"),
        "std_deduction_low": Decimal("5900"),
        "std_deduction_high": Decimal("11800"),
        "low_income_low": Decimal("19528"),
        "low_income_high": Decimal("39056"),
        "exemption_credit": Decimal("173.80"),
        "brackets": _BRACKETS_2027,
        "suta_wage_base": Decimal("7000"),
    },
}


def _tax_from_brackets(wage: Decimal, brackets) -> Decimal:
    """Progressive tax on `wage` given ascending (lower_bound, rate) brackets."""
    if wage <= 0:
        return Decimal("0")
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


class CAEngine(StateEngine):
    state_code: str = "CA"
    # DE 44 Rev. 52: "The 2026 taxable wage limit is $7,000 per employee."
    suta_wage_base: Decimal = Decimal("7000")

    def __init__(self, year: int = 2026) -> None:
        self.year = year
        self.t = CA_YEARS[year]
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
        fs = filing_status if filing_status in t["brackets"] else "single"
        # The employee's "State W-4 allowances" are the DE 4 regular
        # allowances; the pay run passes them as state_allowances.
        allowances = max(0, int(_extra.get("state_allowances") or 0))
        extra = Decimal(str(_extra.get("state_extra_withholding") or 0))

        # Married with 2+ allowances and Head of Household use the higher
        # standard deduction and low-income exemption (Tables 1 and 3).
        high = fs == "head_of_household" or (fs == "married" and allowances >= 2)
        std_deduction = t["std_deduction_high"] if high else t["std_deduction_low"]
        low_income = t["low_income_high"] if high else t["low_income_low"]

        # Income tax — annualize, apply Method B, divide back to the period.
        annual = taxable * pay_periods
        if annual <= low_income:
            annual_tax = Decimal("0")  # Step 1: low income exemption
        else:
            annual_taxable = max(Decimal("0"), annual - std_deduction)  # Step 3
            annual_tax = _tax_from_brackets(annual_taxable, t["brackets"][fs])  # 4
            annual_tax -= t["exemption_credit"] * allowances  # Step 5
            if annual_tax < 0:
                annual_tax = Decimal("0")
        income_tax = _q(max(Decimal("0"), _q(annual_tax / pay_periods) + extra))

        # SDI — the year's rate on full gross, employee only, no wage cap.
        sdi = _q(gross * t["sdi_rate"])

        return StateTaxResult(
            income_tax=income_tax,
            employee_other=sdi,
            employer_other=Decimal("0.00"),
            detail={
                "CA income tax": income_tax,
                "CA SDI": sdi,
            },
        )
