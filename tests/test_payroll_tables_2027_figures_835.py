"""The 2027 state figures SlowBooks has, each from the state's own 2027
publication (#835).

Every expected figure is the publication's, and each withholding check is
worked from the publication's own table or example: EDD Method B 2027
(Example E), Iowa's 2027 formula (Example 1), Missouri's 2027 formula
(its example), Nebraska 2027 Circular EN Table 7, Oklahoma OW-2 (2027)
Table 7, South Carolina WH-1603F (2027), Kentucky 42A003 (TCF) 2027 (both
examples), Colorado DR 1098 (2027), ESD's 2027 Paid Leave rate and L&I's
adopted 2027 hourly rates; from #1392, New York's NYS-50-T-NYS (1/27)
(its eight Method 2 examples and its annual schedules), Pennsylvania's
3.07% and 2027 UC rates, and the Texas, South Dakota and Wyoming
unemployment wage bases; from #1590, Alabama, Alaska, Connecticut, the
District of Columbia, Indiana, Maine, Michigan, New Jersey, Ohio, Utah,
West Virginia and Wisconsin (Alabama, DC, New Jersey, Ohio, Utah, West
Virginia and Wisconsin from the withholding tables still in force on
2027-01-01, whose figures equal 2026's); from #1392 again, Illinois's
2027 IL-700-T (its automated payroll example), North Carolina's 2027 NC-30
(its annualized example) and Montana's 2027 guide (its annual tables).
"""

from decimal import ROUND_HALF_UP, Decimal

from app.seed.wa_lni_rates import get_lni_rate
from app.services import state_tax
from app.services.state_tax import get_engine, state_tables_year
from app.services.state_tax.tables import STATES
from app.services.state_tax.tables_2027 import (
    STATES_2027,
    VERIFIED_2027,
    WAITING_2027,
)

D = Decimal
CENT = D("0.01")
READY_2027 = {
    "OR",
    "AZ",
    "CA",
    "WA",
    "CO",
    "FL",
    "IA",
    "ID",
    "KS",
    "KY",
    "MO",
    "NE",
    "NH",
    "NV",
    "NY",
    "OK",
    "PA",
    "SC",
    "SD",
    "TX",
    "WY",
    # #1590
    "AK",
    "AL",
    "CT",
    "DC",
    "IN",
    "ME",
    "MI",
    "NJ",
    "OH",
    "UT",
    "WI",
    "WV",
    # #1392, read 2026-12-21
    "IL",
    "MT",
    "NC",
    # #1392, read 2026-12-24
    "MN",
    "VA",
    "VT",
}


def _c(x) -> Decimal:
    return D(x).quantize(CENT, rounding=ROUND_HALF_UP)


def _run(code, gross, periods=1, **kw):
    base = dict(
        gross=D(gross),
        taxable=D(gross),
        ytd_gross=D("0"),
        pay_periods=periods,
        hours=D("0"),
        filing_status="single",
        wc_class_code=None,
    )
    base.update(kw)
    return get_engine(code, 2027).calculate(**base)


def test_exactly_the_published_states_have_2027_tables():
    assert set(state_tax._BY_YEAR[2027]) == READY_2027
    for code in READY_2027:
        assert state_tables_year(code, 2027) == 2027, code
    for spec in STATES_2027.values():
        assert spec.year == "2027" and spec.source, spec.code
    # no 2026 table object is reused for 2027
    for code, spec in STATES_2027.items():
        assert spec is not STATES[code], code
    assert get_engine("NY", 2027).t is not get_engine("NY", 2026).t


def test_2026_figures_are_unchanged():
    assert get_engine("CA", 2026).t["sdi_rate"] == D("0.013")
    assert get_engine("WA", 2026).t["pfml_total_rate"] == D("0.0113")
    assert STATES["MO"].suta_wage_base == D(9000)
    assert STATES["SC"].exemption == D(5000)
    assert STATES["KY"].std_deduction["single"] == D(3360)
    assert STATES["CO"].method == "flat" and STATES["CO"].flat_rate == D("0.044")
    assert STATES["CO"].suta_wage_base == D(30600)
    assert STATES["CO"].employee_items[0].rate == D("0.0044")
    assert get_lni_rate("4904", 2026)["total"] == D("0.2223")
    ny = get_engine("NY", 2026)
    assert ny.suta_wage_base == D(17600)
    assert (ny.t["pfl_rate"], ny.t["pfl_annual_max"]) == (D("0.00432"), D("411.91"))
    assert ny.t["schedule"]["single"][1] == (D(8500), D("0.0440"), D(332))
    assert STATES["WY"].suta_wage_base == D(33800)
    assert STATES["PA"].year == "2026"
    assert STATES["ID"].suta_wage_base == D(58300)
    assert STATES["ID"].year == "2026"
    assert STATES["KS"].suta_wage_base == D(15100)
    assert STATES["KS"].year == "2026"


# --- California, EDD Method B 2027 ----------------------------------------
def test_california_2027_figures():
    t = get_engine("CA", 2027).t
    assert t["sdi_rate"] == D("0.014")
    assert (t["low_income_low"], t["low_income_high"]) == (D(19528), D(39056))
    assert (t["std_deduction_low"], t["std_deduction_high"]) == (D(5900), D(11800))
    assert t["exemption_credit"] == D("173.80")
    assert get_engine("CA", 2027).suta_wage_base == D(7000)


def test_california_2027_example_e_and_the_tables_plus_column():
    # Example E: semi-monthly $2,400, married, four allowances: $2.52
    r = _run("CA", "2400", 24, filing_status="married", state_allowances=4)
    assert r.income_tax == D("2.52")
    assert r.detail["CA SDI"] == _c(D("2400") * D("0.014"))
    from app.services.state_tax.ca import _BRACKETS_2027, _tax_from_brackets

    # EDD's "plus" column rounds each row's increment to the cent; the
    # engine figures the schedule exactly, which lands within two cents
    tops = {
        "single": (D(1000000), D("113503.58")),
        "married": (D(1536426), D("170186.27")),
        "head_of_household": (D(1034000), D("109900.85")),
    }
    for fs, (at, plus) in tops.items():
        assert abs(_tax_from_brackets(at, _BRACKETS_2027[fs]) - plus) <= CENT * 2, fs


# --- Washington -------------------------------------------------------------
def test_washington_2027_figures():
    t = get_engine("WA", 2027).t
    assert t["pfml_total_rate"] == D("0.012")
    assert (t["pfml_employee_share"], t["pfml_employer_share"]) == (
        D("0.707"),
        D("0.293"),
    )
    assert t["pfml_wage_cap"] == D(192300)
    assert t["wa_cares_rate"] == D("0.0058")
    assert get_engine("WA", 2027).suta_wage_base == D(82000)


def test_washington_2027_l_and_i_rates():
    expected = {
        "4904": ("0.2309", "0.10425"),
        "5206": ("0.8966", "0.20975"),
        "6303": ("0.3151", "0.11760"),
        "0101": ("1.9777", "0.36740"),
        "0510": ("4.7452", "0.80930"),
        "0507": ("6.0407", "1.05940"),
        "3905": ("0.5478", "0.16920"),
        "3909": ("0.9695", "0.25300"),
        "7100": ("0.2418", "0.10435"),
    }
    for code, (total, employee) in expected.items():
        assert get_lni_rate(code, 2027) == {
            "total": D(total),
            "employee": D(employee),
        }, code


def test_a_washington_2027_paycheck():
    r = _run("WA", "2000", 26, hours=D("80"), wc_class_code="4904")
    premium = D("2000") * D("0.012")
    assert r.detail["WA PFML (employee)"] == _c(premium * D("0.707"))
    assert r.detail["WA PFML (employer)"] == _c(premium * D("0.293"))
    assert r.detail["WA Cares"] == _c(D("2000") * D("0.0058"))
    assert r.detail["WA L&I (employee)"] == _c(D("80") * D("0.10425"))
    # PFML stops at 2027's Social Security base
    r = _run("WA", "5000", 26, ytd_gross=D("190000"))
    assert r.detail["WA PFML (employee)"] == _c(D("2300") * D("0.012") * D("0.707"))


# --- table-driven states ----------------------------------------------------
def test_unemployment_wage_bases_2027():
    bases = {
        "FL": 7000,
        "NH": 14000,
        "NV": 45400,
        "IA": 21100,
        "MO": 8500,
        "NE": 9000,
        "OK": 24400,
        "SC": 14000,
        "KY": 12000,
        "CO": 32100,
        "TX": 9000,
        "SD": 15000,
        "WY": 34900,
        "PA": 10000,
        "NY": 18600,
        # #1590
        "AK": 56900,
        "AL": 8000,
        "CT": 27900,
        "DC": 9000,
        "ID": 61500,
        "KS": 15700,
        "IN": 9500,
        "ME": 12000,
        "MI": 9000,
        "NJ": 46400,
        "OH": 9000,
        "UT": 52700,
        "WI": 14000,
        "WV": 9500,
        # #1392, read 2026-12-21
        "IL": 14592,
        "MT": 49600,
        "NC": 35600,
        # #1392, read 2026-12-24
        "MN": 46000,
        "VA": 8000,
        "VT": 16100,
    }
    for code, base in bases.items():
        assert get_engine(code, 2027).suta_wage_base == D(base), code


def test_no_wage_tax_states_withhold_nothing_in_2027():
    for code in ("FL", "NH", "NV", "TX", "SD", "WY"):
        r = _run(code, "50000")
        assert r.income_tax == 0 and r.employee_other == 0, code
    # Alaska taxes no wages; its employee unemployment line is #1590's
    assert _run("AK", "50000").income_tax == 0


def test_iowa_2027_example_1():
    # biweekly $2,100, "Other": (2,100 - 515.38) x 3.80% = $60.22
    assert _run("IA", "2100", 26).income_tax == D("60.22")
    spec = STATES_2027["IA"]
    assert spec.flat_rate == D("0.038")
    assert spec.std_deduction == {
        "single": D(13400),
        "married": D(26800),
        "head_of_household": D(20125),
    }
    # an old-style allowance is the formula's $40 credit
    with_one = _run("IA", "2100", 26, state_allowances=1).income_tax
    assert _c(D("60.22") - with_one) == _c(D(40) / 26)


def test_missouri_2027_formula_example():
    # married, spouse works, $35,000 a year: taxable $18,400. The formula's
    # example rounds each $1,392 step to whole dollars (28 + 35 + 42 + 49 +
    # 56 + 63 = $273) for $679.83; unrounded the steps are $271.44, and the
    # 4.70% on the $8,656 over $9,744 is $406.83 either way
    r = _run("MO", "35000", filing_status="married")
    assert r.income_tax == _c(D("1392") * D("0.195") + D("8656") * D("0.047"))
    assert r.income_tax == D("678.27")
    assert STATES_2027["MO"].std_deduction["head_of_household"] == D(24925)


def test_nebraska_2027_table_7():
    assert STATES_2027["NE"].exemption == D(2510)
    # Table 7's "plus" amounts are rounded to the cent; the engine figures
    # the schedule exactly, within a cent of the table's row
    # single $50,000: 1,283.24 plus 3.93% over 41,310
    table = D("1283.24") + (D("50000") - D("41310")) * D("0.0393")
    assert abs(_run("NE", "50000").income_tax - table) <= CENT
    # married $100,000: 2,739.68 plus 4.03% over 85,370
    table = D("2739.68") + (D("100000") - D("85370")) * D("0.0403")
    married = _run("NE", "100000", filing_status="married").income_tax
    assert abs(married - table) <= CENT


def test_oklahoma_2027_table_7():
    # single $20,000 a year, no allowances: $109.25 + 4.5% over $13,550
    assert _run("OK", "20000").income_tax == _c(
        D("109.25") + (D("20000") - D("13550")) * D("0.045")
    )
    # married $25,000: $57.50 + 3.5% over $22,500
    assert _run("OK", "25000", filing_status="married").income_tax == _c(
        D("57.50") + (D("25000") - D("22500")) * D("0.035")
    )


def test_south_carolina_2027_formula():
    spec = STATES_2027["SC"]
    assert spec.exemption == D(2250)
    # $52,000 a year, no allowances: 5.21% less $611.80
    assert _run("SC", "52000").income_tax == _c(D("52000") * D("0.0521") - D("611.80"))
    # under $19,000: 1.99%
    assert _run("SC", "15000").income_tax == _c(D("15000") * D("0.0199"))


def test_kentucky_2027_formula_examples():
    spec = STATES_2027["KY"]
    assert spec.flat_rate == D("0.035")
    assert spec.std_deduction == {
        "single": D(3470),
        "married": D(3470),
        "head_of_household": D(3470),
    }
    assert spec.exemption == 0
    # monthly $3,270: ($39,240 - $3,470) x 3.5% = $1,251.95, / 12 = $104.33
    assert _run("KY", "3270", 12).income_tax == D("104.33")
    # bi-weekly $1,500: ($39,000 - $3,470) x 3.5% = $1,243.55, / 26 = $47.83
    assert _run("KY", "1500", 26).income_tax == D("47.83")
    # one deduction for every filing status
    assert _run("KY", "1500", 26, filing_status="married").income_tax == D("47.83")


# --- Kansas ----------------------------------------------------------------
def test_kansas_2027_tables_still_in_force():
    spec = STATES_2027["KS"]
    assert spec.method == "brackets"
    assert spec.base_exemption == {
        "single": D(9160),
        "married": D(18320),
        "head_of_household": D(11480),
    }
    assert spec.exemption == D(2320)
    assert "Rev. 10-24" in spec.source and "Notice 26-11" in spec.source
    # KW-100 Table 7, annual, single: $50,000 - $9,160 = $40,840;
    # $1,196.00 plus 5.58% of the excess over $26,605 = $1,990.31
    assert _run("KS", "50000").income_tax == D("1990.31")
    # married: $50,000 - $18,320 = $31,680; 5.2% of the excess over $8,240
    assert _run("KS", "50000", filing_status="married").income_tax == D("1218.88")
    # married over the second step: $100,000 - $18,320 = $81,680;
    # $2,392.00 plus 5.58% of the excess over $54,240 = $3,923.15
    assert _run("KS", "100000", filing_status="married").income_tax == D("3923.15")
    # head of household: the single table after $9,160 + $2,320
    hoh = _run("KS", "50000", filing_status="head_of_household").income_tax
    assert hoh == D("1860.86")
    # two dependents at $2,320 each: $50,000 - $13,800 = $36,200
    assert _run("KS", "50000", state_allowances=2).income_tax == D("1731.40")
    # wages after the exemption under $3,605: nothing withheld
    assert _run("KS", "12000").income_tax == 0
    # KW-100's own example (married, one dependent, $2,000 semi-monthly) is
    # $41.44 by its per-period tables, "which may be rounded to $41"; the
    # annualized figure is a cent under it
    example = _run("KS", "2000", 24, filing_status="married", state_allowances=1)
    assert example.income_tax == D("41.43")
    # the withholding is the 2026 entry's; only the wage base moved
    assert spec.brackets == STATES["KS"].brackets
    assert spec.std_deduction == STATES["KS"].std_deduction
    assert (spec.suta_wage_base, STATES["KS"].suta_wage_base) == (D(15700), D(15100))


# --- Idaho -----------------------------------------------------------------
def test_idaho_2027_percentage_table():
    spec = STATES_2027["ID"]
    assert (spec.method, spec.flat_rate) == ("flat", D("0.053"))
    assert spec.std_deduction == {
        "single": D(16100),
        "married": D(32200),
        "head_of_household": D(16100),
    }
    assert spec.exemption == 0
    # EPB00744 annual payroll period: 5.3% of the amount over $16,100 (single)
    # or $32,200 (married). $50,000: (50,000 - 16,100) x 5.3% = $1,796.70
    assert _run("ID", "50000").income_tax == D("1796.70")
    # married: (50,000 - 32,200) x 5.3% = $943.40
    assert _run("ID", "50000", filing_status="married").income_tax == D("943.40")
    # head of household uses the single table
    hoh = _run("ID", "50000", filing_status="head_of_household").income_tax
    assert hoh == D("1796.70")
    # under the amount subtracted, nothing is withheld
    assert _run("ID", "16000").income_tax == 0
    # allowances are worth $0 (child tax credit allowance sunset)
    assert _run("ID", "50000", state_allowances=2).income_tax == D("1796.70")


# --- Pennsylvania (#1392) ---------------------------------------------------
def test_pennsylvania_2027():
    spec = STATES_2027["PA"]
    assert (spec.method, spec.flat_rate) == ("flat", D("0.0307"))
    assert spec.std_deduction == {} and spec.exemption == 0
    assert [(i.label, i.rate, i.wage_base) for i in spec.employee_items] == [
        ("PA employee unemployment contribution", D("0.0007"), None)
    ]
    # 3.07% of every dollar, no deduction, allowances or filing status
    r = _run("PA", "2000", 26, filing_status="married", state_allowances=3)
    assert r.income_tax == _c(D("2000") * D("0.0307")) == D("61.40")
    assert r.detail["PA employee unemployment contribution"] == D("1.40")
    # the UC contribution has no wage cap
    r = _run("PA", "5000", 26, ytd_gross=D("500000"))
    assert r.detail["PA employee unemployment contribution"] == D("3.50")


# --- New York, NYS-50-T-NYS (1/27) (#1392) ------------------------------------
def _oregon(year, wages, federal=0, status="single", allowances=0, **kw):
    """A year's pay in one period, as the booklet's examples are worked."""
    return get_engine("OR", year).calculate(
        gross=D(wages),
        taxable=D(wages),
        ytd_gross=D(kw.pop("ytd_gross", 0)),
        pay_periods=1,
        hours=D(0),
        filing_status=status,
        wc_class_code=None,
        federal_withholding=D(federal),
        state_allowances=allowances,
        **kw,
    )


def test_oregon_2027_figures():
    # Oregon Withholding Tax Formulas, effective January 1, 2027
    # (150-206-436, Rev. 12-09-26), pages 6-7
    from app.services.state_tax.oregon import OR_YEARS

    t = OR_YEARS[2027]
    assert t["std_deduction"] == {"single": D(3000), "married": D(6000)}
    assert t["fed_cap"] == D(9000) and t["exemption_credit"] == D(272)
    assert [cap for _wages, cap in t["fed_phase_out"]["single"]] == [
        D(0),
        D(1800),
        D(3600),
        D(5400),
        D(7200),
    ]
    assert [w for w, _cap in t["fed_phase_out"]["married"]] == [
        D(290000),
        D(280000),
        D(270000),
        D(260000),
        D(250000),
    ]
    assert (t["suta_wage_base"], t["paid_leave_wage_cap"]) == (D(58600), D(192300))
    assert get_engine("OR", 2027).suta_wage_base == D(58600)
    # 2026's are as they were
    assert OR_YEARS[2026]["exemption_credit"] == D(263)
    assert OR_YEARS[2026]["std_deduction"]["single"] == D(2910)
    assert get_engine("OR", 2026).suta_wage_base == D(56700)


def test_oregon_2027_formulas_by_hand():
    # The booklet's example 1: single, $25,000, federal $1,000, no
    # allowances. BASE 21,000: 971 + 9,250 x 8.75% (809.375) = 1,780.375
    # (the booklet rounds to $1,780)
    assert _oregon(2027, 25000, 1000).income_tax == D("1780.38")
    # under $50,000, married, two allowances, no federal tax: BASE 34,000:
    #   1,671 + 10,500 x 8.75% (918.75) - 2 x 272 = 2,045.75
    r = _oregon(2027, 40000, status="married", allowances=2)
    assert r.income_tax == D("2045.75")
    # $50,000 or higher, single, one allowance, federal $5,000: BASE 52,000:
    #   699 + 40,250 x 8.75% (3,521.875) - 272 = 3,948.875
    assert _oregon(2027, 60000, 5000, allowances=1).income_tax == D("3948.88")
    # the booklet's example 3: single, $132,000, federal $21,098, four
    # allowances. Only $5,400 of the federal tax comes off and, over
    # $100,000, no allowance counts. Four allowances use the married
    # deduction and rates: BASE 132,000 - 5,400 - 6,000 = 120,600:
    #   1,399 + 97,100 x 8.75% (8,496.25) = 9,895.25
    assert _oregon(2027, 132000, 21098, allowances=4).income_tax == D("9895.25")
    # the top rate, single, over $145,000 so no federal tax comes off:
    #   BASE 197,000: 10,608 + 72,000 x 9.9% (7,128) = 17,736
    assert _oregon(2027, 200000, 30000).income_tax == D("17736.00")
    # the same pay in 2026: BASE 197,090: 10,618 + 72,090 x 9.9% = 17,754.91
    assert _oregon(2026, 200000, 30000).income_tax == D("17754.91")


def test_oregon_2027_paid_leave_and_transit():
    # $191,300 paid already, 2,000 more; the limit is 192,300 in 2027:
    #   employee 1,000 x 0.6% = 6.00, employer 1,000 x 0.4% = 4.00
    #   transit tax 2,000 x 0.1% = 2.00 in both years
    #   2026's limit is 184,500: no Paid Leave left
    kw = {"ytd_gross": 191300, "employer_share_applies": True}
    r = _oregon(2027, 2000, **kw)
    assert (r.employee_other, r.employer_other) == (D("8.00"), D("4.00"))
    r = _oregon(2026, 2000, **kw)
    assert (r.employee_other, r.employer_other) == (D("2.00"), D("0.00"))


def test_new_york_2027_figures():
    t = get_engine("NY", 2027).t
    assert t["deduction_allowance"] == {
        "single": D(7400),
        "head_of_household": D(7400),
        "married": D(7950),
    }
    assert t["exemption_allowance"] == D(1000)
    assert t["schedule"]["single"][0] == (D(0), D("0.0380"), D(0))
    assert t["schedule"]["single"][-1] == (D(265400), D("0.0735"), D(19091))
    assert t["schedule"]["married"][9] == (D(323200), D("0.1414"), D(20531))
    assert t["schedule"]["married"][-1] == (D(1077550), D("0.0765"), D(79369))
    assert t["schedule"]["head_of_household"] is t["schedule"]["single"]
    assert (t["pfl_rate"], t["pfl_annual_max"]) == (D("0.00452"), D("451.81"))
    assert (t["sdi_rate"], t["sdi_weekly_cap"]) == (D("0.005"), D("0.60"))
    assert get_engine("NY", 2027).suta_wage_base == D(18600)


def test_new_york_2027_annual_schedule():
    # an annual payroll is the Annual Tax Rate Schedule itself, to the cent:
    # single $60,000, 2 exemptions: 60,000 - 7,400 - 2,000 = 50,600;
    # (50,600 - 13,900) x 0.0530 + 572 = 2,517.10
    r = _run("NY", "60000", state_allowances=2)
    assert r.income_tax == D("2517.10")
    # single $230,000: 222,600 net; line 9 (215,400): 7,200 x 0.1187 +
    # 13,155 = 14,009.64
    assert _run("NY", "230000").income_tax == D("14009.64")
    # married $350,000, 0 exemptions: 342,050 net; line 10 (323,200):
    # 18,850 x 0.1414 + 20,531 = 23,196.39
    r = _run("NY", "350000", filing_status="married")
    assert r.income_tax == D("23196.39")
    # Method 3: single net wages of $1,077,550 and over x 0.1045
    assert _run("NY", "1207400").income_tax == D("125400.00")
    # married from $2,155,350: 0.1110 from $5,000,000
    r = _run("NY", "6007950", filing_status="married")
    assert r.income_tax == D("666000.00")


def test_new_york_2027_method_2_examples():
    # NYS-50-T-NYS (1/27) Method 2 Examples 1-4, single and married. The
    # publication works them from its per-period tables, whose Columns 1, 3
    # and 5 are the annual schedule divided by the periods and rounded (the
    # weekly line 2 is $163 / $6.21 for $8,500 / $323 over 52); the engine
    # figures the annual schedule and divides, which lands within 4 cents
    examples = [
        ("400", 52, "single", 3, "7.80"),
        ("5000", 24, "single", 1, "253.91"),
        ("50000", 12, "single", 3, "3576.63"),
        ("750", 260, "single", 2, "43.39"),
        ("400", 52, "married", 4, "6.52"),
        ("5000", 24, "married", 3, "243.60"),
        ("50000", 12, "married", 3, "3622.01"),
        ("750", 260, "married", 2, "43.87"),
    ]
    for gross, periods, fs, exemptions, published in examples:
        r = _run("NY", gross, periods, filing_status=fs, state_allowances=exemptions)
        assert abs(r.income_tax - D(published)) <= D("0.04"), (gross, fs)
    # Example 3 single on the annual schedule: 600,000 - 7,400 - 3 x 1,000
    # = 589,600; (589,600 - 265,400) x 0.0735 + 19,091 = 42,919.70, / 12
    r = _run("NY", "50000", 12, state_allowances=3)
    assert r.income_tax == _c(
        ((D("50000") * 12 - D(10400) - D(265400)) * D("0.0735") + D(19091)) / 12
    )


def test_new_york_2027_sdi_and_paid_family_leave():
    r = _run("NY", "2000", 26)
    # SDI 0.5%, not more than 60 cents a week ($1.20 biweekly)
    assert r.detail["NY SDI"] == D("1.20")
    assert _run("NY", "100", 52).detail["NY SDI"] == D("0.50")
    # PFL 0.452% of gross, to the $451.81 annual maximum
    assert r.detail["NY PFL"] == _c(D("2000") * D("0.00452")) == D("9.04")
    r = _run("NY", "5000", 26, ytd_gross=D("99000"))
    assert r.detail["NY PFL"] == _c(D("451.81") - D("99000") * D("0.00452"))
    assert _run("NY", "5000", 26, ytd_gross=D("200000")).detail["NY PFL"] == 0


# --- Colorado, DR 1098 (2027) ------------------------------------------------
CO_TABLE = (
    # Column B, Column D, Column E
    (0, 0, "0.037"),
    (25001, 925, "0.042"),
    (100001, 4075, "0.044"),
    (500001, 21675, "0.074"),
    (750001, 40175, "0.079"),
    (1000001, 59925, "0.084"),
)


def test_colorado_2027_figures():
    spec = STATES_2027["CO"]
    assert spec.method == "table"
    assert spec.table == tuple((D(b), D(d), D(e)) for b, d, e in CO_TABLE)
    assert spec.std_deduction == {
        "single": D(5500),
        "married": D(11000),
        "head_of_household": D(8500),
    }
    assert [(i.label, i.rate, i.wage_base) for i in spec.employee_items] == [
        ("CO FAMLI (employee)", D("0.0043"), D(192300))
    ]
    assert [(i.label, i.rate, i.wage_base) for i in spec.employer_items] == [
        ("CO FAMLI (employer)", D("0.0043"), D(192300))
    ]
    assert spec.suta_wage_base == D(32100)


def test_colorado_2027_column_d_is_each_row_below_it():
    # Column D of each row is the withholding on the rows below it, each
    # row's rate on the whole dollars from its Column B to its Column C
    tops = (25000, 100000, 500000, 750000, 1000000)
    below = D(0)
    for (b, d, e), top in zip(CO_TABLE, tops):
        assert D(d) == below
        below += (D(top) - (D(b) - 1 if b else D(0))) * D(e)
    assert D(CO_TABLE[-1][1]) == below


def _dr1098(gross, periods, deduction):
    """DR 1098 lines 1c-3c, figured as the worksheet states them."""
    line_1e = max(D(0), D(gross) * periods - deduction)
    b, d, e = [r for r in CO_TABLE if D(r[0]) <= line_1e][-1]
    line_2d = D(d) + (line_1e - D(b)) * D(e)
    return _c(line_2d / periods)


def test_colorado_2027_worksheet():
    # biweekly $2,000, single: 1e = $46,500; $925 + ($46,500 - $25,001) x
    # 4.2% = $1,827.958, / 26 = $70.31
    assert _run("CO", "2000", 26).income_tax == D("70.31")
    assert _dr1098("2000", 26, D(5500)) == D("70.31")
    # the worksheet subtracts Column B ($25,001), not $25,000: biweekly
    # $1,179 single, 1e = $25,154: ($925 + $153 x 4.2%) / 26 = $35.82
    # (on $154 it would be $35.83)
    assert _run("CO", "1179", 26).income_tax == D("35.82")
    # the first row: monthly $2,000, single, 1e = $18,500 x 3.7% / 12
    assert _run("CO", "2000", 12).income_tax == _c(D("18500") * D("0.037") / 12)
    # head of household's $8,500 and married filing jointly's $11,000
    cases = [
        ("4000", 24, "head_of_household", D(8500)),
        ("9000", 26, "married", D(11000)),
        ("60000", 12, "single", D(5500)),
        ("100000", 12, "married", D(11000)),
    ]
    for gross, periods, fs, deduction in cases:
        r = _run("CO", gross, periods, filing_status=fs)
        assert r.income_tax == _dr1098(gross, periods, deduction), (gross, fs)
    # Line 1e of zero or less withholds nothing
    assert _run("CO", "200", 26).income_tax == 0


def test_colorado_2027_famli():
    r = _run("CO", "2000", 26)
    assert r.detail["CO FAMLI (employee)"] == _c(D("2000") * D("0.0043"))
    assert r.detail["CO FAMLI (employer)"] == _c(D("2000") * D("0.0043"))
    # premiums stop at 2027's Social Security wage cap
    r = _run("CO", "5000", 26, ytd_gross=D("190000"))
    assert r.detail["CO FAMLI (employee)"] == _c(D("2300") * D("0.0043"))


# --- published figures of states not complete yet ------------------------------
def test_published_figures_of_incomplete_states():
    expected = {
        ("DE", "suta_wage_base"): D(16500),
        ("HI", "suta_wage_base"): D(67200),
        ("MD", "famli_rate"): D("0.009"),
        ("MD", "suta_wage_base"): D(8500),
        ("MS", "rate_over_10000"): D("0.0375"),
        ("HI", "tdi_weekly_wage_base"): D("1564.18"),
        ("GA", "suta_wage_base"): D(9500),
        ("MD", "famli_employee_rate"): D("0.0045"),
        ("MD", "famli_employer_rate"): D("0.0045"),
        ("LA", "flat_rate"): D("0.03"),
        ("LA", "suta_wage_base"): D(7000),
        ("MA", "suta_wage_base"): D(15000),
        ("ND", "suta_wage_base"): D(47800),
        # read 2026-12-31
        ("NM", "suta_wage_base"): D(36000),
        ("RI", "suta_wage_base"): D(32000),
        ("RI", "suta_wage_base_highest_rate"): D(33500),
        ("RI", "tdi_rate"): D("0.012"),
        ("RI", "tdi_wage_base"): D(100000),
    }
    got = {
        (code, figure): value
        for code, figures in VERIFIED_2027.items()
        for figure, (value, _url, _words) in figures.items()
    }
    assert got == expected
    for code, figures in VERIFIED_2027.items():
        # a state here is not complete, so it still refuses 2027
        assert code not in state_tax._BY_YEAR[2027], code
        for figure, (_value, url, words) in figures.items():
            # a printed copy without its address names the agency instead
            assert words and (
                url.startswith("https://")
                or url.startswith(f"{state_tax.state_name(code)} ")
            ), (code, figure)


# --- #1590: Alabama, Alaska, Connecticut, DC, Indiana, Maine, Michigan, -------
# --- New Jersey, Ohio, Utah, West Virginia and Wisconsin ----------------------
def _br_pct(rows):
    return [(D(lo), D(str(r)) / 100) for lo, r in rows]


def _items(items):
    return [(i.label, i.rate, i.wage_base) for i in items]


def test_1590_figures_are_pinned():
    al = STATES_2027["AL"]
    assert al.brackets["single"] == _br_pct([(0, 2), (500, 4), (3000, 5)])
    assert al.brackets["married"] == _br_pct([(0, 2), (1000, 4), (6000, 5)])
    assert al.std_deduction == {
        "single": D(2500),
        "married": D(5000),
        "head_of_household": D(2500),
    }
    assert al.base_exemption == {
        "single": D(1500),
        "married": D(3000),
        "head_of_household": D(3000),
    }
    assert al.exemption == D(1000)

    ak = STATES_2027["AK"]
    assert ak.method == "none"
    assert _items(ak.employee_items) == [
        ("AK employee unemployment insurance", D("0.005"), D(56900))
    ]

    ct = STATES_2027["CT"]
    assert ct.brackets["single"][1] == (D(15000), D("0.024083"))
    assert ct.brackets["married"][1] == (D(24000), D("0.017"))
    assert ct.brackets["head_of_household"][1] == (D(19000), D("0.016"))
    assert [len(ct.brackets[fs]) for fs in ct.brackets] == [17, 17, 17]
    assert _items(ct.employee_items) == [("CT Paid Leave", D("0.005"), D(192300))]

    dc = STATES_2027["DC"]
    dc_rows = [
        (0, 4),
        (10000, 6),
        (40000, 6.5),
        (60000, 8.5),
        (250000, 9.25),
        (500000, 9.75),
        (1000000, 10.75),
    ]
    assert dc.brackets["single"] == dc.brackets["married"] == _br_pct(dc_rows)
    assert dc.std_deduction == {} and dc.exemption == D(4300)
    assert _items(dc.employer_items) == [
        ("DC Paid Family Leave (employer)", D("0.0075"), None)
    ]

    ind = STATES_2027["IN"]
    assert (ind.method, ind.flat_rate, ind.exemption) == ("flat", D("0.029"), D(1000))

    me = STATES_2027["ME"]
    assert me.brackets["single"] == _br_pct(
        [(0, 5.8), (28250, 6.75), (66850, 7.15), (1030400, 9.15)]
    )
    assert me.brackets["married"] == _br_pct(
        [(0, 5.8), (56500, 6.75), (133750, 7.15), (1545600, 9.15)]
    )
    assert me.brackets["head_of_household"] == me.brackets["single"]
    assert me.std_deduction == {
        "single": D(13750),
        "married": D(30350),
        "head_of_household": D(13750),
    }
    assert me.exemption == D(5450)
    assert _items(me.employee_items) == [
        ("ME Paid Family and Medical Leave (employee)", D("0.005"), D(192300))
    ]
    assert _items(me.employer_items) == [
        ("ME Paid Family and Medical Leave (employer)", D("0.005"), D(192300))
    ]

    mi = STATES_2027["MI"]
    assert (mi.method, mi.flat_rate, mi.exemption) == ("flat", D("0.0425"), D(6100))

    nj = STATES_2027["NJ"]
    assert nj.brackets["single"] == _br_pct(
        [
            (0, 1.5),
            (20000, 2.0),
            (35000, 3.9),
            (40000, 6.1),
            (75000, 7.0),
            (500000, 9.9),
            (1000000, 11.8),
        ]
    )
    rate_b = _br_pct(
        [
            (0, 1.5),
            (20000, 2.0),
            (50000, 2.7),
            (70000, 3.9),
            (80000, 6.1),
            (150000, 7.0),
            (500000, 9.9),
            (1000000, 11.8),
        ]
    )
    assert nj.brackets["married"] == nj.brackets["head_of_household"] == rate_b
    assert nj.exemption == D(1000)
    assert _items(nj.employee_items) == [
        ("NJ unemployment + workforce (employee)", D("0.00425"), D(46400)),
        ("NJ disability insurance (employee)", D("0.0024"), D(177100)),
        ("NJ family leave insurance", D("0.0024"), D(177100)),
    ]

    oh = STATES_2027["OH"]
    oh_rows = _br_pct([(0, 1.6), (26050, 2.99), (100000, 3.4)])
    assert oh.brackets["single"] == oh.brackets["married"] == oh_rows
    assert oh.exemption == D(650)

    ut = STATES_2027["UT"]
    assert (ut.method, ut.flat_rate, ut.exemption) == ("flat", D("0.0445"), 0)

    wv = STATES_2027["WV"]
    wv_rows = _br_pct(
        [(0, 2.11), (7500, 2.81), (18750, 3.16), (30000, 4.22), (45000, 4.58)]
    )
    assert wv.brackets["single"] == wv.brackets["married"] == wv_rows
    assert wv.exemption == D(2000)

    wi = STATES_2027["WI"]
    wi_rows = _br_pct([(0, 3.54), (12760, 4.65), (25520, 5.30), (280950, 7.65)])
    assert wi.brackets["single"] == wi.brackets["married"] == wi_rows
    assert wi.std_deduction == {
        "single": D("2835.60"),
        "married": D("4606.40"),
        "head_of_household": D("2835.60"),
    }
    assert wi.exemption == D(400)


def _lines(code, year, gross, periods, **kw):
    base = dict(
        gross=D(gross),
        taxable=D(gross),
        ytd_gross=D("0"),
        pay_periods=periods,
        hours=D("0"),
        filing_status="single",
        wc_class_code=None,
    )
    base.update(kw)
    r = get_engine(code, year).calculate(**base)
    return (r.income_tax, r.employee_other, r.employer_other, r.detail)


def test_1590_states_whose_figures_did_not_change_figure_2027_as_2026():
    # the tables still in force on 2027-01-01 (and Utah's 4.45%, whose
    # only 2027 change is the unemployment wage base)
    cases = [
        ("2000", 26, "single", 0),
        ("2000", 26, "married", 2),
        ("5000", 12, "head_of_household", 1),
        ("40000", 1, "married", 0),
        ("150000", 1, "single", 3),
        ("2000000", 1, "married", 1),
    ]
    for code in ("AL", "DC", "NJ", "OH", "UT", "WI", "WV"):
        assert state_tables_year(code, 2027) == 2027, code
        for gross, periods, fs, n in cases:
            kw = dict(filing_status=fs, state_allowances=n)
            if code == "NJ":
                # NJ's 2027 employee lines differ (below); its withholding not
                assert (
                    _lines(code, 2027, gross, periods, **kw)[0]
                    == _lines(code, 2026, gross, periods, **kw)[0]
                ), (code, gross, fs)
                continue
            assert _lines(code, 2027, gross, periods, **kw) == _lines(
                code, 2026, gross, periods, **kw
            ), (code, gross, fs)
    # Connecticut's TPG-211 (Rev. 12/26): "unchanged from 2026"
    for gross, periods, fs, n in cases:
        assert (
            _lines("CT", 2027, gross, periods, filing_status=fs)[0]
            == _lines("CT", 2026, gross, periods, filing_status=fs)[0]
        ), (gross, fs)


def test_1590_indiana_290():
    # DN #1 (R48 / 01-27)'s own example: $473.08 x .029 = $13.72
    assert _run("IN", "473.08", 26).income_tax == D("13.72")
    # biweekly $2,000, two WH-4 exemptions: (52,000 - 2,000) x 2.90% =
    # 1,450.00, / 26 = 55.769...
    r = _run("IN", "2000", 26, state_allowances=2)
    assert r.income_tax == D("55.77")
    # 2026's 2.95%: 1,475.00 / 26
    assert _lines("IN", 2026, "2000", 26, state_allowances=2)[0] == D("56.73")


def test_1590_michigan_6100_exemption():
    # biweekly $2,000, two allowances: (52,000 - 2 x 6,100) x 4.25% =
    # 39,800 x 4.25% = 1,691.50, / 26 = 65.057...
    assert _run("MI", "2000", 26, state_allowances=2).income_tax == D("65.06")
    # 2026's $5,900: (52,000 - 11,800) x 4.25% / 26 = 65.71
    assert _lines("MI", 2026, "2000", 26, state_allowances=2)[0] == D("65.71")


def test_1590_maine_2027_percentage_method():
    # single, $60,000 a year, one allowance: 60,000 - 13,750 - 5,450 =
    # 40,800. Table: $1,639 plus 6.75% of the excess over $28,250 =
    # 1,639 + 847.125 = 2,486.125; the engine figures the first row exactly
    # (28,250 x 5.8% = 1,638.50), 50 cents under the table's whole dollar
    r = _run("ME", "60000", state_allowances=1)
    assert r.income_tax == _c(D("28250") * D("0.058") + D("12550") * D("0.0675"))
    assert r.income_tax == D("2485.63")
    assert abs(r.income_tax - D("2486.125")) <= D("0.50")
    # married, $150,000, two allowances: 150,000 - 30,350 - 10,900 = 108,750;
    # $3,277 plus 6.75% over $56,500: 3,277 + 52,250 x 6.75% = 6,803.875
    r = _run("ME", "150000", filing_status="married", state_allowances=2)
    assert r.income_tax == D("6803.88")
    # head of household uses the single schedule
    hoh = _run("ME", "60000", filing_status="head_of_household", state_allowances=1)
    assert hoh.income_tax == D("2485.63")
    # 2026 figured the same pay at 2,564.58 (60,000 - 12,850 - 5,300 = 41,850)
    assert _lines("ME", 2026, "60000", 1, state_allowances=1)[0] == _c(
        D("27400") * D("0.058") + D("14450") * D("0.0675")
    )


def test_1590_maine_pfml_to_the_2027_social_security_base():
    r = _run("ME", "2000", 26)
    assert r.detail["ME Paid Family and Medical Leave (employee)"] == D("10.00")
    assert r.detail["ME Paid Family and Medical Leave (employer)"] == D("10.00")
    r = _run("ME", "5000", 26, ytd_gross=D("190000"))
    assert r.detail["ME Paid Family and Medical Leave (employee)"] == D("11.50")
    # 2026 stopped at $184,500
    assert (
        "ME Paid Family and Medical Leave (employee)"
        not in _lines("ME", 2026, "5000", 26, ytd_gross=D("190000"))[3]
    )


def test_1590_alaska_employee_unemployment_to_56900():
    assert _run("AK", "2000", 26).detail["AK employee unemployment insurance"] == (
        D("10.00")
    )
    # $55,000 paid so far: 1,900 of the $5,000 is under the 2027 base
    r = _run("AK", "5000", 26, ytd_gross=D("55000"))
    assert r.detail["AK employee unemployment insurance"] == D("9.50")
    # 2026's $54,200 base was already reached
    assert _lines("AK", 2026, "5000", 26, ytd_gross=D("55000"))[1] == 0


def test_1590_connecticut_paid_leave_to_192300():
    r = _run("CT", "5000", 26, ytd_gross=D("190000"))
    assert r.detail["CT Paid Leave"] == D("11.50")
    assert (
        "CT Paid Leave" not in _lines("CT", 2026, "5000", 26, ytd_gross=D("190000"))[3]
    )


def test_1590_new_jersey_2027_employee_lines():
    r = _run("NJ", "2000", 26)
    assert r.detail["NJ unemployment + workforce (employee)"] == D("8.50")
    assert r.detail["NJ disability insurance (employee)"] == D("4.80")
    assert r.detail["NJ family leave insurance"] == D("4.80")
    # UI + WF/SWF stops at $46,400: 1,400 of $5,000 after $45,000
    r = _run("NJ", "5000", 26, ytd_gross=D("45000"))
    assert r.detail["NJ unemployment + workforce (employee)"] == D("5.95")
    # TDI and FLI stop at $177,100: 1,100 of $5,000 after $176,000
    r = _run("NJ", "5000", 26, ytd_gross=D("176000"))
    assert r.detail["NJ disability insurance (employee)"] == D("2.64")
    assert r.detail["NJ family leave insurance"] == D("2.64")


def test_arizona_2027_is_the_form_a4_default_and_the_statute_base():
    # Form A-4 (2027): the same elections, 2.0% with no form on file; the
    # wage base is A.R.S. 23-622's $8,000
    az = STATES_2027["AZ"]
    assert (az.method, az.default_rate, az.suta_wage_base) == (
        "flat",
        D("0.020"),
        D(8000),
    )
    assert "2027" in az.source and "23-622" in az.source
    assert az.default_rate == STATES["AZ"].default_rate
    assert az.suta_wage_base == STATES["AZ"].suta_wage_base


# --- #1392, read 2026-12-21: Illinois, North Carolina and Montana -------------
def test_1392_illinois_2027_il_700_t():
    il = STATES_2027["IL"]
    assert (il.method, il.flat_rate, il.exemption) == ("flat", D("0.0495"), D(3025))
    assert il.std_deduction == {} and il.base_exemption == {}
    # IL-700-T (R-12/26) automated payroll example: weekly $800, two line 1
    # allowances: 800 - (2 x 3,025) / 52 = 800 - 116.346... = 683.653...;
    # x .0495 = 33.8408... = $33.84. The booklet's example also has two line 2
    # allowances: 800 - 8,050 / 52 = 645.19, x .0495 = $31.94; line 2 is
    # entered as extra withholding or reduced allowances (see the notes), and
    # 2 x 1,000 / 52 x .0495 = 1.90 is the difference: 33.84 - 1.90 = 31.94.
    assert _run("IL", "800", 52, state_allowances=2).income_tax == D("33.84")
    assert _c(D("33.84") - D(2000) / 52 * D("0.0495")) == D("31.94")
    # 2026's $2,925: (41,600 - 5,850) x .0495 / 52 = 34.03
    assert _lines("IL", 2026, "800", 52, state_allowances=2)[0] == D("34.03")


def test_1392_north_carolina_2027_nc_30():
    nc = STATES_2027["NC"]
    assert (nc.method, nc.flat_rate, nc.exemption) == ("flat", D("0.0359"), D(2500))
    assert nc.std_deduction == {
        "single": D(12750),
        "married": D(12750),
        "head_of_household": D(19125),
    }
    # NC-30 (Web 12-26) p.19 example: weekly $450, single, two allowances:
    # 450 x 52 = 23,400; 23,400 - 12,750 - 2 x 2,500 = 5,650; x .0359 =
    # 202.835; / 52 = 3.9006... NC-30 rounds to $4; the engine keeps cents
    assert _run("NC", "450", 52, state_allowances=2).income_tax == D("3.90")
    # head of household, $60,000 a year, no allowances: (60,000 - 19,125) x
    # .0359 = 40,875 x .0359 = 1,467.4125
    r = _run("NC", "60000", filing_status="head_of_household")
    assert r.income_tax == D("1467.41")
    # married uses the single deduction
    assert _run("NC", "60000", filing_status="married").income_tax == _c(
        (D(60000) - D(12750)) * D("0.0359")
    )
    # 2026's 4.09%: 5,650 x .0409 / 52 = 4.44
    assert _lines("NC", 2026, "450", 52, state_allowances=2)[0] == D("4.44")


def test_1392_montana_2027_annual_tables():
    mt = STATES_2027["MT"]
    assert mt.std_deduction == {
        "single": D(16600),
        "married": D(33200),
        "head_of_household": D(24925),
    }
    assert mt.brackets == {
        "single": _br_pct([(0, 4.7), (65000, 5.4)]),
        "married": _br_pct([(0, 4.7), (130000, 5.4)]),
        "head_of_household": _br_pct([(0, 4.7), (97500, 5.4)]),
    }
    assert mt.exemption == 0
    # Annual Payroll Period, single (MW-4 1a / line 2), $100,000: $3,055 plus
    # 5.40% over $81,600 = 3,055 + 18,400 x .054 = 3,055 + 993.60 = 4,048.60;
    # the engine: (100,000 - 16,600) = 83,400; 65,000 x 4.7% = 3,055 +
    # 18,400 x 5.4% = 4,048.60
    assert _run("MT", "100000").income_tax == D("4048.60")
    # married filing jointly (1b), $200,000: $6,110 + (200,000 - 163,200) x
    # .054 = 6,110 + 1,987.20 = 8,097.20
    assert _run("MT", "200000", filing_status="married").income_tax == D("8097.20")
    # head of household (1c), $150,000: the table's $4,583 + (150,000 -
    # 122,425) x .054 = 4,583 + 1,489.05 = 6,072.05; the engine figures 97,500
    # x 4.7% = 4,582.50 exactly, 50 cents under the table's whole dollar
    hoh = _run("MT", "150000", filing_status="head_of_household").income_tax
    assert hoh == D("6071.55")
    assert D("6072.05") - hoh == D("0.50")
    # in the 4.7% band: $50,000 single = (50,000 - 16,600) x .047 = 1,569.80
    assert _run("MT", "50000").income_tax == D("1569.80")
    # 2026: (100,000 - 16,100) = 83,900; 47,500 x 4.7% + 36,400 x 5.65%
    assert _lines("MT", 2026, "100000", 1)[0] == _c(
        D("47500") * D("0.047") + D("36400") * D("0.0565")
    )


# --- #1392, read 2026-12-24: Minnesota, Vermont and Virginia --------------------
def test_1392_minnesota_2027_computer_formula():
    from decimal import ROUND_HALF_UP

    mn = STATES_2027["MN"]
    assert mn.exemption == D(5500)
    assert mn.std_deduction == {
        "single": D(4800),
        "married": D(15100),
        "head_of_household": D(4800),
    }
    # the rates are 2026's, as the 2027 chart prints them
    for status in ("single", "married", "head_of_household"):
        assert [r for _lo, r in mn.brackets[status]] == [
            D("0.0535"),
            D("0.068"),
            D("0.0785"),
            D("0.0985"),
        ]
    # the chart's "More than" amounts, as printed (wages before the zero
    # bracket is taken off), and its "Add" column: the tax on the rows below
    printed = {
        "single": ([4800, 39190, 117780, 214540], ["1839.87", "7183.99", "14779.65"]),
        "married": (
            [15100, 65380, 214850, 363990],
            ["2689.98", "12853.94", "24561.43"],
        ),
    }
    for status, (more_than, adds) in printed.items():
        rows = mn.brackets[status]
        assert [lo + mn.std_deduction[status] for lo, _r in rows] == more_than
        total, got = D(0), []
        for (lo, rate), (hi, _rate) in zip(rows, rows[1:]):
            total += (hi - lo) * rate
            got.append(str(total.quantize(D("0.01"), rounding=ROUND_HALF_UP)))
        assert got == adds, status
    assert mn.brackets["head_of_household"] == mn.brackets["single"]
    # Single, one allowance, 2,000 x 26 = 52,000 - 5,500 = 46,500; over
    # 39,190: 7,310 x 6.8% = 497.08 + 1,839.87 = 2,336.95 / 26 = 89.88
    assert _run("MN", "2000", 26, state_allowances=1).income_tax == D("89.88")
    # no allowance: 12,810 x 6.8% = 871.08 + 1,839.87 = 2,710.95 / 26
    assert _run("MN", "2000", 26).income_tax == D("104.27")
    # married, two allowances, 4,000 x 26 = 104,000 - 11,000 = 93,000; over
    # 65,380: 27,620 x 6.8% = 1,878.16 + 2,689.98 = 4,568.14 / 26 = 175.70
    r = _run("MN", "4000", 26, state_allowances=2, filing_status="married")
    assert r.income_tax == D("175.70")
    # head of household uses the single chart (Form W-4MN has no such box)
    r = _run("MN", "2000", 26, filing_status="head_of_household")
    assert r.income_tax == D("104.27")
    # 2026's chart and $5,300: 13,990 x 6.8% + 1,782.09 = 2,733.41 / 26
    assert _lines("MN", 2026, "2000", 26)[0] == D("105.13")
    # Paid Leave, 0.44% from each side, to 2027's Social Security wage base
    r = _run("MN", "2000", 26)
    assert r.detail["MN Paid Leave (employee)"] == D("8.80")
    assert r.detail["MN Paid Leave (employer)"] == D("8.80")
    r = _run("MN", "5000", 26, ytd_gross=D("190000"))
    assert r.detail["MN Paid Leave (employee)"] == _c(D("2300") * D("0.0044"))


def test_1392_vermont_2027_gb_1210():
    vt = STATES_2027["VT"]
    assert vt.exemption == D(5600) and vt.std_deduction == {}
    assert vt.brackets["single"] == _br_pct(
        [(0, 0), (4050, 3.35), (56450, 6.6), (130950, 7.6), (268750, 8.75)]
    )
    assert vt.brackets["married"] == _br_pct(
        [(0, 0), (12188, 3.35), (99638, 6.6), (223638, 7.6), (334438, 8.75)]
    )
    assert vt.brackets["head_of_household"] == vt.brackets["single"]
    # Annual Payrolls, single, $100,000, one allowance: 100,000 - 5,600 =
    # 94,400; $1,755.40 + 6.60% over 56,450 = 1,755.40 + 37,950 x .066 =
    # 1,755.40 + 2,504.70 = 4,260.10
    assert _run("VT", "100000", state_allowances=1).income_tax == D("4260.10")
    # married, $300,000, no allowance: $11,113.58 + 7.60% over 223,638 =
    # 11,113.58 + 76,362 x .076 = 11,113.58 + 5,803.512 = 16,917.09. The
    # table's $11,113.58 is 2,929.575 + 8,184 to the cent; the engine keeps
    # the half cent: 16,917.087
    r = _run("VT", "300000", filing_status="married")
    assert r.income_tax == D("16917.09")
    # GB-1210's example: weekly $1,800, married, two allowances = $45.25 by
    # its weekly table (234 a week x 52 = 12,168). The annual table's 12,188:
    # 93,600 - 11,200 = 82,400 - 12,188 = 70,212 x .0335 = 2,352.102 / 52 =
    # 45.2327, two cents under the weekly table's figure
    r = _run("VT", "1800", 52, state_allowances=2, filing_status="married")
    assert r.income_tax == D("45.23")
    assert D("45.25") - r.income_tax == D("0.02")
    # the Child Care Contribution, the employer's: 2,000 x 0.44% = 8.80
    r = _run("VT", "2000", 26)
    assert r.detail["VT Child Care Contribution (employer)"] == D("8.80")
    # 2026's $5,400 and 3,925: 100,000 - 5,400 = 94,600; (54,675 - 3,925) x
    # .0335 + (94,600 - 54,675) x .066 = 1,700.125 + 2,635.05 = 4,335.18
    assert _lines("VT", 2026, "100000", 1, state_allowances=1)[0] == D("4335.18")


def test_1392_virginia_2027_formula():
    va = STATES_2027["VA"]
    assert va.exemption == D(930)
    assert va.std_deduction == {
        "single": D(9200),
        "married": D(9200),
        "head_of_household": D(9200),
    }
    rows = _br_pct([(0, 2), (3000, 3), (5000, 5), (17000, 5.75)])
    assert va.brackets == {s: rows for s in va.std_deduction}
    # The tables package's example: semi-monthly $2,649, five exemptions:
    # 2,649 x 24 = 63,576 - [9,200 + 5 x 930] = 49,726; 720 + 5.75% x 32,726
    # = 720 + 1,881.745 = 2,601.745. The example rounds that to $2,602 and
    # prints $108.42 a period; the engine does not round: 2,601.745 / 24 =
    # 108.406, a cent under
    r = _run("VA", "2649", 24, state_allowances=5)
    assert r.income_tax == D("108.41")
    assert D("108.42") - r.income_tax == D("0.01")
    # every filing status takes the one $9,200
    assert (
        _run("VA", "2649", 24, state_allowances=5, filing_status="married").income_tax
        == r.income_tax
    )
    # in the 5% band: $20,000 a year, one exemption: 20,000 - 9,200 - 930 =
    # 9,870; 120 + 5% x 4,870 = 363.50
    assert _run("VA", "20000", state_allowances=1).income_tax == D("363.50")
    # 2026's $8,750: 63,576 - 8,750 - 4,650 = 50,176; 720 + 5.75% x 33,176 =
    # 2,627.62 / 24 = 109.48
    assert _lines("VA", 2026, "2649", 24, state_allowances=5)[0] == D("109.48")


def test_every_state_without_2027_tables_says_what_it_waits_for():
    from app.services.state_tax import _REGISTRY

    waiting = set(_REGISTRY) - set(state_tax._BY_YEAR[2027])
    assert set(WAITING_2027) == waiting
    for code, sentence in WAITING_2027.items():
        assert sentence.endswith(".") and len(sentence) > 40, code
    # a figure recorded for a waiting state belongs to a waiting state
    assert set(VERIFIED_2027) <= waiting
