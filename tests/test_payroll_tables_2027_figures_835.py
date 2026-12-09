"""The 2027 state figures SlowBooks has, each from the state's own 2027
publication (#835).

Every expected figure is the publication's, and each withholding check is
worked from the publication's own table or example: EDD Method B 2027
(Example E), Iowa's 2027 formula (Example 1), Missouri's 2027 formula
(its example), Nebraska 2027 Circular EN Table 7, Oklahoma OW-2 (2027)
Table 7, South Carolina WH-1603F (2027), ESD's 2027 Paid Leave rate and
L&I's adopted 2027 hourly rates.
"""

from decimal import ROUND_HALF_UP, Decimal

from app.seed.wa_lni_rates import get_lni_rate
from app.services import state_tax
from app.services.state_tax import get_engine, state_tables_year
from app.services.state_tax.tables import STATES
from app.services.state_tax.tables_2027 import STATES_2027, VERIFIED_2027

D = Decimal
CENT = D("0.01")
READY_2027 = {"CA", "WA", "FL", "IA", "MO", "NE", "NH", "NV", "OK", "SC"}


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


def test_2026_figures_are_unchanged():
    assert get_engine("CA", 2026).t["sdi_rate"] == D("0.013")
    assert get_engine("WA", 2026).t["pfml_total_rate"] == D("0.0113")
    assert STATES["MO"].suta_wage_base == D(9000)
    assert STATES["SC"].exemption == D(5000)
    assert get_lni_rate("4904", 2026)["total"] == D("0.2223")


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
    }
    for code, base in bases.items():
        assert get_engine(code, 2027).suta_wage_base == D(base), code


def test_no_wage_tax_states_withhold_nothing_in_2027():
    for code in ("FL", "NH", "NV"):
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


# --- published figures of states not complete yet ------------------------------
def test_published_figures_of_incomplete_states():
    expected = {
        ("CT", "suta_wage_base"): D(27900),
        ("CT", "paid_leave_rate"): D("0.005"),
        ("DE", "suta_wage_base"): D(16500),
        ("IL", "suta_wage_base"): D(14592),
        ("IN", "flat_rate"): D("0.029"),
        ("KY", "flat_rate"): D("0.035"),
        ("KY", "std_deduction"): D(3470),
        ("KY", "suta_wage_base"): D(12000),
        ("MT", "suta_wage_base"): D(49600),
        ("NJ", "suta_wage_base"): D(46400),
        ("NJ", "worker_ui_wf_swf_rate"): D("0.00425"),
        ("NJ", "worker_tdi_rate"): D("0.0024"),
        ("NJ", "fli_rate"): D("0.0024"),
        ("NJ", "tdi_fli_wage_base"): D(177100),
        ("NY", "suta_wage_base"): D(18600),
        ("NY", "pfl_rate"): D("0.00452"),
        ("NY", "pfl_annual_max"): D("451.81"),
        ("NC", "suta_wage_base"): D(35600),
        ("OR", "suta_wage_base"): D(58600),
        ("OR", "paid_leave_rate"): D("0.01"),
        ("OR", "paid_leave_wage_cap"): D(192300),
        ("PA", "suta_wage_base"): D(10000),
        ("PA", "employee_uc_rate"): D("0.0007"),
        ("UT", "suta_wage_base"): D(52700),
        ("CO", "famli_rate"): D("0.0086"),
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
            assert url.startswith("https://") and words, (code, figure)
