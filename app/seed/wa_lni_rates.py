# ============================================================================
# WA L&I — workers' compensation premium rates by risk classification.
# Unlike most payroll taxes, L&I is assessed PER HOUR WORKED, not as a % of
# wages. Each class has a composite hourly rate; a portion may be deducted
# from the worker, the remainder is the employer's expense.
#
# Figures: WA Dept. of Labor & Industries, "2026 Hourly Rates by Risk
# Classification Code and Fund" — the Composite Rate and Payroll Deduction
# columns, which "assume an experience factor of 1.0000" (the base rates; an
# employer's rate notice applies its own experience factor).
# https://lni.wa.gov/insurance/_docs/2026RatesByClassCodeFund.pdf
# Class titles from WAC 296-17A (app.leg.wa.gov). Verified 2026-10-31.
#
# A run dated 2025 uses L&I's "2025 Hourly Rates by Risk Classification Code
# and Fund" (WA_LNI_RATES_2025, the same two columns), #818.
# https://lni.wa.gov/insurance/_docs/2025RatesByClassCodeFund.pdf
# ============================================================================

from decimal import Decimal

# class_code -> {"total": hourly composite, "employee": hourly worker deduction}
WA_LNI_RATES = {
    "4904": {
        "total": Decimal("0.2223"),
        "employee": Decimal("0.10070"),
    },  # Clerical office, N.O.C.
    "5206": {
        "total": Decimal("0.9828"),
        "employee": Decimal("0.21480"),
    },  # Permanent yard or shop operations (construction, logging, trucking)
    "6303": {
        "total": Decimal("0.3019"),
        "employee": Decimal("0.11335"),
    },  # Outside sales personnel / messengers
    "0101": {
        "total": Decimal("2.0272"),
        "employee": Decimal("0.35320"),
    },  # Excavation work and land clearing, N.O.C.
    "0510": {
        "total": Decimal("4.6938"),
        "employee": Decimal("0.78965"),
    },  # Wood frame building construction or alterations, N.O.C.
    "0507": {
        "total": Decimal("5.7930"),
        "employee": Decimal("1.00340"),
    },  # Roofwork construction and repair
    "3905": {
        "total": Decimal("0.5126"),
        "employee": Decimal("0.16165"),
    },  # Restaurants, N.O.C.
    "3909": {
        "total": Decimal("0.8528"),
        "employee": Decimal("0.22775"),
    },  # Caterers
    "7100": {
        "total": Decimal("0.2325"),
        "employee": Decimal("0.10080"),
    },  # Exempt limited liability company members, N.O.C.
}

WA_LNI_RATES_2025 = {
    "4904": {"total": Decimal("0.2051"), "employee": Decimal("0.09315")},
    "5206": {"total": Decimal("1.0400"), "employee": Decimal("0.22015")},
    "6303": {"total": Decimal("0.2839"), "employee": Decimal("0.10540")},
    "0101": {"total": Decimal("2.0977"), "employee": Decimal("0.36130")},
    "0510": {"total": Decimal("4.7435"), "employee": Decimal("0.80875")},
    "0507": {"total": Decimal("5.8440"), "employee": Decimal("1.05730")},
    "3905": {"total": Decimal("0.4851"), "employee": Decimal("0.15460")},
    "3909": {"total": Decimal("0.7559"), "employee": Decimal("0.20615")},
    "7100": {"total": Decimal("0.2141"), "employee": Decimal("0.09320")},
}

# A run dated 2027 (#835): L&I's "2027 Hourly Rates by Risk Classification
# Code and Fund", the same two columns ("Comp. Rate*" and "Payroll
# Deduction*", which "assume an experience factor of 1.0000"), listed on
# lni.wa.gov/Rates as "Adopted 2027 base rates by classification code and
# fund". https://www.lni.wa.gov/insurance/_docs/2027RatesByClassCodeFund.pdf
# (read 2026-12-08; the PDF prints class 0101 as 101 and so on).
WA_LNI_RATES_2027 = {
    "4904": {"total": Decimal("0.2309"), "employee": Decimal("0.10425")},
    "5206": {"total": Decimal("0.8966"), "employee": Decimal("0.20975")},
    "6303": {"total": Decimal("0.3151"), "employee": Decimal("0.11760")},
    "0101": {"total": Decimal("1.9777"), "employee": Decimal("0.36740")},
    "0510": {"total": Decimal("4.7452"), "employee": Decimal("0.80930")},
    "0507": {"total": Decimal("6.0407"), "employee": Decimal("1.05940")},
    "3905": {"total": Decimal("0.5478"), "employee": Decimal("0.16920")},
    "3909": {"total": Decimal("0.9695"), "employee": Decimal("0.25300")},
    "7100": {"total": Decimal("0.2418"), "employee": Decimal("0.10435")},
}

WA_LNI_RATES_BY_YEAR = {
    2025: WA_LNI_RATES_2025,
    2026: WA_LNI_RATES,
    2027: WA_LNI_RATES_2027,
}

# Fallback when an employee has no class code or an unknown one. This is a
# placeholder, not an L&I figure: the right rate is the one on the
# employer's rate notice for the employee's class.
WA_LNI_DEFAULT = {"total": Decimal("0.2000"), "employee": Decimal("0.0800")}


def get_lni_rate(class_code: str | None, year: int | None = None) -> dict:
    """Return {'total', 'employee'} hourly L&I rates for a risk class code,
    from `year`'s table (2026's when None or a year with no table)."""
    rates = WA_LNI_RATES_BY_YEAR.get(year, WA_LNI_RATES)
    if class_code and class_code in rates:
        return rates[class_code]
    return WA_LNI_DEFAULT
