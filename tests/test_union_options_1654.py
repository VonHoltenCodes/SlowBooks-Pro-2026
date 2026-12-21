"""Union payroll (#1654): the per-union options at work in the pay run.

Every option is off unless the sheet turns it on; a sheet with none set
pays exactly as before (the first test pins piece 2's book week, recorded
before this piece from the code at 14cfdb87, in
tests/fixtures/union_options_off_1654.json).

The book here, every name and number made up:

  Test Local 30 (home)
    Journeyman $40, Apprentice 1 $20 (advances after 100 hours to
    Apprentice 2), Apprentice 2 $25
    funds: Health      employer  hours_worked   $10/hr
           Pension     employer  hours_paid     $2/hr
           Annuity     employer  percent_gross  10%
           Dues        member    hours_worked   $1/hr
    sheet "Sheet A" from 2026-06-01, options as each test sets them
    week of Monday 2026-07-06, paid 2026-07-17
"""

import json
from datetime import date
from decimal import Decimal

import pytest

from app.models.payroll import Employee, PayStub
from app.models.union_payroll import PayStubUnionStep
from app.services import paystub_pdf, union_options, union_sheets
from tests.test_union_pay_runs_1654 import (
    _ok,
    _post,
    book,
    run,
    week,
    worker,
)

D = Decimal
FIXTURE = "tests/fixtures/union_options_off_1654.json"


def _grid(client, sheet_id, wages, cells):
    return _ok(
        client.put(
            f"/api/union/sheets/{sheet_id}/grid", json={"wages": wages, "cells": cells}
        )
    )


def mini(client, options=None, extra_funds=()):
    """Test Local 30; returns its ids by name."""
    _ok(client.put("/api/settings", json={"feature_union_payroll": "true"}))
    payable = _post(
        client,
        "/api/accounts",
        {
            "account_number": "2396",
            "name": "Funds Payable",
            "account_type": "liability",
        },
    )
    office = _post(client, "/api/vendors", {"name": "Test Fund Office 30"})
    lid = _post(client, "/api/union/locals", {"name": "Test Local 30"})["id"]
    cls = {}
    for i, (name, kind) in enumerate(
        [
            ("Journeyman", "journeyman"),
            ("Apprentice 1", "apprentice"),
            ("Apprentice 2", "apprentice"),
        ]
    ):
        cls[name] = _post(
            client,
            f"/api/union/locals/{lid}/classifications",
            {"name": name, "kind": kind, "sort_order": (i + 1) * 10},
        )["id"]
    funds = {}
    specs = [
        ("Health", "employer", "hours_worked", "10", {}),
        ("Pension", "employer", "hours_paid", "2", {}),
        ("Annuity", "employer", "percent_gross", "10", {}),
        ("Dues", "member", "hours_worked", "1", {}),
        *extra_funds,
    ]
    for i, (name, paid_by, basis, _rate, extra) in enumerate(specs):
        funds[name] = _post(
            client,
            f"/api/union/locals/{lid}/funds",
            {
                "name": name,
                "paid_by": paid_by,
                "basis": basis,
                "sort_order": (i + 1) * 10,
                "vendor_id": office["id"],
                "liability_account_id": payable["id"],
                **extra,
            },
        )["id"]
    sheet = _post(
        client,
        f"/api/union/locals/{lid}/sheets",
        {"label": "Sheet A", "effective_from": "2026-06-01", "options": options},
    )
    _grid(
        client,
        sheet["id"],
        [
            {"classification_id": cls["Journeyman"], "method": "amount", "value": "40"},
            {
                "classification_id": cls["Apprentice 1"],
                "method": "amount",
                "value": "20",
                "advance_after_hours": "100",
                "advance_to_classification_id": cls["Apprentice 2"],
            },
            {
                "classification_id": cls["Apprentice 2"],
                "method": "amount",
                "value": "25",
            },
        ],
        [{"fund_id": funds[name], "rate": rate} for name, _p, _b, rate, _x in specs],
    )
    return {
        "local": lid,
        "cls": cls,
        "funds": funds,
        "sheet": sheet["id"],
        "office": office["id"],
    }


def set_options(client, sheet_id, options):
    return client.put(f"/api/union/sheets/{sheet_id}", json={"options": options})


def member(client, m, cls="Journeyman", **kw):
    return worker(
        client,
        {"local": m["local"], "jm": m["cls"][cls]},
        **kw,
    )


def log(client, emp_id, day, approve=True, **body):
    te = _post(
        client, "/api/time-entries", {"employee_id": emp_id, "date": day, **body}
    )
    if approve:
        _post(client, f"/api/time-entries/{te['id']}/submit")
        te = _post(client, f"/api/time-entries/{te['id']}/approve")
    return te


def pay(client, emp_id, **kw):
    return _ok(run(client, emp_id, **kw))


def split(te):
    return (te["hours_regular"], te["hours_overtime"], te["hours_doubletime"])


def funds_of(stub):
    out = {}
    for f in stub["union_funds"]:
        t = out.setdefault(f["fund_name"], [D("0"), D("0")])
        t[0] += D(str(f["employee_amount"]))
        t[1] += D(str(f["employer_amount"]))
    return {k: (v[0], v[1]) for k, v in out.items()}


def lines(stub, kind=None):
    return [w for w in stub["union_wages"] if w.get("line_kind") == kind]


# ── the default: a sheet with no options pays as before ─────────────────


def _snap(stub):
    keys = [
        "gross_pay",
        "net_pay",
        "federal_tax",
        "state_tax",
        "state_other_employee",
        "ss_tax",
        "medicare_tax",
        "pretax_deductions",
        "posttax_deductions",
        "employer_benefits",
        "reimbursements",
        "regular_hours",
        "overtime_hours",
        "doubletime_hours",
        "hours",
    ]
    return {
        "stub": {k: stub[k] for k in keys},
        "wages": sorted(
            [
                w["classification_name"],
                w["local_name"],
                w["sheet_label"],
                w["second_wage"],
                w["wage"],
                w["hours_regular"],
                w["hours_overtime"],
                w["hours_doubletime"],
                w["amount"],
            ]
            for w in stub["union_wages"]
        ),
        "funds": sorted(
            [
                f["fund_name"],
                f["classification_name"],
                f["sheet_label"],
                f["hours_worked"],
                f["hours_reported"],
                f["base"],
                f["rate"],
                f["employee_amount"],
                f["employer_amount"],
            ]
            for f in stub["union_funds"]
        ),
    }


def test_a_sheet_with_no_options_pays_exactly_as_before(
    client, seed_accounts, seed_customer
):
    b = book(client)
    job = _post(
        client, "/api/jobs", {"customer_id": seed_customer.id, "name": "Test Barn"}
    )
    emp = worker(client, b)
    entries = week(client, b, emp["id"], job_id=job["id"])
    # with no rule the hours stay as typed
    assert [split(te) for te in entries] == [
        (8, 0, 0),
        (8, 2, 0),
        (8, 0, 0),
        (6, 0, 1),
    ]
    stub = pay(client, emp["id"])["stubs"][0]
    with open(FIXTURE) as fh:
        golden = json.load(fh)
    assert _snap(stub) == golden
    assert all(w["line_kind"] is None for w in stub["union_wages"])


# ── 1. the overtime rule splits a day's hours for the user ──────────────

RULE = {
    "overtime_rule": {
        "daily_after_hours": 8,
        "daily_double_after_hours": 10,
        "weekly_after_hours": 40,
        "saturday_multiplier": 1.5,
        "sunday_holiday_multiplier": 2,
    },
    "holidays": ["2026-07-03"],
}


def test_the_rule_splits_by_day_week_saturday_sunday_and_holiday(client, seed_accounts):
    m = mini(client, options=RULE)
    emp = member(client, m)
    e = lambda day, h: log(client, emp["id"], day, hours_regular=h)  # noqa: E731
    assert split(e("2026-07-03", 8)) == (0, 0, 8)  # a holiday (a Friday)
    assert split(e("2026-07-06", 12)) == (8, 2, 2)  # past 8 and past 10
    assert split(e("2026-07-07", 10)) == (8, 2, 0)
    assert split(e("2026-07-08", 10)) == (8, 2, 0)
    assert split(e("2026-07-09", 10)) == (8, 2, 0)
    # 32 straight hours so far: 8 more reach 40, none over
    assert split(e("2026-07-10", 10)) == (8, 2, 0)
    assert split(e("2026-07-11", 4)) == (0, 4, 0)  # Saturday at 1.5
    assert split(e("2026-07-12", 3)) == (0, 0, 3)  # Sunday at 2


def test_the_week_counts_straight_hours_and_a_change_splits_the_week_again(
    client, seed_accounts
):
    m = mini(client, options={"overtime_rule": {"weekly_after_hours": 40}})
    emp = member(client, m)
    mon = log(client, emp["id"], "2026-07-06", approve=False, hours_regular=10)
    for day in ("2026-07-07", "2026-07-08", "2026-07-09"):
        log(client, emp["id"], day, hours_regular=10)
    fri = log(client, emp["id"], "2026-07-10", hours_regular=8)
    assert split(fri) == (0, 8, 0)
    # Monday cut to 2 hours: Friday is split again
    _ok(client.put(f"/api/time-entries/{mon['id']}", json={"hours_regular": 2}))
    got = _ok(client.get(f"/api/time-entries?employee_id={emp['id']}"))
    by_day = {te["date"]: split(te) for te in got}
    assert by_day["2026-07-06"] == (2, 0, 0)
    assert by_day["2026-07-10"] == (8, 0, 0)
    # a week that starts on Sunday by the sheet: Sunday 07-12 is a new week
    set_options(
        client,
        m["sheet"],
        {"overtime_rule": {"weekly_after_hours": 40}, "week_starts_on": 7},
    )
    sun = log(client, emp["id"], "2026-07-12", hours_regular=9)
    assert split(sun) == (9, 0, 0)


def test_a_split_changed_by_hand_is_kept_and_marked(client, seed_accounts):
    m = mini(client, options={"overtime_rule": {"daily_after_hours": 8}})
    emp = member(client, m)
    hand = log(
        client,
        emp["id"],
        "2026-07-06",
        hours_regular=10,
        union_split_by_hand=True,
    )
    assert split(hand) == (10, 0, 0) and hand["union_split_by_hand"] is True
    # another entry the same day splits around it: the day already has 10
    other = log(client, emp["id"], "2026-07-06", hours_regular=2)
    assert split(other) == (0, 2, 0)
    got = _ok(client.get(f"/api/time-entries?employee_id={emp['id']}"))
    assert split(next(te for te in got if te["id"] == hand["id"])) == (10, 0, 0)


def test_the_form_previews_the_split_and_says_the_rule(client, seed_accounts):
    m = mini(client, options=RULE)
    emp = member(client, m)
    ctx = _ok(
        client.get(
            f"/api/union/entry-context?employee_id={emp['id']}&date=2026-07-06&hours=11"
        )
    )
    assert ctx["work_sheet"]["label"] == "Sheet A"
    assert ctx["split"] == {
        "regular": 8.0,
        "overtime": 2.0,
        "doubletime": 1.0,
        "rule": ctx["overtime_rule"],
    }
    assert "over 8 hours a day at 1.5x" in ctx["overtime_rule"]
    assert "Sundays and holidays at 2x" in ctx["overtime_rule"]
    # no rule: no split, and nothing on the form
    set_options(client, m["sheet"], {})
    ctx = _ok(
        client.get(
            f"/api/union/entry-context?employee_id={emp['id']}&date=2026-07-06&hours=11"
        )
    )
    assert ctx["overtime_rule"] is None and ctx["split"] is None
    assert ctx["extras"] == [] and ctx["no_contribution_hours"] is False


def test_a_multiplier_the_pay_run_cannot_pay_is_refused_in_a_sentence(
    client, seed_accounts
):
    m = mini(client)
    r = set_options(
        client, m["sheet"], {"overtime_rule": {"saturday_multiplier": 1.75}}
    )
    assert r.status_code == 422
    assert "Saturday multiplier is 1.75" in r.text
    assert "1, 1.5 or 2" in r.text
    r = set_options(
        client,
        m["sheet"],
        {"overtime_rule": {"daily_after_hours": 10, "daily_double_after_hours": 8}},
    )
    assert r.status_code == 422 and "Double time starts at or after" in r.text
    r = set_options(client, m["sheet"], {"holidays": ["2026-13-01"]})
    assert r.status_code == 422 and "YYYY-MM-DD" in r.text
    r = set_options(client, m["sheet"], {"week_starts_on": 8})
    assert r.status_code == 422


def test_the_split_items_are_pure_and_round_to_the_cent():
    rule = union_options.Rule(daily_after=D("8"), weekly_after=D("40"))
    items = [
        union_options.Item("a", date(2026, 7, 6), 1, D("8.25"), rule),
        union_options.Item(
            "b",
            date(2026, 7, 6),
            2,
            D("1"),
            rule,
            fixed=True,
            split=(D("1"), D("0"), D("0")),
        ),
    ]
    got = union_options.split_items(items)
    assert got == {"a": (D("8.00"), D("0.25"), D("0.00"))}


# ── 2. the daily minimum ────────────────────────────────────────────────


def test_a_short_day_is_paid_the_minimum_as_its_own_line(client, seed_accounts):
    m = mini(client, options={"daily_minimum_hours": 8})
    emp = member(client, m)
    log(client, emp["id"], "2026-07-06", hours_regular=5)
    log(client, emp["id"], "2026-07-07", hours_regular=9)
    stub = pay(client, emp["id"])["stubs"][0]
    (mini_line,) = lines(stub, "minimum")
    assert (mini_line["hours_regular"], mini_line["wage"], mini_line["amount"]) == (
        3,
        40,
        120,
    )
    assert D(str(stub["gross_pay"])) == D("680.00")  # 14 x 40 + 3 x 40
    f = funds_of(stub)
    assert f["Health"] == (0, D("140.00"))  # hours worked: 14, not 17
    assert f["Pension"] == (0, D("34.00"))  # hours paid: 17
    assert f["Annuity"] == (0, D("68.00"))  # 10% of 680
    assert f["Dues"] == (D("14.00"), 0)
    pension = [x for x in stub["union_funds"] if x["fund_name"] == "Pension"][0]
    assert (pension["hours_worked"], pension["hours_reported"]) == (14, 17)
    assert stub["regular_hours"] == 14  # the stub's hours are hours worked


# ── 3. a partial hour counts as a full hour for a fund ──────────────────


def test_partial_hours_round_up_per_day_for_hour_funds_only(client, seed_accounts):
    m = mini(client, options={"round_partial_hours": True})
    emp = member(client, m)
    log(client, emp["id"], "2026-07-06", hours_regular=7.25)
    log(client, emp["id"], "2026-07-07", hours_regular=7.5)
    stub = pay(client, emp["id"])["stubs"][0]
    assert D(str(stub["gross_pay"])) == D("590.00")  # 14.75 x 40, not rounded
    f = funds_of(stub)
    assert f["Health"] == (0, D("160.00"))  # 8 + 8
    assert f["Pension"] == (0, D("32.00"))
    assert f["Dues"] == (D("16.00"), 0)
    assert f["Annuity"] == (0, D("59.00"))  # percent: unaffected
    health = [x for x in stub["union_funds"] if x["fund_name"] == "Health"][0]
    assert (health["hours_worked"], health["hours_reported"]) == (14.75, 16)


# ── 4. hours with deductions and no employer contributions ──────────────


def test_school_day_hours_carry_deductions_and_no_employer_fund(client, seed_accounts):
    m = mini(client)
    emp = member(client, m)
    r = client.post(
        "/api/time-entries",
        json={
            "employee_id": emp["id"],
            "date": "2026-07-07",
            "hours_regular": 8,
            "union_no_contribution": True,
        },
    )
    assert r.status_code == 422 and "option on" in r.text
    set_options(client, m["sheet"], {"no_contribution_hours": True})
    log(client, emp["id"], "2026-07-06", hours_regular=8)
    school = log(
        client, emp["id"], "2026-07-07", hours_regular=8, union_no_contribution=True
    )
    assert school["union_no_contribution"] is True
    stub = pay(client, emp["id"])["stubs"][0]
    assert D(str(stub["gross_pay"])) == D("640.00")
    f = funds_of(stub)
    assert f["Health"] == (0, D("80.00"))
    assert f["Pension"] == (0, D("16.00"))
    assert f["Annuity"] == (0, D("32.00"))
    assert f["Dues"] == (D("16.00"), 0)


# ── 5. apprentice steps advance by hours ────────────────────────────────


def _apprentice(client, m, start_hours="95"):
    emp = member(client, m, cls="Apprentice 1")
    _ok(
        client.put(
            f"/api/union/employees/{emp['id']}",
            json={"step_hours": float(start_hours), "opt_in_fund_ids": []},
        )
    )
    log(client, emp["id"], "2026-07-06", hours_regular=10)
    return emp


def test_a_processed_run_credits_the_hours_and_moves_the_step_a_void_puts_it_back(
    client, seed_accounts, db_session
):
    m = mini(client, options={"apprentice_advance_by_hours": True})
    emp = _apprentice(client, m)
    info = _ok(client.get(f"/api/union/employees/{emp['id']}"))
    assert info["step_hours"] == 95
    assert info["step"] == {"advance_after_hours": 100, "advance_to": "Apprentice 2"}
    draft = pay(client, emp["id"])
    stub = draft["stubs"][0]
    assert D(str(stub["gross_pay"])) == D("200.00")  # paid at Apprentice 1
    proc = _post(client, f"/api/payroll/{draft['id']}/process")
    assert "moves from Apprentice 1 to Apprentice 2" in proc["notes"][0]
    assert "starts with the next pay period" in proc["notes"][0]
    db_session.expire_all()
    e = db_session.get(Employee, emp["id"])
    assert e.union_classification_id == m["cls"]["Apprentice 2"]
    assert e.union_step_hours == D("5.00")
    page = _ok(client.get(f"/api/payroll/{draft['id']}"))
    assert any("Apprentice 2" in n for n in page["notes"])
    step = db_session.query(PayStubUnionStep).one()
    assert (step.hours_before, step.hours_credited, step.hours_after) == (
        D("95.00"),
        D("10.00"),
        D("5.00"),
    )
    _post(client, f"/api/payroll/{draft['id']}/void?confirm=true")
    db_session.expire_all()
    e = db_session.get(Employee, emp["id"])
    assert e.union_classification_id == m["cls"]["Apprentice 1"]
    assert e.union_step_hours == D("95.00")


def test_without_the_option_steps_change_only_by_hand(
    client, seed_accounts, db_session
):
    m = mini(client)
    emp = _apprentice(client, m)
    draft = pay(client, emp["id"])
    proc = _post(client, f"/api/payroll/{draft['id']}/process")
    assert "notes" not in proc
    db_session.expire_all()
    e = db_session.get(Employee, emp["id"])
    assert e.union_classification_id == m["cls"]["Apprentice 1"]
    assert e.union_step_hours == D("95.00")
    assert db_session.query(PayStubUnionStep).count() == 0


def test_a_void_after_the_step_was_changed_leaves_it_and_says_so(
    client, seed_accounts, db_session
):
    m = mini(client, options={"apprentice_advance_by_hours": True})
    emp = _apprentice(client, m)
    draft = pay(client, emp["id"])
    _post(client, f"/api/payroll/{draft['id']}/process")
    _ok(
        client.put(
            f"/api/union/employees/{emp['id']}",
            json={"step_hours": 50, "opt_in_fund_ids": []},
        )
    )
    void = _post(client, f"/api/payroll/{draft['id']}/void?confirm=true")
    assert any("left them as they are" in w for w in void["warnings"])
    db_session.expire_all()
    assert db_session.get(Employee, emp["id"]).union_step_hours == D("50.00")


# ── 6. a sheet that starts at a pay-week boundary ───────────────────────


def test_a_sheet_starts_with_the_first_pay_week_on_or_after_its_date(
    client, seed_accounts, db_session
):
    m = mini(client)
    new = _post(
        client,
        f"/api/union/sheets/{m['sheet']}/copy-forward",
        {"effective_from": "2026-07-01", "label": "Sheet B"},  # a Wednesday
    )
    wages = _ok(client.get(f"/api/union/sheets/{new['id']}"))["wages"]
    for w in wages:
        if w["classification_id"] == m["cls"]["Journeyman"]:
            w["value"] = "42"
    cells = _ok(client.get(f"/api/union/sheets/{new['id']}"))["cells"]
    _grid(client, new["id"], wages, cells)
    _ok(set_options(client, new["id"], {"starts_at_pay_week": True}))
    on = lambda d: union_sheets.sheet_in_force(  # noqa: E731
        db_session, m["local"], date.fromisoformat(d)
    ).label
    assert on("2026-06-30") == "Sheet A"
    assert on("2026-07-02") == "Sheet A"  # the week of 06-29 is still A's
    assert on("2026-07-06") == "Sheet B"  # the first Monday on or after
    emp = member(client, m)
    log(client, emp["id"], "2026-07-02", hours_regular=8)
    log(client, emp["id"], "2026-07-06", hours_regular=8)
    stub = pay(client, emp["id"], start="2026-07-01")["stubs"][0]
    got = {w["sheet_label"]: w["wage"] for w in stub["union_wages"]}
    assert got == {"Sheet A": 40, "Sheet B": 42}
    # a week that starts on Wednesday: the sheet takes over on its date
    _ok(
        set_options(
            client, new["id"], {"starts_at_pay_week": True, "week_starts_on": 3}
        )
    )
    db_session.expire_all()
    assert on("2026-07-01") == "Sheet B"


# ── 7. extras: a premium per hour, daily allowances ─────────────────────


def _extras(client, m):
    sheet = _ok(
        client.put(
            f"/api/union/sheets/{m['sheet']}/extras",
            json=[
                {"name": "Height", "kind": "premium_per_hour", "amount": "2"},
                {
                    "name": "Parking",
                    "kind": "daily_allowance",
                    "amount": "10",
                    "taxable": False,
                },
                {"name": "Board", "kind": "daily_allowance", "amount": "50"},
            ],
        )
    )
    return {x["name"]: x["id"] for x in sheet["extras"]}


def test_a_premium_and_allowances_are_paid_frozen_and_printed(
    client, seed_accounts, db_session
):
    m = mini(client)
    x = _extras(client, m)
    emp = member(client, m)
    log(
        client,
        emp["id"],
        "2026-07-06",
        hours_regular=8,
        hours_overtime=2,
        union_extra_ids=[x["Height"], x["Parking"]],
    )
    log(
        client,
        emp["id"],
        "2026-07-07",
        hours_regular=8,
        union_extra_ids=[x["Parking"], x["Board"]],
    )
    # two entries on one day each with Parking: paid once for the day
    log(
        client, emp["id"], "2026-07-08", hours_regular=4, union_extra_ids=[x["Parking"]]
    )
    log(
        client, emp["id"], "2026-07-08", hours_regular=4, union_extra_ids=[x["Parking"]]
    )
    draft = pay(client, emp["id"])
    stub = draft["stubs"][0]
    (premium,) = lines(stub, "premium")
    assert (premium["extra_name"], premium["wage"], premium["amount"]) == (
        "Height",
        2,
        22,  # 2 x (8 + 2 x 1.5)
    )
    allowances = {a["extra_name"]: a for a in lines(stub, "allowance")}
    assert allowances["Parking"]["days"] == 3 and allowances["Parking"]["amount"] == 30
    assert allowances["Parking"]["taxable"] is False
    assert allowances["Board"]["days"] == 1 and allowances["Board"]["amount"] == 50
    # gross: wages 440 + 320 + 320, the premium 22, Board 50 (taxable)
    assert D(str(stub["gross_pay"])) == D("1152.00")
    assert D(str(stub["reimbursements"])) == D("30.00")  # Parking, not taxed
    f = funds_of(stub)
    # 10% of the wages and the premium, weighted: 462 + 320 + 320
    assert f["Annuity"] == (0, D("110.20"))
    assert f["Health"] == (0, D("260.00"))  # hours worked 26
    # the stub's PDF lines
    row = db_session.get(PayStub, stub["id"])
    earn = [e["label"] for e in paystub_pdf.union_earning_lines(row)]
    assert any(lb.startswith("Height, Journeyman (Test Local 30)") for lb in earn)
    assert any(lb.startswith("Board (Test Local 30): 1 day at $50.00") for lb in earn)
    assert not any("Parking" in lb for lb in earn)
    adds = paystub_pdf._addition_lines(row)
    assert adds == [{"label": "Parking (3 days, non-taxable)", "amount": D("30.00")}]
    # the GL still balances with the allowance as a reimbursement
    _post(client, f"/api/payroll/{draft['id']}/process")
    # the fund report's wages: the wage lines and the premium, no allowance
    rep = _ok(
        client.get(
            f"/api/union/fund-reports?local_id={m['local']}&month=2026-07"
            f"&vendor_id={m['office']}"
        )
    )
    assert [r["wages"] for r in rep["rows"]] == [1102.0]


def test_an_extra_kept_by_id_when_the_sheet_is_saved_again(client, seed_accounts):
    m = mini(client)
    x = _extras(client, m)
    again = _ok(
        client.put(
            f"/api/union/sheets/{m['sheet']}/extras",
            json=[
                {
                    "id": x["Height"],
                    "name": "Height work",
                    "kind": "premium_per_hour",
                    "amount": "3",
                }
            ],
        )
    )
    assert [(e["id"], e["name"]) for e in again["extras"]] == [
        (x["Height"], "Height work")
    ]
    emp = member(client, m)
    r = client.post(
        "/api/time-entries",
        json={
            "employee_id": emp["id"],
            "date": "2026-07-06",
            "hours_regular": 8,
            "union_extra_ids": [x["Parking"]],
        },
    )
    assert r.status_code == 422 and "not on the sheet in force" in r.text


# ── 8. deductions the member chooses ────────────────────────────────────


def test_a_member_chosen_fund_is_taken_only_when_turned_on(client, seed_accounts):
    m = mini(
        client,
        extra_funds=[
            ("Building", "member", "hours_worked", "0.5", {"member_chooses": True})
        ],
    )
    emp = member(client, m)
    log(client, emp["id"], "2026-07-06", hours_regular=8)
    first = pay(client, emp["id"])["stubs"][0]
    assert "Building" not in funds_of(first)
    info = _ok(client.get(f"/api/union/employees/{emp['id']}"))
    assert info["choosable_funds"] == [
        {"id": m["funds"]["Building"], "name": "Building", "on": False}
    ]
    _ok(
        client.put(
            f"/api/union/employees/{emp['id']}",
            json={"opt_in_fund_ids": [m["funds"]["Building"]]},
        )
    )
    other = member(client, m, first_name="Vic")
    _ok(
        client.put(
            f"/api/union/employees/{other['id']}",
            json={"opt_in_fund_ids": [m["funds"]["Building"]]},
        )
    )
    log(client, other["id"], "2026-07-06", hours_regular=8)
    second = pay(client, other["id"], pay="2026-07-18")["stubs"][0]
    assert funds_of(second)["Building"] == (D("4.00"), 0)
    # only a member-paid fund can be the member's choice
    r = client.put(
        f"/api/union/funds/{m['funds']['Health']}", json={"member_chooses": True}
    )
    assert r.status_code == 422 and "member pays by deduction" in r.text
    r = client.put(
        f"/api/union/employees/{emp['id']}",
        json={"opt_in_fund_ids": [m["funds"]["Dues"]]},
    )
    assert r.status_code == 422


# ── 9. employer contributions on the pay stub ───────────────────────────


@pytest.fixture
def html_pdf(monkeypatch):
    """The pay stub's HTML in place of its PDF bytes."""
    monkeypatch.setattr(paystub_pdf, "render_pdf", lambda html: html.encode())


def _stub_html(client, run_id, stub_id):
    r = client.get(f"/api/payroll/{run_id}/paystub/{stub_id}")
    assert r.status_code == 200, r.text
    return r.content.decode()


def test_a_union_stub_lists_employer_funds_by_the_setting(
    client, seed_accounts, html_pdf, db_session
):
    m = mini(client)
    emp = member(client, m)
    log(client, emp["id"], "2026-07-06", hours_regular=8)
    draft = pay(client, emp["id"])
    sid = draft["stubs"][0]["id"]
    row = db_session.get(PayStub, sid)
    assert paystub_pdf.union_employer_fund_lines(row) == [
        {"label": "Health", "amount": D("80.00")},
        {"label": "Pension", "amount": D("16.00")},
        {"label": "Annuity", "amount": D("32.00")},
    ]
    html = _stub_html(client, draft["id"], sid)
    assert "Paid by your employer to union funds (not part of net pay)" in html
    assert "Total employer contributions" in html and "$128.00" in html
    _ok(client.put("/api/settings", json={"union_stub_employer_funds": "false"}))
    assert "Paid by your employer" not in _stub_html(client, draft["id"], sid)
    # a stub that is not a union one never shows it
    _ok(client.put("/api/settings", json={"union_stub_employer_funds": "true"}))
    plain = _post(
        client,
        "/api/employees",
        {
            "first_name": "Pat",
            "last_name": "Plain",
            "pay_type": "hourly",
            "pay_rate": 20,
            "pay_frequency": "biweekly",
            "filing_status": "single",
            "work_state": "WA",
        },
    )
    prun = _ok(
        client.post(
            "/api/payroll",
            json={
                "period_start": "2026-07-01",
                "period_end": "2026-07-14",
                "pay_date": "2026-07-17",
                "stubs": [{"employee_id": plain["id"], "regular_hours": 10}],
            },
        )
    )
    assert "Paid by your employer" not in _stub_html(
        client, prun["id"], prun["stubs"][0]["id"]
    )


def test_the_setting_is_on_by_default(client):
    assert _ok(client.get("/api/settings"))["union_stub_employer_funds"] == "true"


# ── 10. a void whose fund lines are on a bill ───────────────────────────


def test_voiding_a_run_whose_funds_were_billed_names_the_bill(client, seed_accounts):
    m = mini(client)
    emp = member(client, m)
    log(client, emp["id"], "2026-07-06", hours_regular=8)
    draft = pay(client, emp["id"])
    _post(client, f"/api/payroll/{draft['id']}/process")
    bill = _post(
        client,
        "/api/union/fund-reports/bill",
        {"local_id": m["local"], "vendor_id": m["office"], "month": "2026-07"},
    )
    r = client.post(f"/api/payroll/{draft['id']}/void?confirm=true")
    assert r.status_code == 200, r.text
    said = " ".join(r.json()["warnings"])
    assert f"bill {bill['bill_number']}" in said
    assert "void or adjust it under Bills" in said
    page = _ok(client.get(f"/api/payroll/{draft['id']}"))
    assert any(bill["bill_number"] in n for n in page["notes"])


def test_the_docs_say_it():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = changelog[
        changelog.index("### Unreleased") : changelog.index("### v2.33.0")
    ]
    assert "**Union Payroll: the sheet's options at work (#1654).**" in unreleased
    feats = (root / "docs/features.md").read_text(encoding="utf-8")
    assert "**Union Payroll: the sheet's options at work** (#1654)" in feats
    for route in ("/api/union/entry-context", "/api/union/employees/{id}"):
        assert f"| `{route}` |" in feats, route
