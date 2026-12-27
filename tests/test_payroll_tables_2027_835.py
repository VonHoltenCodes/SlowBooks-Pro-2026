"""A 2027 pay date and the states without 2027 tables (#835, #1590).

A pay run is figured with its own year's tables, or, for a year earlier
than a state's oldest, the nearest year's (#818). A year later than the
newest a state keeps is not figured with an older year's tables by default:
the run is refused, before anything is written, with a sentence naming each
state that has none yet and how to go on, a person's tick to figure it with
its newest tables (#1590, tests/test_payroll_prior_state_tables_1590.py).
The federal schedules gate first: with no
Pub 15-T for the year (2028 today), every run dated in it is refused.
SlowBooks keeps Pub 15-T (2027)'s schedules, so a 2027 run is figured in
a state with 2027 tables and refused, naming it, in one without.

Some tests stand in a registry whose only 2027 engine is Texas's, so a run
can be seen going through beside a state with none; it is used only inside
the test.
"""

from decimal import Decimal

import pytest

from app.services import payroll_service as ps
from app.services import state_tax
from app.services.payroll_service import (
    PayrollYearError,
    calculate_withholdings,
    tables_refusal,
    tables_year_refusal,
)
from app.services.state_tax import (
    TableEngine,
    state_has_tables,
    state_tables_refusal,
)
from app.services.state_tax.tables import STATES

D = Decimal


@pytest.fixture
def texas_2027_stand_in(monkeypatch):
    """Texas as the only state with 2027 tables, for this test only."""
    monkeypatch.setitem(state_tax._BY_YEAR, 2027, {"TX": TableEngine(STATES["TX"])})


# --- the year check ---------------------------------------------------------
def test_no_federal_schedule_refuses_every_run_of_the_year():
    assert not ps.has_tables(2028)
    assert tables_refusal(2028, ()) == tables_year_refusal(2028)
    with pytest.raises(PayrollYearError) as e:
        calculate_withholdings(D("2000"), year=2028, work_state="KY")
    assert "not for 2028" in str(e.value)


def test_the_federal_2027_schedules_leave_only_the_state_check():
    assert ps.has_tables(2027)
    assert tables_refusal(2027, ()) is None
    with pytest.raises(PayrollYearError) as e:
        calculate_withholdings(D("2000"), year=2027, work_state="GA")
    assert str(e.value) == state_tables_refusal(2027, ["GA"])


def test_an_earlier_year_still_uses_the_nearest_tables_and_a_later_one_does_not():
    # Georgia keeps 2026's only: 2025 is figured with them (and says so)
    assert state_has_tables("GA", 2025)
    assert state_has_tables("GA", 2026)
    assert not state_has_tables("GA", 2027)
    # New York keeps 2026's and 2027's (#1392): 2025 uses 2026's
    assert state_has_tables("NY", 2027) and not state_has_tables("NY", 2028)
    assert state_tax.state_tables_year("NY", 2025) == 2026
    # Oregon keeps 2025's through 2027's, not 2028's
    assert state_has_tables("OR", 2025) and state_has_tables("OR", 2027)
    assert not state_has_tables("OR", 2028)
    # Washington keeps 2025's through 2027's, not 2028's
    assert state_has_tables("WA", 2027) and not state_has_tables("WA", 2028)
    # a blank or unknown code has no state figures to be dated
    assert state_has_tables("", 2027)
    assert state_has_tables(None, 2027)
    assert state_has_tables("ZZ", 2027)


def test_every_state_without_2027_tables_refuses_2027():
    for code in state_tax._REGISTRY:
        assert state_has_tables(code, 2027) == (
            code in state_tax._BY_YEAR.get(2027, {})
        ), code


def test_the_state_sentence_names_each_state_once_and_in_order():
    msg = state_tables_refusal(2027, ["ga", "LA", "GA", "", None])
    assert msg == (
        "SlowBooks Pro does not yet have 2027 payroll tables for Georgia and "
        "Louisiana. To run payroll now, choose to figure Georgia and Louisiana with "
        "their 2026 tables, using their published 2027 figures in place of the "
        "matching 2026 ones; the choice is recorded on the run."
    )
    assert state_tables_refusal(2026, ["GA", "LA"]) is None
    assert state_tables_refusal(None, ["GA"]) is None


def test_a_2027_run_in_a_state_with_none_is_refused():
    with pytest.raises(PayrollYearError) as e:
        calculate_withholdings(D("2000"), year=2027, work_state="GA")
    assert str(e.value) == state_tables_refusal(2027, ["GA"])
    # a blank work state figures no state taxes, so nothing is missing
    r = calculate_withholdings(D("2000"), year=2027, work_state="")
    assert r["state_income"] == 0


def test_a_state_with_2027_tables_runs_and_its_withholding_state_is_checked(
    texas_2027_stand_in,
):
    r = calculate_withholdings(D("2000"), year=2027, work_state="TX")
    assert r["gross"] == D("2000.00")
    # income tax follows the residence state under reciprocity: that state's
    # tables are needed too
    with pytest.raises(PayrollYearError) as e:
        calculate_withholdings(
            D("2000"), year=2027, work_state="TX", withholding_state="GA"
        )
    assert "Georgia" in str(e.value) and "Texas" not in str(e.value)


# --- through the pay run ----------------------------------------------------
def _employee(client, **kw):
    body = {
        "first_name": "Test",
        "last_name": "Worker",
        "pay_type": "hourly",
        "pay_rate": 25,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "work_state": "GA",
    }
    body.update(kw)
    r = client.post("/api/employees", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _post_run(client, stubs, pay_date="2027-01-08"):
    return client.post(
        "/api/payroll",
        json={
            "period_start": "2026-12-26",
            "period_end": "2027-01-08",
            "pay_date": pay_date,
            "stubs": stubs,
        },
    )


def test_a_2028_run_is_refused_and_writes_nothing(client):
    emp = _employee(client, work_state="KY")
    r = _post_run(client, [{"employee_id": emp["id"], "hours": 80}], "2028-01-07")
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == tables_year_refusal(2028)
    assert client.get("/api/payroll").json() == []


def test_a_2027_run_is_figured_where_the_state_has_2027_tables(client):
    # Kentucky's 2027 tables are in (tables_2027.py); Georgia's are not
    assert state_has_tables("KY", 2027) and not state_has_tables("GA", 2027)
    oh = _employee(client, first_name="Waiting")
    r = _post_run(client, [{"employee_id": oh["id"], "hours": 80}])
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == state_tables_refusal(2027, ["GA"])
    assert client.get("/api/payroll").json() == []
    ky = _employee(client, work_state="KY", first_name="Ready")
    r = _post_run(client, [{"employee_id": ky["id"], "hours": 80}])
    assert r.status_code == 201, r.text
    # a person's tick figures Georgia with its 2026 tables (#1590)
    r = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-12-26",
            "period_end": "2027-01-08",
            "pay_date": "2027-01-08",
            "stubs": [{"employee_id": oh["id"], "hours": 80}],
            "use_prior_state_tables": True,
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["prior_state_tables"] == "GA:2026"


def test_a_2027_run_names_the_states_with_no_tables_and_writes_nothing(
    client, texas_2027_stand_in
):
    tx = _employee(client, work_state="TX", first_name="Ready")
    oh = _employee(client, work_state="GA", first_name="Waiting")
    r = _post_run(
        client,
        [
            {"employee_id": tx["id"], "hours": 80},
            {"employee_id": oh["id"], "hours": 80},
        ],
    )
    assert r.status_code == 422, r.text
    assert r.json()["detail"] == state_tables_refusal(2027, ["GA"])
    assert client.get("/api/payroll").json() == []
    # the stub's own work state is read, as the run reads it
    r = _post_run(
        client,
        [{"employee_id": oh["id"], "hours": 80, "work_state": "TX"}],
    )
    assert r.status_code == 201, r.text


def test_a_2026_run_is_unchanged(client):
    emp = _employee(client)
    r = _post_run(client, [{"employee_id": emp["id"], "hours": 80}], "2026-12-18")
    assert r.status_code == 201, r.text
