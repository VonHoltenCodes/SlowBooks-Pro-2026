"""Pennsylvania counts Section 125 deductions as unemployment wages (#1963).

FUTA leaves an employee's Section 125 salary reductions out of wages, and
SlowBooks Pro did the same for every state's unemployment tax. Pennsylvania's
law has no such exclusion, so from pay dated in 2027 its employer
unemployment tax, the year's wage base and the state report are figured with
those amounts left in. Social Security, Medicare and FUTA are as before, and
so is every other state. Every name and number here is made up."""

from decimal import Decimal as D

import pytest

from app.routes.payroll.ytd import wage_base_ytd
from app.services.payroll_service import (
    calculate_withholdings,
    suta_counts_section_125,
)
from app.services.tax_forms.state_sui import compute_sui

CAFETERIA = {
    "category": "pretax",
    "reduces_federal": True,
    "reduces_state": True,
    "reduces_fica": True,
}


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _employee(client, last, state):
    body = {
        "first_name": "Test",
        "last_name": last,
        "pay_type": "salary",
        "pay_rate": 52000,  # $2,000.00 every two weeks
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": state,
    }
    return _ok(client.post("/api/employees", json=body))["id"]


def _dental(client, emp, code="DENT"):
    made = _ok(
        client.post(
            "/api/benefits/codes",
            json={
                "code": code,
                "name": "Dental",
                "kind": "both",
                "calc_method": "fixed_amount",
                "rate": {"employee_rate": 100, "employer_rate": 0},
                **CAFETERIA,
            },
        )
    )
    _ok(
        client.post(
            "/api/benefits/enrollments",
            json={"employee_id": emp, "benefit_code_id": made["id"]},
        )
    )


def _paid(client, pay_date, *emps):
    run = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": pay_date,
                "period_end": pay_date,
                "pay_date": pay_date,
                "stubs": [{"employee_id": e} for e in emps],
            },
        )
    )
    _ok(client.post(f"/api/payroll/{run['id']}/process"))
    stubs = _ok(client.get(f"/api/payroll/{run['id']}"))["stubs"]
    return {s["employee_id"]: s for s in stubs}


def test_which_states_and_years():
    assert suta_counts_section_125("PA", 2027)
    assert suta_counts_section_125(" pa ", 2028)
    assert not suta_counts_section_125("PA", 2026)
    assert not suta_counts_section_125("OH", 2027)
    assert not suta_counts_section_125("", 2027)
    assert not suta_counts_section_125(None, 2027)
    assert not suta_counts_section_125("PA", None)


def test_the_reporters_paycheck():
    """$3.51 of pre-tax dental and vision at 1.419%: 33.14, not 33.09."""

    def suta(state, year):
        got = calculate_withholdings(
            D("2335.45"),
            work_state=state,
            pretax_deductions=D("3.51"),
            pretax_fica=D("3.51"),
            suta_rate=D("0.01419"),
            year=year,
        )
        return got["suta"], got["futa"], got["ss"]

    pa, futa, ss = suta("PA", 2027)
    assert pa == D("33.14")
    # Social Security and FUTA still leave the deduction out
    assert ss == D("144.58")  # 6.2% of 2,331.94
    assert futa == D("13.99")  # 0.6% of 2,331.94
    assert suta("PA", 2026)[0] == D("33.09")
    assert suta("OH", 2027)[0] == D("33.09")


def test_a_pay_run_the_wage_base_and_the_state_report_agree(client, db_session):
    with_plan = _employee(client, "Plan", "PA")
    without = _employee(client, "Plain", "PA")
    _dental(client, with_plan)
    stubs = _paid(client, "2027-01-05", with_plan, without)

    # the deduction takes nothing off Pennsylvania's unemployment wages
    assert D(str(stubs[with_plan]["suta_tax"])) == D(str(stubs[without]["suta_tax"]))
    assert D(str(stubs[with_plan]["suta_tax"])) > 0
    # and still comes off Social Security's and FUTA's
    assert D(str(stubs[with_plan]["employer_ss_tax"])) == D("117.80")  # 6.2% of 1,900
    assert D(str(stubs[without]["employer_ss_tax"])) == D("124.00")
    assert D(str(stubs[with_plan]["futa_tax"])) < D(str(stubs[without]["futa_tax"]))

    bases = wage_base_ytd(db_session, with_plan, 2027, work_state="PA")
    assert bases["suta"] == D("2000.00")
    assert bases["futa"] == bases["ss"] == D("1900.00")

    report = compute_sui(db_session, 2027, 1, "PA")
    by_name = {e["name"]: e for e in report["employees"]}
    assert by_name["Test Plan"]["suta_taxable_wages"] == D("2000.00")
    assert by_name["Test Plain"]["suta_taxable_wages"] == D("2000.00")


def test_another_state_and_an_earlier_year_are_as_they_were(client, db_session):
    ohio = _employee(client, "Ohio", "OH")
    penn = _employee(client, "Penn", "PA")
    plain = _employee(client, "Plain", "PA")
    _dental(client, ohio, "DENT1")
    _dental(client, penn, "DENT2")

    then = _paid(client, "2026-12-18", penn, plain)
    assert D(str(then[penn]["suta_tax"])) < D(str(then[plain]["suta_tax"]))
    assert wage_base_ytd(db_session, penn, 2026, work_state="PA")["suta"] == D(
        "1900.00"
    )
    q4 = compute_sui(db_session, 2026, 4, "PA")
    assert {e["name"]: e["suta_taxable_wages"] for e in q4["employees"]} == {
        "Test Penn": D("1900.00"),
        "Test Plain": D("2000.00"),
    }

    _paid(client, "2027-01-05", ohio)
    assert wage_base_ytd(db_session, ohio, 2027, work_state="OH")["suta"] == D(
        "1900.00"
    )
    [row] = compute_sui(db_session, 2027, 1, "OH")["employees"]
    assert row["suta_taxable_wages"] == D("1900.00")
