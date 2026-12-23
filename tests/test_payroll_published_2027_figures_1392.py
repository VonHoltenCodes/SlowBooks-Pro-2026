"""A waiting state's published 2027 figures on a 2027 run (#1392).

A state whose 2027 tables are not complete is figured with its 2026 tables
only when a person chooses it (#1590). Such a run takes the 2027 figures the
state has already published in place of the matching 2026 ones, and nothing
else moves: Rhode Island's TDI is 1.2% on a 2027 run, not 2026's 1.1%. Every
recorded figure either replaces one 2026 figure or says why it replaces
none, the run names the figures it was figured with, and a run made before
they were used does not claim them.
"""

import json
from decimal import Decimal

import pytest

from app.models.audit import AuditLog
from app.models.payroll import PayRun
from app.services.payroll_service import (
    META_PUBLISHED_FIGURES,
    PayrollYearError,
    calculate_withholdings,
)
from app.services.state_tax import (
    _BY_YEAR,
    _REGISTRY,
    get_engine,
    prior_state_tables_notes,
    published_figures_used,
    state_tables_refusal,
)
from app.services.state_tax.oregon import (
    OR_YEARS,
    PAID_LEAVE_EMPLOYEE_RATE,
    PAID_LEAVE_EMPLOYER_RATE,
)
from app.services.state_tax.published_2027 import (
    APPLIED_2027,
    RECORDED_ONLY_2027,
    tables_2026,
)
from app.services.state_tax.tables import STATES
from app.services.state_tax.tables_2027 import VERIFIED_2027

D = Decimal

RI_FIGURES = [
    "unemployment wage base $32,000",
    "Temporary Disability Insurance rate 1.2%",
    "Temporary Disability Insurance wage base $100,000",
]
RI_LEFT_OUT = (
    "An employer at Rhode Island's highest unemployment tax rate pays on a "
    "wage base of $33,500, not the $32,000 used here."
)
RI_NOTE = (
    "Rhode Island figured with its 2026 tables, using its published 2027 "
    "figures in place of the matching 2026 ones (chosen when the run was "
    "made): unemployment wage base $32,000; Temporary Disability Insurance "
    "rate 1.2%; Temporary Disability Insurance wage base $100,000. " + RI_LEFT_OUT
)


def _pay(state, year, gross="2000", **kw):
    """One biweekly paycheck, single, with a 1% unemployment rate; a 2027
    one is figured by a person's choice."""
    return calculate_withholdings(
        D(gross),
        year=year,
        work_state=state,
        suta_rate=D("0.01"),
        prior_state_tables=year == 2027,
        **kw,
    )


# --- every recorded figure is accounted for ----------------------------------
def test_every_recorded_figure_is_applied_or_says_why_not():
    recorded = {(code, key) for code, keys in VERIFIED_2027.items() for key in keys}
    applied, only = set(APPLIED_2027), set(RECORDED_ONLY_2027)
    assert recorded - applied - only == set(), "say what it replaces, or why not"
    assert (applied | only) - recorded == set(), "no such recorded figure"
    assert applied & only == set()
    for key, reason in RECORDED_ONLY_2027.items():
        assert reason.endswith(".") and len(reason) > 40, key
    assert only == {
        ("MD", "famli_rate"),
        ("MN", "paid_leave_rate"),
        ("OR", "paid_leave_rate"),
        ("RI", "suta_wage_base_highest_rate"),
    }


def test_the_totals_recorded_only_are_what_the_two_shares_come_to():
    # the reasons given for Minnesota's and Oregon's rates
    [mn_ee], [mn_er] = STATES["MN"].employee_items, STATES["MN"].employer_items
    assert mn_ee.rate + mn_er.rate == VERIFIED_2027["MN"]["paid_leave_rate"][0]
    assert (
        PAID_LEAVE_EMPLOYEE_RATE + PAID_LEAVE_EMPLOYER_RATE
        == VERIFIED_2027["OR"]["paid_leave_rate"][0]
    )


def test_each_applied_figure_replaces_the_2026_one_it_names():
    was = {
        key: figure.read(tables_2026(key[0])) for key, figure in APPLIED_2027.items()
    }
    assert was == {
        ("DE", "suta_wage_base"): D(14500),
        ("GA", "suta_wage_base"): D(9500),
        ("HI", "tdi_weekly_wage_base"): D("1500.21"),
        ("LA", "flat_rate"): D("0.03"),
        ("LA", "suta_wage_base"): D(7000),
        ("MA", "suta_wage_base"): D(15000),
        # new in 2027: the 2026 table has no such item
        ("MD", "famli_employee_rate"): None,
        ("MD", "famli_employer_rate"): None,
        ("MD", "suta_wage_base"): D(8500),
        ("MN", "paid_leave_employee_rate"): D("0.0044"),
        ("MN", "withholding_allowance"): D(5300),
        # the 2026 booklet's chart, as printed
        ("MN", "single_zero_bracket"): D(4700),
        ("MN", "single_over_2"): D(38010),
        ("MN", "single_over_3"): D(114130),
        ("MN", "single_over_4"): D(207850),
        ("MN", "married_zero_bracket"): D(14700),
        ("MN", "married_over_2"): D(63400),
        ("MN", "married_over_3"): D(208180),
        ("MN", "married_over_4"): D(352630),
        ("MS", "rate_over_10000"): D("0.04"),
        ("ND", "suta_wage_base"): D(46600),
        ("OR", "paid_leave_wage_cap"): D(184500),
        ("OR", "suta_wage_base"): D(56700),
        ("RI", "suta_wage_base"): D(30800),
        ("RI", "tdi_rate"): D("0.011"),
        ("RI", "tdi_wage_base"): D(100000),
        ("VA", "suta_wage_base"): D(8000),
        ("VT", "child_care_contribution_rate"): D("0.0044"),
        ("VT", "suta_wage_base"): D(15400),
    }
    for (code, key), figure in APPLIED_2027.items():
        engine = get_engine(code, 2027)
        tables = engine.t if code == "OR" else engine.spec
        assert figure.read(tables) == VERIFIED_2027[code][key][0], (code, key)


def test_nothing_else_in_the_tables_moves():
    for code in VERIFIED_2027:
        engine = get_engine(code, 2027)
        tables = engine.t if code == "OR" else engine.spec
        for (state, _key), figure in APPLIED_2027.items():
            if state == code:
                # the 2026 figure put back gives the 2026 tables exactly
                tables = figure.put(tables, figure.read(tables_2026(code)))
        assert tables == tables_2026(code), code


def test_other_years_and_states_keep_their_own_engines():
    for code in _REGISTRY:
        assert get_engine(code, 2026) is _REGISTRY[code], code
        assert get_engine(code) is _REGISTRY[code], code
        if code in _BY_YEAR[2027]:
            assert get_engine(code, 2027) is _BY_YEAR[2027][code], code
        elif code not in VERIFIED_2027:
            assert get_engine(code, 2027) is _REGISTRY[code], code
    assert get_engine("RI", 2025) is _REGISTRY["RI"]
    assert get_engine("OR", 2025) is _BY_YEAR[2025]["OR"]
    assert OR_YEARS[2026]["suta_wage_base"] == D(56700)


# --- hand-computed paychecks -------------------------------------------------
def test_rhode_island_tdi_below_and_above_the_limit():
    # below $100,000:  2027: 2,000 x 1.2% = 24.00    2026: 2,000 x 1.1% = 22.00
    assert _pay("RI", 2027)["state_other_employee"] == D("24.00")
    assert _pay("RI", 2026)["state_other_employee"] == D("22.00")
    # $99,000 paid already, 1,000 left under the limit:
    #   2027: 1,000 x 1.2% = 12.00    2026: 1,000 x 1.1% = 11.00
    over = {"ytd_gross": D(99000)}
    assert _pay("RI", 2027, **over)["state_other_employee"] == D("12.00")
    assert _pay("RI", 2026, **over)["state_other_employee"] == D("11.00")
    # the limit reached: nothing in either year
    done = {"ytd_gross": D(100000)}
    assert _pay("RI", 2027, **done)["state_other_employee"] == D("0.00")
    assert _pay("RI", 2026, **done)["state_other_employee"] == D("0.00")
    # nothing was published for the income tax: it stays 2026's
    assert _pay("RI", 2027)["state_income"] == _pay("RI", 2026)["state_income"] > 0


def test_unemployment_stops_at_the_published_wage_base():
    # Rhode Island, $31,000 paid already, 2,000 more:
    #   2027 base 32,000: 1,000 x 1% = 10.00    2026 base 30,800: nothing left
    paid = {"ytd_gross": D(31000)}
    assert _pay("RI", 2027, **paid)["suta"] == D("10.00")
    assert _pay("RI", 2026, **paid)["suta"] == D("0.00")
    # Oregon, $57,000 paid already:
    #   2027 base 58,600: 1,600 x 1% = 16.00    2026 base 56,700: nothing left
    paid = {"ytd_gross": D(57000)}
    assert _pay("OR", 2027, **paid)["suta"] == D("16.00")
    assert _pay("OR", 2026, **paid)["suta"] == D("0.00")


def test_oregon_paid_leave_stops_at_the_published_limit():
    # $191,300 paid already, 2,000 more; limit 192,300 in 2027:
    #   employee 1,000 x 0.6% = 6.00, employer 1,000 x 0.4% = 4.00
    #   transit tax 2,000 x 0.1% = 2.00 in both years
    #   2026 limit 184,500: no Paid Leave left
    paid = {"ytd_gross": D(191300), "employer_share_applies": True}
    r = _pay("OR", 2027, **paid)
    assert (r["state_other_employee"], r["state_other_employer"]) == (
        D("8.00"),
        D("4.00"),
    )
    r = _pay("OR", 2026, **paid)
    assert (r["state_other_employee"], r["state_other_employer"]) == (
        D("2.00"),
        D("0.00"),
    )


def test_hawaii_tdi_uses_the_published_weekly_wage_base():
    # the table holds the weekly base x 52:
    #   2027: 1,564.18 x 52 = 81,337.36    2026: 1,500.21 x 52 = 78,010.92
    # $81,000 paid already, 337.36 left in 2027: 337.36 x 0.5% = 1.6868
    paid = {"ytd_gross": D(81000)}
    assert _pay("HI", 2027, **paid)["state_other_employee"] == D("1.69")
    assert _pay("HI", 2026, **paid)["state_other_employee"] == D("0.00")


def test_mississippi_rate_over_10000():
    # 2,000 x 26 = 52,000 - 2,300 deduction - 6,000 exemption = 43,700
    #   over 10,000: 33,700
    #   2027: 33,700 x 3.75% = 1,263.75 / 26 = 48.6058
    #   2026: 33,700 x 4%    = 1,348.00 / 26 = 51.8462
    assert _pay("MS", 2027)["state_income"] == D("48.61")
    assert _pay("MS", 2026)["state_income"] == D("51.85")


def test_minnesota_formula_and_employee_share():
    # The 2027 booklet's computer formula, whole: $5,500 an allowance and the
    # 2027 chart. Single, one allowance, 2,000 x 26 = 52,000:
    #   2027: - 5,500 = 46,500; over 39,190: 7,310 x 6.8% = 497.08
    #         + 1,839.87 = 2,336.95 / 26 = 89.88
    #   2026: - 5,300 = 46,700; over 38,010: 8,690 x 6.8% = 590.92
    #         + 1,782.09 = 2,373.01 / 26 = 91.27
    one = {"state_allowances": 1}
    assert _pay("MN", 2027, **one)["state_income"] == D("89.88")
    assert _pay("MN", 2026, **one)["state_income"] == D("91.27")
    # no allowance:  2027: 12,810 x 6.8% = 871.08 + 1,839.87 = 2,710.95 / 26
    #                2026: 13,990 x 6.8% = 951.32 + 1,782.09 = 2,733.41 / 26
    assert _pay("MN", 2027)["state_income"] == D("104.27")
    assert _pay("MN", 2026)["state_income"] == D("105.13")
    # married, two allowances, 4,000 x 26 = 104,000:
    #   2027: - 11,000 = 93,000; over 65,380: 27,620 x 6.8% = 1,878.16
    #         + 2,689.98 = 4,568.14 / 26 = 175.70
    #   2026: - 10,600 = 93,400; over 63,400: 30,000 x 6.8% = 2,040.00
    #         + 2,605.45 = 4,645.45 / 26 = 178.67
    two = {"state_allowances": 2, "filing_status": "married"}
    assert _pay("MN", 2027, "4000", **two)["state_income"] == D("175.70")
    assert _pay("MN", 2026, "4000", **two)["state_income"] == D("178.67")
    # head of household uses the single chart (Form W-4MN has no such box)
    hoh = {"filing_status": "head_of_household"}
    assert _pay("MN", 2027, **hoh)["state_income"] == D("104.27")


def test_minnesota_table_is_the_2027_chart_as_printed():
    from decimal import ROUND_HALF_UP

    spec = get_engine("MN", 2027).spec
    assert spec.exemption == D(5500)
    # the rates are 2026's, as the 2027 chart prints them
    for status in ("single", "married", "head_of_household"):
        assert [r for _lo, r in spec.brackets[status]] == [
            D("0.0535"),
            D("0.068"),
            D("0.0785"),
            D("0.0985"),
        ]
    # the chart's "Add" column: the tax on all the rows below
    printed = {
        "single": ["1839.87", "7183.99", "14779.65"],
        "married": ["2689.98", "12853.94", "24561.43"],
    }
    for status, adds in printed.items():
        rows, total, got = spec.brackets[status], D(0), []
        for (lo, rate), (hi, _rate) in zip(rows, rows[1:]):
            total += (hi - lo) * rate
            got.append(str(total.quantize(D("0.01"), rounding=ROUND_HALF_UP)))
        assert got == adds, status
    # and the run says the chart once, not row by row
    assert published_figures_used(2027, "MN") == {
        "MN": [
            "Paid Leave employee rate 0.44%",
            "amount per withholding allowance $5,500",
            "2027 income tax withholding chart",
        ]
    }
    # Paid Leave, the employee's: 2,000 x 0.44% = 8.80 in both years
    assert _pay("MN", 2027)["state_other_employee"] == D("8.80")
    assert _pay("MN", 2026)["state_other_employee"] == D("8.80")


def test_figures_published_unchanged_come_to_the_same_tax():
    # Louisiana: 52,000 - 12,875 = 39,125 x 3% = 1,173.75 / 26 = 45.1442
    assert _pay("LA", 2027)["state_income"] == D("45.14")
    assert _pay("LA", 2026)["state_income"] == D("45.14")
    # Vermont's Child Care Contribution, the employer's: 2,000 x 0.44% = 8.80
    assert _pay("VT", 2027)["state_other_employer"] == D("8.80")
    assert _pay("VT", 2026)["state_other_employer"] == D("8.80")


def test_the_choice_is_still_needed():
    with pytest.raises(PayrollYearError) as e:
        calculate_withholdings(D("2000"), year=2027, work_state="RI")
    assert str(e.value) == (
        "SlowBooks Pro does not yet have 2027 payroll tables for Rhode Island. "
        "To run payroll now, choose to figure Rhode Island with its 2026 "
        "tables, using its published 2027 figures in place of the matching "
        "2026 ones; the choice is recorded on the run. " + RI_LEFT_OUT
    )


# --- what the person is told -------------------------------------------------
def test_a_state_with_nothing_published_is_not_said_to_use_any():
    assert state_tables_refusal(2027, ["TN"]).endswith(
        "choose to figure Tennessee with its 2026 tables; the choice is "
        "recorded on the run."
    )
    assert state_tables_refusal(2027, ["RI", "TN", "AR"]).endswith(
        "choose to figure Arkansas and Tennessee with their 2026 tables, and "
        "Rhode Island with its 2026 tables, using its published 2027 figures "
        "in place of the matching 2026 ones; the choice is recorded on the run. "
        + RI_LEFT_OUT
    )
    assert prior_state_tables_notes(
        "AR:2026,RI:2026,TN:2026", 2027, {"RI": RI_FIGURES}
    ) == [
        "Arkansas and Tennessee figured with 2026 tables (chosen when the run "
        "was made).",
        RI_NOTE,
    ]


def test_the_figures_named_are_the_ones_the_paycheck_used():
    assert published_figures_used(2027, "ri") == {"RI": RI_FIGURES}
    # works in North Dakota, income tax follows Minnesota: Minnesota's
    # allowance, and not its Paid Leave; North Dakota's unemployment base
    assert published_figures_used(2027, "ND", "MN") == {
        "MN": [
            "amount per withholding allowance $5,500",
            "2027 income tax withholding chart",
        ],
        "ND": ["unemployment wage base $47,800"],
    }
    # Virginia published no income tax figure, so one who only withholds
    # there used none
    assert published_figures_used(2027, "DC", "VA") == {}
    assert published_figures_used(2026, "RI") == {}
    assert published_figures_used(2027, "KY") == {}
    assert published_figures_used(2027, "TN") == {}
    assert published_figures_used(2027, "") == {}


# --- through the pay run -----------------------------------------------------
def _employee(api, **kw):
    body = {
        "first_name": "Test",
        "last_name": "Worker",
        "pay_type": "hourly",
        "pay_rate": 25,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "RI",
        "residence_state": "RI",
    }
    body.update(kw)
    r = api.post("/api/employees", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _post_run(api, emp_ids, pay_date="2027-01-08", **extra):
    return api.post(
        "/api/payroll",
        json={
            "period_start": f"{pay_date[:4]}-01-01",
            "period_end": pay_date,
            "pay_date": pay_date,
            "stubs": [{"employee_id": i, "hours": 80} for i in emp_ids],
            **extra,
        },
    )


def test_the_run_takes_the_figures_and_names_them(client, db_session):
    ids = [_employee(client)["id"], _employee(client, first_name="Second")["id"]]
    r = _post_run(client, ids)
    assert r.status_code == 422, r.text
    assert r.json()["prior_state_tables"] == [
        {
            "state": "RI",
            "name": "Rhode Island",
            "year": 2026,
            "published": True,
            "not_figured": RI_LEFT_OUT,
        }
    ]
    r = _post_run(client, ids, use_prior_state_tables=True)
    assert r.status_code == 201, r.text
    made = r.json()
    # 80 hours x $25 = 2,000 x 1.2% = 24.00
    assert [s["state_other_employee"] for s in made["stubs"]] == [24.0, 24.0]
    assert made["prior_state_tables"] == "RI:2026"
    assert made["tables_choice"] == [RI_NOTE]
    got = client.get(f"/api/payroll/{made['id']}").json()
    assert got["tables_choice"] == [RI_NOTE]
    assert got["notes"].count(RI_NOTE) == 1
    [row] = db_session.query(AuditLog).filter(AuditLog.action == "OVERRIDE").all()
    assert row.record_id == made["id"]
    assert row.new_values["note"] == RI_NOTE


def test_the_pay_stub_of_such_a_run_still_prints(client):
    # on its own: printing needs the PDF engine, which Windows CI does not
    # carry, and the test above must run there
    emp = _employee(client)
    r = _post_run(client, [emp["id"]], use_prior_state_tables=True)
    assert r.status_code == 201, r.text
    made = r.json()
    pdf = client.get(f"/api/payroll/{made['id']}/paystub/{made['stubs'][0]['id']}")
    assert pdf.status_code == 200, pdf.text


def test_a_2026_run_records_none_of_it(client, db_session):
    emp = _employee(client)
    r = _post_run(client, [emp["id"]], "2026-01-09", use_prior_state_tables=True)
    assert r.status_code == 201, r.text
    # 2,000 x 1.1% = 22.00
    assert r.json()["stubs"][0]["state_other_employee"] == 22.0
    assert r.json()["tables_choice"] == []
    stub = db_session.get(PayRun, r.json()["id"]).stubs[0]
    assert META_PUBLISHED_FIGURES not in json.loads(stub.detail_json)


def test_a_run_made_before_the_figures_were_used_does_not_claim_them(
    client, db_session
):
    emp = _employee(client)
    r = _post_run(client, [emp["id"]], use_prior_state_tables=True)
    assert r.status_code == 201, r.text
    stub = db_session.get(PayRun, r.json()["id"]).stubs[0]
    detail = json.loads(stub.detail_json)
    del detail[META_PUBLISHED_FIGURES]  # as an earlier version left it
    stub.detail_json = json.dumps(detail)
    db_session.commit()
    got = client.get(f"/api/payroll/{r.json()['id']}").json()
    assert got["tables_choice"] == [
        "Rhode Island figured with 2026 tables (chosen when the run was made)."
    ]


def test_the_unemployment_report_uses_the_base_the_run_used(client, seed_accounts):
    # 80 hours x $425 = 34,000 in one check: taxable to 32,000 in 2027
    emp = _employee(client, pay_rate=425)
    r = _post_run(client, [emp["id"]], use_prior_state_tables=True)
    assert r.status_code == 201, r.text
    r = client.post(f"/api/payroll/{r.json()['id']}/process")
    assert r.status_code == 200, r.text
    sui = client.get("/api/tax-forms/sui?year=2027&quarter=1&state=RI").json()
    [line] = sui["employees"]
    assert float(line["total_wages"]) == 34000
    assert float(line["suta_taxable_wages"]) == 32000


# --- what such a run leaves out is said with the choice and on the run --------
def test_what_is_not_figured_is_said_and_holds_the_recorded_figures():
    from app.services.state_tax import not_figured
    from app.services.state_tax.published_2027 import NOT_FIGURED_2027

    assert NOT_FIGURED_2027 == {"RI": RI_LEFT_OUT}
    # the sentence is about a figure that is recorded and replaces nothing,
    # and says the recorded values: $33,500 and $32,000
    assert ("RI", "suta_wage_base_highest_rate") in RECORDED_ONLY_2027
    assert VERIFIED_2027["RI"]["suta_wage_base_highest_rate"][0] == D(33500)
    assert VERIFIED_2027["RI"]["suta_wage_base"][0] == D(32000)

    assert not_figured("ri", 2027) == RI_LEFT_OUT
    # nothing to say for another year, a state with nothing left out, or one
    # whose 2027 tables are complete
    assert not_figured("RI", 2026) is None
    assert not_figured("MD", 2027) is None
    assert not_figured("IL", 2027) is None

    # the refusal, for a person and for a token; the run's note is RI_NOTE
    assert state_tables_refusal(2027, ["RI"]).endswith(
        "the choice is recorded on the run. " + RI_LEFT_OUT
    )
    assert state_tables_refusal(2027, ["RI"], by_person=False).endswith(
        "an AI assistant cannot make that choice. " + RI_LEFT_OUT
    )
    assert state_tables_refusal(2027, ["RI", "MD"]).endswith(
        "recorded on the run. " + RI_LEFT_OUT
    )
    # a run made before the figures were used claims nothing of the kind
    assert prior_state_tables_notes("RI:2026") == [
        "Rhode Island figured with 2026 tables (chosen when the run was made)."
    ]


# --- Maryland's FAMLI, new in 2027 and published whole ------------------------
def test_maryland_famli_is_figured_from_2027_and_not_before():
    from app.services.payroll_service import ss_wage_base
    from app.services.state_tax.published_2027 import SS_BASE_2027

    # the two shares recorded are the recorded total: 0.45% + 0.45% = 0.9%
    md = VERIFIED_2027["MD"]
    assert (
        md["famli_employee_rate"][0] + md["famli_employer_rate"][0]
        == md["famli_rate"][0]
        == D("0.009")
    )
    # "up to the Social Security wage cap": 2027's, $192,300
    assert SS_BASE_2027 == ss_wage_base(2027) == D(192300)

    # 2027: 2,000 x 0.45% = 9.00 from the employee and 9.00 from the employer
    assert _pay("MD", 2027)["state_other_employee"] == D("9.00")
    assert _pay("MD", 2027)["state_other_employer"] == D("9.00")
    # 2026: there is no FAMLI contribution
    assert _pay("MD", 2026)["state_other_employee"] == D("0.00")
    assert _pay("MD", 2026)["state_other_employer"] == D("0.00")
    # $192,000 paid already, 300 left under the limit: 300 x 0.45% = 1.35
    near = {"ytd_gross": D(192000)}
    assert _pay("MD", 2027, **near)["state_other_employee"] == D("1.35")
    assert _pay("MD", 2027, **near)["state_other_employer"] == D("1.35")
    # the limit reached: nothing
    done = {"ytd_gross": D(192300)}
    assert _pay("MD", 2027, **done)["state_other_employee"] == D("0.00")
    # nothing was published for the income tax: it stays 2026's
    assert _pay("MD", 2027)["state_income"] == _pay("MD", 2026)["state_income"] > 0

    # the run's record names both shares
    assert published_figures_used(2027, "MD") == {
        "MD": [
            "family and medical leave (FAMLI) employee rate 0.45%",
            "family and medical leave (FAMLI) employer rate 0.45%",
            "unemployment wage base $8,500",
        ]
    }
