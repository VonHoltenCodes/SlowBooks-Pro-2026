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
unemployment wage bases.
"""

from decimal import ROUND_HALF_UP, Decimal

from app.seed.wa_lni_rates import get_lni_rate
from app.services import state_tax
from app.services.state_tax import get_engine, state_tables_year
from app.services.state_tax.tables import STATES
from app.services.state_tax.tables_2027 import STATES_2027, VERIFIED_2027

D = Decimal
CENT = D("0.01")
READY_2027 = {
    "CA",
    "WA",
    "CO",
    "FL",
    "IA",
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
    }
    for code, base in bases.items():
        assert get_engine(code, 2027).suta_wage_base == D(base), code


def test_no_wage_tax_states_withhold_nothing_in_2027():
    for code in ("FL", "NH", "NV", "TX", "SD", "WY"):
        r = _run(code, "50000")
        assert r.income_tax == 0 and r.employee_other == 0, code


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
        ("CT", "suta_wage_base"): D(27900),
        ("CT", "paid_leave_rate"): D("0.005"),
        ("DE", "suta_wage_base"): D(16500),
        ("IL", "suta_wage_base"): D(14592),
        ("IN", "flat_rate"): D("0.029"),
        ("MT", "suta_wage_base"): D(49600),
        ("NJ", "suta_wage_base"): D(46400),
        ("NJ", "worker_ui_wf_swf_rate"): D("0.00425"),
        ("NJ", "worker_tdi_rate"): D("0.0024"),
        ("NJ", "fli_rate"): D("0.0024"),
        ("NJ", "tdi_fli_wage_base"): D(177100),
        ("NC", "suta_wage_base"): D(35600),
        ("OR", "suta_wage_base"): D(58600),
        ("OR", "paid_leave_rate"): D("0.01"),
        ("OR", "paid_leave_wage_cap"): D(192300),
        ("UT", "suta_wage_base"): D(52700),
        ("VT", "suta_wage_base"): D(16100),
        ("MD", "famli_rate"): D("0.009"),
        ("MS", "rate_over_10000"): D("0.0375"),
        ("MN", "paid_leave_rate"): D("0.0088"),
        ("HI", "tdi_weekly_wage_base"): D("1564.18"),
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
