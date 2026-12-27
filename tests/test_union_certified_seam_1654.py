"""Union payroll (#1654): the rate sheet's options and certified payroll as
one feature.

A union time entry on a job marked for certified payroll is frozen with
the ORDINARY wage line's rate (never a premium, daily minimum or allowance
line, which share its classification and sheet), plus what the options
added for that entry: the premium per hour on its hours, the hours paid to
reach the daily minimum when the day's main work was this entry, and its
day's allowances. The weekly report then shows the rate actually paid, the
minimum's hours as minimum pay (not hours worked on a day) and a gross on
the project that ties to the stub; allowances are listed under the table,
never in the gross on the project (they are not wages for the prevailing
wage rate).

Every name and number is made up. The union book is
tests/test_union_options_1654.py's Test Local 30 (Journeyman $40; Health
$10/hr, Pension $2/hr paid, Annuity 10% of gross, Dues $1/hr member).
"""

from datetime import date
from decimal import Decimal

from app.models.certified_payroll import PayStubCertifiedEntry
from app.models.payroll import Employee, PayRun, PayStub
from app.models.union_payroll import UnionLocal
from app.services import prevailing, union_options, union_sheets
from tests import test_prevailing_wage_1654 as pw
from tests.test_union_options_1654 import (
    RULE,
    _extras,
    _ok,
    _post,
    lines,
    log,
    member,
    mini,
    pay,
    set_options,
)

D = Decimal


def certified_job(client, name="Test Hall", first_week_ending="2026-07-11", det=None):
    owner = _post(client, "/api/customers", {"name": f"{name} Owner"})
    job = _post(client, "/api/jobs", {"customer_id": owner["id"], "name": name})
    body = {"first_week_ending": first_week_ending, "project_number": "P-200"}
    if det is not None:
        body["determination_local_id"] = det
    _ok(client.put(f"/api/union/certified/jobs/{job['id']}", json=body))
    return job["id"]


def report(client, job, week_ending="2026-07-11"):
    return _ok(
        client.get(
            f"/api/union/certified/report?job_id={job}&week_ending={week_ending}"
        )
    )


def frozen(db, stub_id):
    return {
        f.time_entry_id: f
        for f in db.query(PayStubCertifiedEntry).filter_by(pay_stub_id=stub_id)
    }


def wage_total(stub, kinds=(None, "premium", "minimum")):
    return sum(
        (D(str(w["amount"])) for w in stub["union_wages"] if w["line_kind"] in kinds),
        D("0"),
    )


def test_the_entry_freezes_the_wage_and_what_the_options_added(
    client, seed_accounts, db_session
):
    m = mini(client, options={"daily_minimum_hours": 8})
    x = _extras(client, m)  # Height $2/hr, Parking $10 not taxable, Board $50
    job = certified_job(client)
    emp = member(client, m)
    # Monday: 6 hours with Height and Parking, two short of the minimum
    short = log(
        client,
        emp["id"],
        "2026-07-06",
        job_id=job,
        hours_regular=6,
        union_extra_ids=[x["Height"], x["Parking"]],
    )
    # Tuesday: 8 and 2 overtime with Height and Board
    long = log(
        client,
        emp["id"],
        "2026-07-07",
        job_id=job,
        hours_regular=8,
        hours_overtime=2,
        union_extra_ids=[x["Height"], x["Board"]],
    )
    draft = pay(client, emp["id"])
    stub = draft["stubs"][0]
    # the stub: wages 14 x 40 + 2 x 60 = 680, Height 2 x (14 + 3) = 34,
    # minimum 2 x 40 = 80, Board 50 taxable; Parking 10 not taxable
    assert wage_total(stub) == D("794.00")
    assert D(str(stub["gross_pay"])) == D("844.00")
    assert D(str(stub["reimbursements"])) == D("10.00")
    got = frozen(db_session, stub["id"])
    a, b = got[short["id"]], got[long["id"]]
    # the ordinary wage, never the premium's $2 or the minimum line
    assert (a.rate, b.rate) == (D("40"), D("40"))
    assert (a.premium_rate, a.premium_names) == (D("2"), "Height")
    assert a.minimum_hours == D("2") and b.minimum_hours is None
    assert (a.allowance_other, a.allowance_taxable) == (D("10"), None)
    assert (b.allowance_taxable, b.allowance_other) == (D("50"), None)
    _post(client, f"/api/payroll/{draft['id']}/process")

    rep = report(client, job)
    (row,) = rep["lines"]
    assert (row["rate_base"], row["premium"], row["premium_names"]) == (
        40,
        2,
        "Height",
    )
    # the rate actually paid, overtime figured on the wage and the premium
    assert (row["rate_st"], row["rate_ot"]) == (42, 63)
    # the days show hours worked; the minimum is its own figure
    assert row["st"][1:3] == [6, 8] and row["ot"][2] == 2
    assert (row["total_st"], row["total_ot"], row["minimum_hours"]) == (14, 2, 2)
    assert row["total_hours"] == 18
    # 6 x 42 + 8 x 42 + 2 x 63 + the minimum 2 x 40: the stub's wage lines,
    # cent for cent (every entry of the stub is on this job, this week)
    assert D(str(row["gross_project"])) == D("794.00") == wage_total(stub)
    # the allowances, beside the gross and never in it
    assert (row["allowance_taxable"], row["allowance_other"]) == (50, 10)
    assert rep["total_minimum"] == 2 and rep["total_allowances"] == 60
    # and the printed report says each of them
    from app.services import certified_payroll as cp

    built = cp.build(db_session, job, "2026-07-11")
    csv = cp.csv_text(built).splitlines()
    head = csv[0].split(",")
    vals = dict(zip(head, csv[1].split(",")))
    assert vals["rate_st"] == "42.00" and vals["base_rate"] == "40.00"
    assert vals["premium_per_hour"] == "2.00" and vals["premium"] == "Height"
    assert vals["minimum_pay_hours"] == "2.00"
    assert vals["gross_this_project"] == "794.00"
    assert (vals["allowances_taxable"], vals["allowances_not_taxable"]) == (
        "50.00",
        "10.00",
    )


def test_the_minimum_belongs_to_the_days_main_work(client, seed_accounts, db_session):
    """Two entries on a short day: the minimum goes to the classification
    with the most hours that day (the first entry on a tie), as the pay run
    pays it, and so to that entry's job."""
    m = mini(client, options={"daily_minimum_hours": 8})
    hall = certified_job(client, "Test Hall")
    yard = certified_job(client, "Test Yard")
    emp = member(client, m)
    small = log(client, emp["id"], "2026-07-06", job_id=hall, hours_regular=2)
    main = log(
        client,
        emp["id"],
        "2026-07-06",
        job_id=yard,
        hours_regular=3,
        union_classification_id=m["cls"]["Apprentice 1"],
    )
    stub = pay(client, emp["id"])["stubs"][0]
    (mline,) = lines(stub, "minimum")
    assert mline["classification_name"] == "Apprentice 1"
    assert mline["hours_regular"] == 3 and mline["wage"] == 20
    got = frozen(db_session, stub["id"])
    assert got[main["id"]].minimum_hours == D("3")
    assert got[small["id"]].minimum_hours is None


def test_a_sunday_at_double_time_agrees_with_the_stub(client, seed_accounts):
    m = mini(client, options=RULE)
    job = certified_job(client)
    emp = member(client, m)
    sat = log(client, emp["id"], "2026-07-11", job_id=job, hours_regular=4)
    sun = log(client, emp["id"], "2026-07-12", job_id=job, hours_regular=3)
    assert (sat["hours_overtime"], sun["hours_doubletime"]) == (4, 3)
    draft = pay(client, emp["id"], start="2026-07-06", end="2026-07-19")
    stub = draft["stubs"][0]
    _post(client, f"/api/payroll/{draft['id']}/process")
    # Saturday in the week ending 07-11, Sunday in the next
    (s1,) = report(client, job, "2026-07-11")["lines"]
    (s2,) = report(client, job, "2026-07-18")["lines"]
    assert (s1["total_st"], s1["total_ot"], s1["rate_ot"], s1["rate_dt"]) == (
        0,
        4,
        60,
        None,
    )
    assert (s2["total_st"], s2["total_ot"], s2["rate_dt"]) == (0, 3, 80)
    assert s1["gross_project"] == 240 and s2["gross_project"] == 240
    (ordinary,) = lines(stub, None)
    assert (ordinary["hours_overtime"], ordinary["hours_doubletime"]) == (4, 3)
    assert D(str(ordinary["amount"])) == D("480.00")


def _local_sheet(client, local_id):
    return _ok(client.get(f"/api/union/locals/{local_id}"))["sheets"][0]["id"]


def test_the_warning_compares_the_ordinary_wage_and_the_fringe_paid(
    client, seed_accounts, db_session
):
    """Test Local 30 pays a Laborer $28 and Health $5; the determination
    $30 and $10. A premium on the entry is not the wage, and hours with no
    employer contributions carried no fringe at all."""
    b = pw.book(client)
    sheet = _local_sheet(client, b["local"])
    _ok(set_options(client, sheet, {"no_contribution_hours": True}))
    extras = _ok(
        client.put(
            f"/api/union/sheets/{sheet}/extras",
            json=[{"name": "Height", "kind": "premium_per_hour", "amount": "5"}],
        )
    )["extras"]
    height = extras[0]["id"]
    emp = pw.person(
        client, "Una", union_local_id=b["local"], union_classification_id=b["ulab"]
    )
    first = pw.entry(
        client,
        emp["id"],
        "2026-07-06",
        b["school"],
        hours_regular=8,
        union_extra_ids=[height],
    )
    pw.entry(
        client,
        emp["id"],
        "2026-07-07",
        b["school"],
        hours_regular=8,
        union_no_contribution=True,
    )
    r = pw.run(client, emp["id"])
    assert r.status_code == 201, r.text
    stub = r.json()["stubs"][0]
    f = frozen(db_session, stub["id"])[first["id"]]
    assert f.kind == "union" and f.rate == D("28") and f.premium_rate == D("5")
    warnings = " ".join(r.json().get("warnings") or [])
    # the day with contributions: 40 - (28 + 5) = 7; the day without: 12
    assert "$28.00 plus $5.00 to the employer funds" in warnings
    assert "$7.00 an hour less" in warnings
    assert "$28.00 plus $0.00 to the employer funds" in warnings
    assert "$12.00 an hour less" in warnings
    # the employer's warning: on the pay run's page, never on the stub PDF
    from app.models.payroll import PayStub
    from app.services import paystub_pdf

    run = _ok(client.get(f"/api/payroll/{r.json()['id']}"))
    assert "$7.00 an hour less" in " ".join(run["stubs"][0].get("notes") or [])
    row = db_session.get(PayStub, stub["id"])
    assert not any("an hour less" in n for n in paystub_pdf._stub_notes(row))


def test_one_function_decides_the_sheet_in_force_everywhere(
    client, seed_accounts, db_session
):
    """A determination's new sheet dated Wednesday 2026-07-08 that starts
    with the pay week takes over on Monday 2026-07-13: until then the old
    sheet pays, on the pay run, the in-force answer and the certified
    payroll lookup alike."""
    b = pw.book(client, union=False)
    old = _ok(client.get(f"/api/union/locals/{b['det']}"))["sheets"][0]["id"]
    new = _ok(
        client.post(
            f"/api/union/sheets/{old}/copy-forward",
            json={"effective_from": "2026-07-08", "label": "Determination July"},
        )
    )
    _ok(set_options(client, new["id"], {"starts_at_pay_week": True}))
    grid = [
        {"classification_id": b["lab"], "method": "amount", "value": "35"},
        {"classification_id": b["op"], "method": "amount", "value": "40"},
    ]
    _ok(
        client.put(
            f"/api/union/sheets/{new['id']}/grid",
            json={
                "wages": grid,
                "cells": [
                    {
                        "fund_id": b["fringe"],
                        "classification_id": b["lab"],
                        "rate": "10",
                    },
                    {
                        "fund_id": b["fringe"],
                        "classification_id": b["op"],
                        "rate": "12",
                    },
                ],
            },
        )
    )
    on = {}
    for day in ("2026-07-09", "2026-07-14"):
        got = _ok(client.get(f"/api/union/locals/{b['det']}/in-force?on={day}"))
        on[day] = got["id"]
        lookup = prevailing._Sheets(db_session).sheet(b["det"], date.fromisoformat(day))
        assert lookup.id == got["id"]
        assert (
            union_sheets.sheet_in_force(
                db_session, b["det"], date.fromisoformat(day)
            ).id
            == got["id"]
        )
    assert on == {"2026-07-09": old, "2026-07-14": new["id"]}
    emp = pw.person(client, "Nia", rate=20)
    a = pw.entry(
        client,
        emp["id"],
        "2026-07-09",
        b["school"],
        union_classification_id=b["lab"],
        hours_regular=8,
    )
    c = pw.entry(
        client,
        emp["id"],
        "2026-07-14",
        b["school"],
        union_classification_id=b["lab"],
        hours_regular=8,
    )
    r = pw.run(client, emp["id"])
    assert r.status_code == 201, r.text
    f = frozen(db_session, r.json()["stubs"][0]["id"])
    assert (f[a["id"]].sheet_id, f[a["id"]].rate) == (old, D("30"))
    assert (f[c["id"]].sheet_id, f[c["id"]].rate) == (new["id"], D("35"))


def test_a_determination_is_never_treated_as_a_home_local(
    client, seed_accounts, db_session
):
    """The screens refuse a determination as a home local; should one be on
    file all the same, the member-chosen funds, the apprentice steps and
    the employee's union section treat the employee as having none."""
    b = pw.book(client, union=False)
    r = client.post(
        "/api/employees",
        json={
            "first_name": "Ola",
            "last_name": "Example",
            "pay_type": "hourly",
            "pay_rate": 20,
            "pay_frequency": "biweekly",
            "filing_status": "single",
            "work_state": "TX",
            "union_local_id": b["det"],
        },
    )
    assert r.status_code == 422 and "wage determination" in r.text
    emp = pw.person(client, "Ola")
    row = db_session.get(Employee, emp["id"])
    row.union_local_id = b["det"]
    db_session.flush()
    assert union_options.home_union(db_session, row) is None
    got = union_options.employee_union(db_session, row)
    assert got["choosable_funds"] == [] and got["step"] is None
    assert db_session.get(UnionLocal, b["det"]).kind == "prevailing_wage"
    # a run whose stubs carry no union lines credits no step
    run = PayRun(
        period_start=date(2026, 7, 5),
        period_end=date(2026, 7, 18),
        pay_date=date(2026, 7, 24),
    )
    assert union_options.advance_steps(db_session, run) == []
    assert not db_session.query(PayStub).filter_by(employee_id=emp["id"]).count()


def test_a_premium_line_listed_first_is_never_taken_for_the_wage(
    client, seed_accounts, db_session
):
    """Shift work with a premium on Monday makes the premium's line (not a
    shift line) the first line of the classification that is not a shift
    line; Tuesday's ordinary hours on the job still freeze at $40."""
    m = mini(client)
    x = _extras(client, m)
    jm = m["cls"]["Journeyman"]
    _ok(
        client.put(
            f"/api/union/sheets/{m['sheet']}/grid",
            json={
                "wages": [
                    {
                        "classification_id": jm,
                        "method": "amount",
                        "value": "40",
                        "second_wage": "46",
                    }
                ],
                "cells": [
                    {"fund_id": m["funds"][n], "rate": r}
                    for n, r in (("Health", "10"), ("Pension", "2"), ("Dues", "1"))
                ],
            },
        )
    )
    job = certified_job(client)
    emp = member(client, m)
    log(
        client,
        emp["id"],
        "2026-07-06",
        hours_regular=8,
        union_second_wage=True,
        union_extra_ids=[x["Height"]],
    )
    tue = log(client, emp["id"], "2026-07-07", job_id=job, hours_regular=8)
    stub = pay(client, emp["id"])["stubs"][0]
    kinds = [w["line_kind"] for w in stub["union_wages"]]
    assert (
        kinds.index("premium")
        < [
            i
            for i, w in enumerate(stub["union_wages"])
            if w["line_kind"] is None and not w["second_wage"]
        ][0]
    )
    f = frozen(db_session, stub["id"])[tue["id"]]
    assert f.rate == D("40") and f.premium_rate is None


def test_a_labor_rate_sheet_from_a_determination_says_so(
    client, seed_accounts, monkeypatch
):
    from app.services import pdf_service

    b = pw.book(client, union=False)
    _ok(client.put(f"/api/union/locals/{b['det']}", json={"local_number": "TD-1"}))
    sheet = _ok(client.get(f"/api/union/locals/{b['det']}"))["sheets"][0]["id"]
    q = f"sheet_id={sheet}&class_ids={b['lab']}"
    rep = _ok(client.get(f"/api/union/labor-rate?{q}"))
    assert rep["determination"] is True
    # its name and number, never "Local TD-1"
    assert rep["local_words"] == "Test Determination 1 (TD-1)"
    (block,) = rep["blocks"]
    labels = [ln["label"] for ln in block["lines"]]
    assert labels[:2] == ["Base wage", "Fringe benefits"]
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html: html.encode())
    r = client.get(f"/api/union/labor-rate/pdf?{q}")
    assert r.status_code == 200, r.text
    html = r.content.decode()
    assert "Wage determination and trade" in html and "Local and trade" not in html
    assert "of the wage determination Test Determination 1" in html
